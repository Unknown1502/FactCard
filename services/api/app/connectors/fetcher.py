"""Safe public-page fetcher.

Guarantees: SSRF-validated every hop, connection pinned to the validated IP, redirects
followed manually and re-validated, response bytes capped on the *decoded* stream, total
deadline, robots.txt honoured, per-host politeness delay. Never logs in, never solves
CAPTCHAs, never retries around a block.
"""
from __future__ import annotations

import time
import urllib.robotparser
from dataclasses import dataclass, field
from urllib.parse import urljoin

import httpx

from app.connectors.url_safety import Resolver, SafeTarget, UnsafeURLError, default_resolver, validate_public_url
from app.core.config import Settings
from app.core.logging import get_logger

log = get_logger("fetcher")

ALLOWED_CONTENT_TYPES = ("text/html", "application/xhtml+xml", "text/plain")
ROBOTS_AGENT = "FactCardBot"
ACCESS_RESTRICTED_STATUSES = {401, 402, 403, 407, 429, 451}


@dataclass
class FetchResult:
    submitted_url: str
    ok: bool
    final_url: str | None = None
    status_code: int | None = None
    content_type: str | None = None
    body: bytes = b""
    charset: str | None = None
    failure_category: str | None = None
    failure_reason: str | None = None
    redirects: list[str] = field(default_factory=list)
    robots: str = "NOT_CHECKED"  # ALLOWED | DISALLOWED | UNAVAILABLE | NOT_CHECKED
    fetched_at_monotonic_ms: int = 0

    @property
    def manual_fallback_recommended(self) -> bool:
        return (not self.ok) and self.failure_category in {
            "HTTP_ERROR", "ROBOTS_DISALLOWED", "ROBOTS_UNAVAILABLE", "UNSUPPORTED_CONTENT_TYPE", "TIMEOUT",
            "OVERSIZE", "CONNECTION_ERROR", "TLS_ERROR"}


class _FetchAbort(Exception):
    def __init__(self, category: str, reason: str):
        self.category, self.reason = category, reason


