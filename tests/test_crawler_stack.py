import pytest

pytest.importorskip("bs4")
pytest.importorskip("httpx")
pytest.importorskip("requests")
pytest.importorskip("parsel")

from bs4 import BeautifulSoup
import httpx
import requests
from parsel import Selector


HTML = """
<html><body>
<article class="card"><h2>Frostwork</h2><a href="/docs">Docs</a></article>
</body></html>
"""


def test_requests_session_cookie_and_response_primitives():
    session = requests.Session()
    session.cookies.set("sid", "droidpy", domain="example.com")
    assert session.cookies.get("sid", domain="example.com") == "droidpy"
    request = requests.Request("GET", "https://example.com/docs")
    prepared = session.prepare_request(request)
    assert prepared.method == "GET"
    assert prepared.url == "https://example.com/docs"


def test_httpx_client_cookie_and_request_primitives():
    client = httpx.Client()
    client.cookies.set("sid", "droidpy")
    request = client.build_request("GET", "https://example.com/docs")
    assert request.method == "GET"
    assert client.cookies.get("sid") == "droidpy"
    client.close()


def test_beautifulsoup_and_parsel_html_extraction():
    soup = BeautifulSoup(HTML, "html.parser")
    assert soup.select_one("article.card h2").get_text() == "Frostwork"
    selector = Selector(text=HTML)
    assert selector.css("article.card h2::text").get() == "Frostwork"
    assert selector.xpath("//article/@class").get() == "card"
