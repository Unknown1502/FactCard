from app.connectors.extractor import extract_html, extract_plain

PAGE = """<html><head><title>Acme Pricing</title>
<meta property="article:modified_time" content="2026-03-01T10:00:00Z">
<script>alert('x')</script><style>.a{}</style></head>
<body><nav>Home Docs Login</nav>
<main><h1>Pricing</h1>
<div class="plan"><h2>Pro</h2><p>$29 per user / month, billed annually.</p><ul><li>Up to 5 projects</li><li>SSO is available on Enterprise only</li></ul></div>
<div class="plan"><h2>Enterprise</h2><p>Contact sales for pricing. Minimum 20 seats.</p></div></main>
<footer>Copyright</footer>
<div id="cookie-banner">Accept cookies</div></body></html>"""


def test_extracts_title_text_and_publication_metadata():
    p = extract_html(PAGE, "https://acme.test/pricing")
    assert p.title == "Acme Pricing"
    assert "$29 per user / month, billed annually." in p.text
    assert "Contact sales for pricing" in p.text
    assert "alert(" not in p.text and "Accept cookies" not in p.text and "Login" not in p.text
    assert p.published_at.year == 2026 and p.published_source == "meta:article:modified_time"


def test_script_never_survives_and_html_not_executed():
    p = extract_html("<body><p>Safe text here for extraction purposes.</p><script>steal()</script><img src=x onerror=steal()></body>")
    assert "steal" not in p.text


def test_low_content_flagged_for_js_only_pages():
    p = extract_html("<html><body><div id='root'></div><script>render()</script></body></html>")
    assert p.low_content and p.text == ""


def test_plain_text_passthrough():
    p = extract_plain("Line one\r\n\r\n\r\n\r\nLine   two")
    assert p.text == "Line one\n\nLine two"
