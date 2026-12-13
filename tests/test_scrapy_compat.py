import pytest

pytest.importorskip("scrapy")

from scrapy.http import HtmlResponse
from scrapy.selector import Selector

from w3lib.html import get_base_url, get_meta_refresh


HTML = b"""<!doctype html><html><head>
<base href="/shop/">
<meta http-equiv="refresh" content="5;url=later">
<meta http-equiv="refresh" content="2;url=earlier">
</head><body>
<section class="card"><h2>Catalog</h2><a href="item/1">Open</a></section>
</body></html>"""


def test_scrapy_response_selector_works_with_local_frostwork_provider():
    response = HtmlResponse(
        url="https://example.com/catalog",
        body=HTML,
        encoding="utf-8",
    )
    assert response.css("section.card h2::text").get() == "Catalog"
    assert response.css("section.card a::attr(href)").get() == "item/1"
    assert response.xpath("//section[@class='card']//a/@href").getall() == ["item/1"]
    assert response.urljoin(response.css("a::attr(href)").get()) == "https://example.com/shop/item/1"


def test_scrapy_selector_standalone_css_and_xpath_api():
    selector = Selector(text=HTML.decode("utf-8"))
    assert selector.css("h2::text").getall() == ["Catalog"]
    assert selector.xpath("//a/text()").get() == "Open"


def test_w3lib_helpers_used_by_scrapy_observe_frostwork_navigation():
    text = HTML.decode("utf-8")
    assert get_base_url(text, "https://example.com/catalog") == "https://example.com/shop/"
    assert get_meta_refresh(text, "https://example.com/catalog") == (
        2.0,
        "https://example.com/shop/earlier",
    )


def test_scrapy_response_decodes_declared_legacy_charset():
    body = b'<html><head><meta charset="windows-1252"></head><body><p>caf\xe9</p></body></html>'
    response = HtmlResponse(url="https://example.com/", body=body)
    assert "café" in response.text



def test_frostwork_optional_lxml_backend_works_with_termux_style_native_dependency():
    from frostwork import Page, extract

    html = """<html><body><section class="card"><h2>Catalog</h2>
    <a href="/item">Open</a></section></body></html>"""
    page = Page(parser="lxml").field("title", "h2::text").field_all(
        "links", "a::attr(href)"
    )
    item = page.extract(html)
    assert item.value("title") == "Catalog"
    assert item.value("links") == ["/item"]
    assert extract(html, ["//a/text()"], parser="lxml") == [["Open"]]
