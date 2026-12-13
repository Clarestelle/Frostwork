import asyncio

import pytest


def test_aiohttp_async_client_and_cookie_jar():
    aiohttp = pytest.importorskip("aiohttp")

    async def run():
        async with aiohttp.ClientSession() as session:
            session.cookie_jar.update_cookies({"sid": "droidpy"})
            assert session.cookie_jar.filter_cookies("https://example.com")["sid"].value == "droidpy"

    asyncio.run(run())


def test_cloudscraper_session_creation():
    cloudscraper = pytest.importorskip("cloudscraper")
    session = cloudscraper.create_scraper()
    assert session.headers.get("User-Agent")
    session.close()


def test_fake_useragent_local_database():
    module = pytest.importorskip("fake_useragent")
    agent = module.UserAgent()
    assert isinstance(agent.random, str) and agent.random


def test_feedparser_local_rss_document():
    feedparser = pytest.importorskip("feedparser")
    feed = feedparser.parse(
        """<?xml version="1.0"?><rss version="2.0"><channel><title>Demo</title>
        <item><title>Entry</title><link>https://example.com/1</link></item>
        </channel></rss>"""
    )
    assert feed.feed.title == "Demo"
    assert feed.entries[0].title == "Entry"


def test_jinja2_template_rendering():
    jinja2 = pytest.importorskip("jinja2")
    assert jinja2.Template("Hello {{ name }}").render(name="DroidPy") == "Hello DroidPy"


def test_bottle_route_registration():
    bottle = pytest.importorskip("bottle")
    app = bottle.Bottle()
    app.get("/health")(lambda: "ok")
    assert len(app.routes) == 1


def test_websockets_and_starlette_imports():
    websockets = pytest.importorskip("websockets")
    starlette = pytest.importorskip("starlette")
    assert websockets.__version__
    assert starlette.__version__


def test_pyjwt_encode_decode():
    jwt = pytest.importorskip("jwt")
    token = jwt.encode({"sub": "droidpy"}, "test-secret", algorithm="HS256")
    assert jwt.decode(token, "test-secret", algorithms=["HS256"])["sub"] == "droidpy"


def test_brotli_compression_roundtrip():
    brotli = pytest.importorskip("brotli")
    payload = b"DroidPy pure Python package compatibility"
    assert brotli.decompress(brotli.compress(payload)) == payload


def test_grpc_python_runtime_import():
    grpc = pytest.importorskip("grpc")
    assert grpc.__version__


def test_curl_cffi_session_creation():
    curl_cffi = pytest.importorskip("curl_cffi")
    session = curl_cffi.requests.Session()
    session.headers["User-Agent"] = "DroidPy"
    assert session.headers["User-Agent"] == "DroidPy"
    session.close()


def test_selectolax_html_parser_smoke():
    selectolax = pytest.importorskip("selectolax.lexbor")
    tree = selectolax.LexborHTMLParser("<article><h1>Ready</h1></article>")
    assert tree.css_first("h1").text() == "Ready"


def test_trafilatura_extracts_local_article():
    trafilatura = pytest.importorskip("trafilatura")
    html = "<html><body><article><h1>Title</h1><p>" + ("Useful article text. " * 20) + "</p></article></body></html>"
    result = trafilatura.extract(html)
    assert result and "Useful article text" in result
