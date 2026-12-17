"""SSRF protection: URL parsing, DNS resolution and public-address enforcement.

Every URL (initial and each redirect hop) must pass `validate_public_url`. The validated IP
addresses are returned so the fetcher can *pin* the connection to them, which closes the
DNS-rebinding window between "check" and "connect".
"""
from __future__ import annotations

import ipaddress
import socket
from dataclasses import dataclass
from typing import Callable
from urllib.parse import urlsplit

Resolver = Callable[[str, int], list[str]]

_BLOCKED_SUFFIXES = (".localhost", ".local", ".internal", ".localdomain", ".lan", ".home.arpa", ".intranet", ".corp")
_NAT64 = ipaddress.ip_network("64:ff9b::/96")
MAX_URL_LENGTH = 2048


class UnsafeURLError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class SafeTarget:
    url: str
    scheme: str
    host: str  # IDNA/ASCII, lower-case, no trailing dot
    port: int
    path_query: str
    ips: tuple[str, ...]

    @property
    def host_header(self) -> str:
        default = 443 if self.scheme == "https" else 80
        return self.host if self.port == default else f"{self.host}:{self.port}"

    @property
    def origin(self) -> str:
        return f"{self.scheme}://{self.host_header}"


def default_resolver(host: str, port: int) -> list[str]:
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    seen: list[str] = []
    for info in infos:
        ip = info[4][0]
        if ip not in seen:
            seen.append(ip)
    # Prefer real IPv4 addresses over IPv6 (incl. DNS64-synthesised ones): the fetcher tries the first few in order.
    return sorted(seen, key=lambda a: ":" in a)


def is_public_ip(raw: str) -> bool:
    try:
        ip = ipaddress.ip_address(raw.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return is_public_ip(str(ip.ipv4_mapped))
        if ip.sixtofour is not None or ip.teredo is not None:
            return False
        if ip in _NAT64:
            # DNS64 networks synthesise 64:ff9b::<ipv4> answers for ordinary hosts. The destination is the embedded
            # IPv4 address, so judge that one (64:ff9b::7f00:1 -> 127.0.0.1 stays blocked).
            return is_public_ip(str(ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)))
    return ip.is_global and not ip.is_multicast


def validate_public_url(url: str, *, allowed_ports: tuple[int, ...] = (80, 443),
                        resolver: Resolver = default_resolver) -> SafeTarget:
    if not isinstance(url, str) or not url.strip():
        raise UnsafeURLError("INVALID_URL", "URL is empty.")
    url = url.strip()
    if len(url) > MAX_URL_LENGTH:
        raise UnsafeURLError("INVALID_URL", "URL is too long.")
    if any(ord(c) < 33 or ord(c) == 127 for c in url):
        raise UnsafeURLError("INVALID_URL", "URL contains whitespace or control characters.")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        raise UnsafeURLError("INVALID_URL", "URL could not be parsed.") from None
    scheme = (parts.scheme or "").lower()
    if scheme not in ("http", "https"):
        raise UnsafeURLError("UNSUPPORTED_SCHEME", "Only http and https URLs are allowed.")
    if parts.username is not None or parts.password is not None:
        raise UnsafeURLError("INVALID_URL", "URLs with embedded credentials are not allowed.")
    host_raw = (parts.hostname or "").rstrip(".")
    if not host_raw:
        raise UnsafeURLError("INVALID_URL", "URL has no host.")
    try:
        host = host_raw.encode("idna").decode("ascii").lower()
    except UnicodeError:
        raise UnsafeURLError("INVALID_URL", "Host name is not valid.") from None
    if host == "localhost" or host.endswith(_BLOCKED_SUFFIXES):
        raise UnsafeURLError("UNSAFE_URL", "Local and internal host names are not allowed.")
    port = port or (443 if scheme == "https" else 80)
    if port not in allowed_ports:
        raise UnsafeURLError("UNSAFE_URL", f"Port {port} is not allowed.")
    try:
        ips = resolver(host, port)
    except (socket.gaierror, OSError, UnicodeError):
        raise UnsafeURLError("DNS_FAILURE", "Host name could not be resolved.") from None
    if not ips:
        raise UnsafeURLError("DNS_FAILURE", "Host name did not resolve to any address.")
    bad = [ip for ip in ips if not is_public_ip(ip)]
    if bad:
        # Any non-public answer poisons the whole name (defends against mixed A records).
        raise UnsafeURLError("UNSAFE_URL", "URL resolves to a non-public network address.")
    path_query = parts.path or "/"
    if parts.query:
        path_query += "?" + parts.query
    return SafeTarget(url=url, scheme=scheme, host=host, port=port, path_query=path_query, ips=tuple(ips))
