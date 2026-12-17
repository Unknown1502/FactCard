import httpx
import pytest

from app.connectors.fetcher import SafeFetcher
from app.core.config import Settings

PUBLIC = lambda host, port: ["93.184.216.34"]  # noqa: E731


def make(handler, **overrides):
    s = Settings(fetch_min_interval_seconds=0, fetch_respect_robots=overrides.pop("robots", False), **overrides)
    return SafeFetcher(s, resolver=overrides.pop("resolver", PUBLIC), transport=httpx.MockTransport(handler),
                       sleep=lambda _: None)


def html_response(body="<html><title>T</title><body><p>hello world</p></body></html>", status=200, ctype="text/html; charset=utf-8", **kw):
    return httpx.Response(status, content=body.encode(), headers={"content-type": ctype}, **kw)


def test_success_preserves_urls_and_pins_ip():
    seen = {}

    def handler(req):
        seen["host_header"], seen["url_host"] = req.headers["host"], req.url.host
        return html_response()
    r = make(handler).fetch("https://example.com/pricing")
    assert r.ok and r.status_code == 200 and r.final_url == "https://example.com/pricing"
    assert seen == {"host_header": "example.com", "url_host": "93.184.216.34"}  # connection pinned, Host preserved
    assert b"hello world" in r.body


def test_private_target_rejected_without_request():
    called = []
    f = make(lambda req: called.append(1) or html_response(), resolver=lambda h, p: ["10.0.0.9"])
    r = f.fetch("http://intranet.example.com/")
    assert not r.ok and r.failure_category == "UNSAFE_URL" and not called


def test_redirect_to_private_address_is_blocked():
    def resolver(host, port):
        return ["10.0.0.1"] if host == "internal.example.com" else ["93.184.216.34"]

    def handler(req):
        return httpx.Response(302, headers={"location": "http://internal.example.com/admin"})
    r = make(handler, resolver=resolver).fetch("https://example.com/")
    assert r.failure_category == "UNSAFE_REDIRECT"


def test_redirect_to_metadata_ip_literal_blocked():
    import socket

    def resolver(host, port):
        return [socket.inet_ntoa(socket.inet_aton(host))] if host[0].isdigit() else ["93.184.216.34"]
    r = make(lambda req: httpx.Response(301, headers={"location": "http://169.254.169.254/latest/meta-data/"}),
             resolver=resolver).fetch("https://example.com/")
    assert r.failure_category == "UNSAFE_REDIRECT"


def test_redirect_to_non_http_scheme_blocked():
    r = make(lambda req: httpx.Response(302, headers={"location": "file:///etc/passwd"})).fetch("https://example.com/")
    assert r.failure_category == "UNSAFE_REDIRECT"


def test_redirect_followed_and_final_url_recorded():
    def handler(req):
        if req.headers["host"] == "example.com":
            return httpx.Response(301, headers={"location": "https://www.example.com/new"})
        return html_response()
    r = make(handler).fetch("https://example.com/old")
    assert r.ok and r.final_url == "https://www.example.com/new" and r.redirects == ["https://www.example.com/new"]


def test_redirect_loop_stops():
    r = make(lambda req: httpx.Response(302, headers={"location": "https://example.com/again"})).fetch("https://example.com/")
    assert r.failure_category == "TOO_MANY_REDIRECTS"


def test_oversize_body_aborted():
    big = "<p>" + "x" * 5000 + "</p>"
    r = make(lambda req: html_response(big), fetch_max_bytes=1000).fetch("https://example.com/")
    assert r.failure_category == "OVERSIZE" and not r.ok


def test_unsupported_content_type():
    r = make(lambda req: httpx.Response(200, content=b"%PDF", headers={"content-type": "application/pdf"})).fetch("https://example.com/a.pdf")
    assert r.failure_category == "UNSUPPORTED_CONTENT_TYPE" and r.manual_fallback_recommended


@pytest.mark.parametrize("status", [403, 404, 429, 500])
def test_http_errors_categorised(status):
    r = make(lambda req: httpx.Response(status, content=b"no")).fetch("https://example.com/")
    assert r.failure_category == "HTTP_ERROR" and r.status_code == status and f"HTTP {status}" in r.failure_reason


def test_timeout_categorised():
    def handler(req):
        raise httpx.ReadTimeout("slow", request=req)
    assert make(handler).fetch("https://example.com/").failure_category == "TIMEOUT"


def test_robots_disallow_respected():
    def handler(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(200, content=b"User-agent: *\nDisallow: /private\n", headers={"content-type": "text/plain"})
        return html_response()
    f = make(handler, robots=True)
    assert f.fetch("https://example.com/private/pricing").failure_category == "ROBOTS_DISALLOWED"
    assert f.fetch("https://example.com/pricing").ok


def test_robots_404_means_allowed_and_5xx_means_not_fetched():
    ok = make(lambda req: httpx.Response(404) if req.url.path == "/robots.txt" else html_response(), robots=True)
    assert ok.fetch("https://example.com/").ok
    bad = make(lambda req: httpx.Response(503) if req.url.path == "/robots.txt" else html_response(), robots=True)
    assert bad.fetch("https://example.com/").failure_category == "ROBOTS_UNAVAILABLE"


def test_decoded_size_enforced_for_compressed_bodies():
    import gzip
    payload = gzip.compress(b"<p>" + b"a" * 200_000 + b"</p>")  # tiny on the wire, large decoded
    r = make(lambda req: httpx.Response(200, content=payload, headers={"content-type": "text/html", "content-encoding": "gzip"}),
             fetch_max_bytes=10_000).fetch("https://example.com/")
    assert r.failure_category == "OVERSIZE"
