import pytest

from app.connectors.url_safety import UnsafeURLError, is_public_ip, validate_public_url


def public(host, port):
    return ["93.184.216.34"]


@pytest.mark.parametrize("url", [
    "http://localhost/", "http://localhost:80/x", "https://foo.localhost/", "http://printer.local/",
    "http://metadata.internal/", "http://service.corp/",
])
def test_local_hostnames_rejected(url):
    with pytest.raises(UnsafeURLError) as e:
        validate_public_url(url, resolver=public)
    assert e.value.code == "UNSAFE_URL"


@pytest.mark.parametrize("ip", [
    "127.0.0.1", "10.0.0.5", "172.16.3.4", "192.168.1.1", "169.254.169.254", "0.0.0.0", "100.64.0.1",
    "::1", "fe80::1", "fc00::1", "::ffff:127.0.0.1", "::ffff:10.0.0.1", "64:ff9b::7f00:1", "2002:7f00:1::1",
    "224.0.0.1", "192.0.2.1", "64:ff9b::a00:5", "64:ff9b::a9fe:a9fe",
])
def test_non_public_ips_rejected(ip):
    assert not is_public_ip(ip)
    with pytest.raises(UnsafeURLError) as e:
        validate_public_url("https://example.com/", resolver=lambda h, p: [ip])
    assert e.value.code == "UNSAFE_URL"


@pytest.mark.parametrize("url", ["http://127.0.0.1/", "http://[::1]/", "http://2130706433/", "http://0x7f.1/", "http://169.254.169.254/latest/meta-data"])
def test_ip_literals_and_obfuscated_forms_rejected(url):
    import socket

    def real_like(host, port):
        return [socket.inet_ntoa(socket.inet_aton(host))] if not host.startswith("[") else [host.strip("[]")]
    with pytest.raises(UnsafeURLError):
        validate_public_url(url, resolver=real_like)


def test_mixed_dns_answers_rejected():
    with pytest.raises(UnsafeURLError):
        validate_public_url("https://example.com/", resolver=lambda h, p: ["93.184.216.34", "10.0.0.1"])


@pytest.mark.parametrize("url,code", [
    ("ftp://example.com/", "UNSUPPORTED_SCHEME"), ("file:///etc/passwd", "UNSUPPORTED_SCHEME"),
    ("javascript:alert(1)", "UNSUPPORTED_SCHEME"), ("https://user:pw@example.com/", "INVALID_URL"),
    ("", "INVALID_URL"), ("https://", "INVALID_URL"), ("https://exa mple.com", "INVALID_URL"),
    ("https://example.com:22/", "UNSAFE_URL"), ("https://" + "a" * 3000 + ".com", "INVALID_URL"),
])
def test_invalid_urls(url, code):
    with pytest.raises(UnsafeURLError) as e:
        validate_public_url(url, resolver=public)
    assert e.value.code == code


def test_valid_public_url_returns_pinned_ips():
    t = validate_public_url("https://Example.com/pricing?x=1", resolver=public)
    assert (t.host, t.port, t.path_query, t.ips) == ("example.com", 443, "/pricing?x=1", ("93.184.216.34",))
    assert t.host_header == "example.com"


def test_dns_failure_reported_distinctly():
    import socket

    def boom(h, p):
        raise socket.gaierror("nope")
    with pytest.raises(UnsafeURLError) as e:
        validate_public_url("https://nonexistent.example/", resolver=boom)
    assert e.value.code == "DNS_FAILURE"


def test_dns64_synthesised_address_of_public_host_is_allowed():
    # 64:ff9b::6798:7343 embeds the public IPv4 103.152.115.67; DNS64 networks return such answers for ordinary hosts.
    assert is_public_ip("64:ff9b::6798:7343")
    t = validate_public_url("https://example.com/", resolver=lambda h, p: ["64:ff9b::6798:7343", "103.152.115.67"])
    assert t.ips


def test_default_resolver_prefers_ipv4(monkeypatch):
    import socket
    from app.connectors import url_safety
    fake = [(socket.AF_INET6, 1, 6, "", ("64:ff9b::6798:7343", 443, 0, 0)), (socket.AF_INET, 1, 6, "", ("103.152.115.67", 443))]
    monkeypatch.setattr(url_safety.socket, "getaddrinfo", lambda *a, **k: fake)
    assert url_safety.default_resolver("example.com", 443) == ["103.152.115.67", "64:ff9b::6798:7343"]