class SafeFetcher:
    def __init__(self, settings: Settings, *, resolver: Resolver = default_resolver,
                 transport: httpx.BaseTransport | None = None, sleep=time.sleep, clock=time.monotonic):
        self.s = settings
        self.resolver = resolver
        self.transport = transport
        self._sleep = sleep
        self._clock = clock
        self._last_hit: dict[str, float] = {}
        self._robots: dict[str, tuple[urllib.robotparser.RobotFileParser | None, str]] = {}

    # ---------------------------------------------------------------- public API
    def fetch(self, url: str) -> FetchResult:
        started = self._clock()
        result = FetchResult(submitted_url=url, ok=False)
        try:
            target = self._validate(url)
            allowed, robots_state = self._robots_allows(target)
            result.robots = robots_state
            if not allowed:
                category = "ROBOTS_DISALLOWED" if robots_state == "DISALLOWED" else "ROBOTS_UNAVAILABLE"
                raise _FetchAbort(category, "robots.txt does not permit automated access to this page."
                                  if robots_state == "DISALLOWED"
                                  else "robots.txt could not be read reliably (server error); not fetching.")
            self._get_following_redirects(target, result, deadline=started + max(self.s.fetch_timeout_seconds * 2, 20))
        except UnsafeURLError as exc:
            result.failure_category, result.failure_reason = exc.code, exc.message
        except _FetchAbort as exc:
            result.failure_category, result.failure_reason = exc.category, exc.reason
        except httpx.TimeoutException:
            result.failure_category, result.failure_reason = "TIMEOUT", "The request timed out."
        except httpx.ConnectError as exc:
            cat = "TLS_ERROR" if "CERTIFICATE" in str(exc).upper() or "SSL" in str(exc).upper() else "CONNECTION_ERROR"
            result.failure_category, result.failure_reason = cat, "Could not connect to the server securely." if cat == "TLS_ERROR" else "Could not connect to the server."
        except httpx.HTTPError as exc:
            result.failure_category, result.failure_reason = "CONNECTION_ERROR", f"Network error ({type(exc).__name__})."
        result.fetched_at_monotonic_ms = int((self._clock() - started) * 1000)
        log.info("fetch", extra={"url": url, "ok": result.ok, "category": result.failure_category,
                                 "status": result.status_code, "bytes": len(result.body)})
        return result

    # ------------------------------------------------------------------ internals
    def _validate(self, url: str) -> SafeTarget:
        return validate_public_url(url, allowed_ports=self.s.allowed_ports, resolver=self.resolver)

    def _client(self) -> httpx.Client:
        t = httpx.Timeout(self.s.fetch_timeout_seconds, connect=min(10.0, self.s.fetch_timeout_seconds))
        return httpx.Client(transport=self.transport, timeout=t, follow_redirects=False, trust_env=False,
                            headers={"User-Agent": self.s.fetch_user_agent,
                                     "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.1",
                                     "Accept-Language": "en;q=0.9", "Accept-Encoding": "gzip, deflate"})

    def _politeness_delay(self, host: str) -> None:
        last = self._last_hit.get(host)
        if last is not None:
            wait = self.s.fetch_min_interval_seconds - (self._clock() - last)
            if wait > 0:
                self._sleep(wait)
        self._last_hit[host] = self._clock()

    def _pinned_request(self, client: httpx.Client, target: SafeTarget, ip: str):
        host = f"[{ip}]" if ":" in ip else ip
        url = f"{target.scheme}://{host}:{target.port}{target.path_query}"
        req = client.build_request("GET", url, headers={"Host": target.host_header},
                                   extensions={"sni_hostname": target.host})
        return client.send(req, stream=True)

    def _send_pinned(self, client: httpx.Client, target: SafeTarget) -> httpx.Response:
        self._politeness_delay(target.host)
        last_exc: Exception | None = None
        for ip in target.ips[:3]:
            try:
                return self._pinned_request(client, target, ip)
            except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
                last_exc = exc
        assert last_exc is not None
        raise last_exc

    def _get_following_redirects(self, target: SafeTarget, result: FetchResult, *, deadline: float) -> None:
        with self._client() as client:
            current = target
            for hop in range(self.s.fetch_max_redirects + 1):
                resp = self._send_pinned(client, current)
                try:
                    if resp.status_code in (301, 302, 303, 307, 308):
                        location = resp.headers.get("location")
                        if not location:
                            raise _FetchAbort("HTTP_ERROR", f"HTTP {resp.status_code} redirect without Location header.")
                        if hop >= self.s.fetch_max_redirects:
                            raise _FetchAbort("TOO_MANY_REDIRECTS", "Too many redirects.")
                        next_url = urljoin(current.url, location)
                        try:
                            nxt = self._validate(next_url)
                        except UnsafeURLError as exc:
                            raise _FetchAbort("UNSAFE_REDIRECT", f"Redirect target rejected: {exc.message}") from None
                        result.redirects.append(next_url)
                        current = nxt
                        continue
                    result.status_code = resp.status_code
                    result.final_url = current.url
                    if resp.status_code >= 400:
                        restricted = resp.status_code in ACCESS_RESTRICTED_STATUSES
                        raise _FetchAbort("HTTP_ERROR", f"HTTP {resp.status_code}"
                                          + (" - access restricted; FactCard does not bypass access controls." if restricted else ""))
                    ctype = (resp.headers.get("content-type") or "").split(";")[0].strip().lower()
                    result.content_type = ctype or None
                    if ctype and ctype not in ALLOWED_CONTENT_TYPES:
                        raise _FetchAbort("UNSUPPORTED_CONTENT_TYPE", f"Content type '{ctype}' is not supported.")
                    declared = resp.headers.get("content-length")
                    if declared and declared.isdigit() and int(declared) > self.s.fetch_max_bytes * 4:
                        raise _FetchAbort("OVERSIZE", "Response is larger than the allowed limit.")
                    chunks, total = [], 0
                    for chunk in resp.iter_bytes():
                        total += len(chunk)
                        if total > self.s.fetch_max_bytes:
                            raise _FetchAbort("OVERSIZE", f"Response exceeded {self.s.fetch_max_bytes} bytes; aborted.")
                        if self._clock() > deadline:
                            raise _FetchAbort("TIMEOUT", "Download exceeded the total time budget.")
                        chunks.append(chunk)
                    result.body = b"".join(chunks)
                    result.charset = resp.charset_encoding
                    result.ok = True
                    return
                finally:
                    resp.close()

    # ---------------------------------------------------------------- robots.txt
    def _robots_allows(self, target: SafeTarget) -> tuple[bool, str]:
        if not self.s.fetch_respect_robots:
            return True, "NOT_CHECKED"
        key = target.origin
        if key not in self._robots:
            self._robots[key] = self._load_robots(target)
        parser, state = self._robots[key]
        if parser is None:
            return (state == "ALLOWED"), state
        allowed = parser.can_fetch(ROBOTS_AGENT, target.url)
        return allowed, ("ALLOWED" if allowed else "DISALLOWED")

    def _load_robots(self, target: SafeTarget) -> tuple[urllib.robotparser.RobotFileParser | None, str]:
        robots_url = f"{target.origin}/robots.txt"
        sub = FetchResult(submitted_url=robots_url, ok=False)
        try:
            robots_target = self._validate(robots_url)
            self._get_following_redirects(robots_target, sub, deadline=self._clock() + 20)
        except (UnsafeURLError, _FetchAbort, httpx.HTTPError) as exc:
            status = sub.status_code
            if isinstance(exc, _FetchAbort) and status is not None and 400 <= status < 500:
                return None, "ALLOWED"  # RFC 9309: robots.txt "unavailable" (4xx) => no restrictions
            return None, "UNAVAILABLE"
        text = sub.body.decode(sub.charset or "utf-8", errors="replace")
        parser = urllib.robotparser.RobotFileParser()
        parser.parse(text.splitlines())
        return parser, "ALLOWED"
