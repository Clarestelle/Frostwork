from importlib.metadata import version

import pytest

from frostwork import Page, UnsupportedSelector, navigation


def test_distribution_metadata():
    assert version("droidpy-frostwork-compat") == "0.3.1+android"


def test_navigation_base_and_refresh():
    html = b'<base href="/shop/"><meta http-equiv="refresh" content="5;url=sale"><h1>Mug</h1>'
    nav = navigation(html, "https://example.com/p")
    assert nav.base_url == "https://example.com/shop/"
    assert nav.meta_refresh.delay == 5.0
    assert nav.meta_refresh.url == "https://example.com/shop/sale"


def test_navigation_uses_shortest_refresh_and_later_tie():
    html = """<noscript><meta http-equiv="refresh" content="0;url=/disabled"></noscript>
    <meta http-equiv="refresh" content="8;url=/later">
    <meta http-equiv="refresh" content="2;url=/first">
    <meta http-equiv="refresh" content="2;url=/tie">"""
    nav = navigation(html, "https://example.com/page")
    assert nav.meta_refresh == (2.0, "https://example.com/tie")


def test_navigation_can_disable_base_and_refresh():
    nav = navigation(
        '<base href="/new/"><meta http-equiv="refresh" content="0;url=/next">',
        "https://example.com/start",
        base_url=False,
        meta_refresh=False,
    )
    assert nav.base_url is None
    assert nav.meta_refresh is None


def test_css_and_xpath_multifield_extraction():
    html = b"""<main><article class='product'><h1>Widget</h1>
    <span class='price'>$9</span><img src='/a.png'><img src='/b.png'></article></main>"""
    page = (
        Page()
        .field("name", "article.product h1::text")
        .field("price", ".price::text")
        .field_all("images", "img::attr(src)")
        .field_join("summary", "//article[@class='product']/h1/text()", " ", syntax="xpath")
    )
    item = page.extract(html)
    assert item.to_dict() == {
        "name": "Widget",
        "price": "$9",
        "images": ["/a.png", "/b.png"],
        "summary": "Widget",
    }
    assert item.get_all("images") == ["/a.png", "/b.png"]


def test_child_and_attribute_selectors():
    html = "<div id='root'><a class='active' href='/one'>One</a><section><a class='active' href='/nested'>Nested</a><a href='/two'>Two</a></section></div>"
    item = Page().field_all("links", "#root > a.active::attr(href)").extract(html)
    assert item.value("links") == ["/one"]


def test_xpath_descendant_axis():
    html = "<div><section><a>Nested</a></section><a>Direct</a></div>"
    item = Page().field_all("links", "//div//a/text()", syntax="xpath").extract(html)
    assert item.value("links") == ["Nested", "Direct"]


def test_explicit_encoding_and_content_type_charset():
    html = "café".encode("latin-1")
    item = Page().field_join("text", "p::text", "").extract(
        b"<p>" + html + b"</p>", content_type="text/html; charset=latin-1"
    )
    assert item.get("text") == "café"


def test_unsupported_css_is_explicit():
    with pytest.raises(UnsupportedSelector):
        Page().field("x", "a:hover").extract("<a>link</a>")


def test_w3lib_encoding_api_surface():
    from frostwork.encoding import (
        bom_encoding, codec_name, declared_encoding, decode, detect_encoding,
    )
    assert bom_encoding(b"\xef\xbb\xbfhello") == ("UTF-8", 3)
    assert codec_name("latin1") == "cp1252"
    assert declared_encoding(b'<meta charset="gbk">') == "GBK"
    assert decode(bytes((99, 97, 102, 233)), "x-user-defined") == "caf"
    assert detect_encoding(b"<p>hello</p>") == "UTF-8"


def test_navigation_refresh_uses_base_when_base_result_is_disabled():
    html = b'<base href="/shop/"><template><meta http-equiv="refresh" content="0;url=/ignored"></template><meta http-equiv="refresh" content="1.8 url=deal">'
    nav = navigation(html, "https://example.com/start", base_url=False)
    assert nav.base_url is None
    assert nav.meta_refresh == (1.0, "https://example.com/shop/deal")


def test_page_extract_uses_bom_and_forced_encoding_precedence():
    html = b"\xef\xbb\xbf<p>caf\xc3\xa9</p>"
    item = Page().field_join("text", "p::text", "").extract(
        html, encoding="windows-1252", url="https://example.com/"
    )
    assert item.get("text") == "café"

    forced = Page().field("text", "p::text").extract(
        b'<meta charset="windows-1252"><p>caf\xe9</p>',
        encoding="windows-1252", content_type="text/html; charset=utf-8",
    )
    assert forced.get("text") == "café"


def test_encoding_aliases_and_utf16_xml_prefix():
    from frostwork.encoding import bom_encoding, codec_name, declared_encoding, decode
    assert codec_name("gb_2312-80") == "gbk"
    assert decode(bytes((99, 97, 102, 233)), "x-user-defined") == "caf"
    xml = '<?xml version="1.0" encoding="utf-16"?>'.encode("utf-16-le")
    assert bom_encoding(xml) == ("UTF-16LE", 0)
    assert declared_encoding(xml) == "UTF-8"


def test_page_extract_uses_bom_and_forced_encoding_precedence():
    html = b"\xef\xbb\xbf<p>caf\xc3\xa9</p>"
    item = Page().field("text", "p::text").extract(
        html, encoding="windows-1252", url="https://example.com/"
    )
    assert item.get("text") == "café"

    forced = Page().field("text", "p::text").extract(
        b'<meta charset="windows-1252"><p>caf\xe9</p>',
        encoding="windows-1252", content_type="text/html; charset=utf-8",
    )
    assert forced.get("text") == "café"


def test_japanese_domain_and_replacement_encoding_fallback():
    from frostwork.encoding import codec_name, decode, detect_encoding
    body = bytes((0x82, 0xa0))
    assert detect_encoding(body, url="https://example.jp/") == "Shift_JIS"
    assert decode(body, "Shift_JIS") == "あ"
    assert codec_name("iso-2022-kr") == "replacement"
    assert decode(b"not-empty", "iso-2022-kr") == "�"



def test_extract_non_strict_keeps_supported_fields_and_empty_unsupported_column():
    page = Page(strict=False).field("title", "h1::text").field("unsupported", "a:hover")
    item = page.extract("<main><h1>Ready</h1></main>")
    assert item.to_dict() == {"title": "Ready", "unsupported": None}
    assert item.get_all("unsupported") == []


def test_page_non_strict_empty_values_follow_field_mode():
    page = (
        Page()
        .field("one", "a:focus")
        .field_all("many", "a:nth-child(2)")
        .field_join("joined", "a + b")
    )
    item = page.extract("<main></main>", strict=False)
    assert item.to_dict() == {"one": None, "many": [], "joined": ""}
    assert item.get_all("one") == []
    assert item.get_all("many") == []


def test_html_parser_handles_comments_void_elements_and_entities():
    html = """<main><!-- ignored --><img src='/cover.png'><p>Tom &amp; Jerry<br> café</p></main>"""
    item = (
        Page()
        .field_join("text", "p::text", "")
        .field("image", "img::attr(src)")
        .extract(html)
    )
    assert item.value("text") == "Tom & Jerry café"
    assert item.get("image") == "/cover.png"


def test_unsupported_selector_in_non_strict_mode_does_not_hide_other_errors():
    page = Page().field("bad", "a:hover").field("good", "p::text")
    item = page.extract("<p>ok</p>", strict=False)
    assert item.get("bad") is None
    assert item.get("good") == "ok"



def test_navigation_first_empty_base_href_freezes_document_url():
    html = '<base href=""><base href="/later/"><p>page</p>'
    nav = navigation(html, "https://example.com/start")
    assert nav.base_url == "https://example.com/start"


def test_navigation_ignores_script_and_template_but_respects_scripting_flag():
    html = """
    <script><meta http-equiv="refresh" content="0;url=/script"></script>
    <template><meta http-equiv="refresh" content="0;url=/template"></template>
    <noscript><meta http-equiv="refresh" content="4;url=/noscript"></noscript>
    <meta http-equiv="refresh" content="9;url=/real">
    """
    enabled = navigation(html, "https://example.com/page")
    disabled = navigation(html, "https://example.com/page", scripting=False)
    assert enabled.meta_refresh == (9.0, "https://example.com/real")
    assert disabled.meta_refresh == (4.0, "https://example.com/noscript")


def test_navigation_refresh_without_target_reloads_effective_base():
    html = '<base href="/shop/"><meta http-equiv="refresh" content="0.9">'
    nav = navigation(html, "https://example.com/start")
    assert nav.meta_refresh == (0.0, "https://example.com/shop/")


def test_navigation_ignores_base_inside_script_and_noscript():
    html = """
    <script><base href="/script/"></script>
    <noscript><base href="/noscript/"></noscript>
    <base href="/real/">
    """
    nav = navigation(html, "https://example.com/start")
    assert nav.base_url == "https://example.com/real/"
    disabled = navigation(html, "https://example.com/start", scripting=False)
    assert disabled.base_url == "https://example.com/noscript/"


def test_valid_utf8_uses_network_domain_default_or_local_utf8():
    from frostwork.encoding import autodetect_encoding, detect_encoding

    body = "東京 café".encode("utf-8")
    assert autodetect_encoding(body, url="https://example.jp/") == "Shift_JIS"
    assert autodetect_encoding(body, url="https://example.com/") == "windows-1252"
    assert autodetect_encoding(body) == "UTF-8"
    assert detect_encoding(body, url="https://example.jp/") == "Shift_JIS"


def test_invalid_utf8_uses_conservative_region_fallbacks():
    from frostwork.encoding import autodetect_encoding

    body = bytes((0x82, 0xA0))
    assert autodetect_encoding(body, url="https://example.jp/") == "Shift_JIS"
    assert autodetect_encoding(body, url="https://example.com/") == "Shift_JIS"



def test_autodetect_supports_common_legacy_encodings_without_native_extensions():
    from frostwork.encoding import autodetect_encoding, decode

    japanese = "日本語のウェブページです。".encode("cp932")
    assert autodetect_encoding(japanese, url="https://example.jp/") == "Shift_JIS"
    assert decode(japanese, "Shift_JIS") == "日本語のウェブページです。"


def test_detect_encoding_explain_reports_network_default_and_local_utf8():
    from frostwork.encoding import detect_encoding

    body = "<p>plain ascii</p>".encode()
    assert detect_encoding(body, url="https://example.com/", explain=True) == (
        "windows-1252",
        "default",
    )
    assert detect_encoding(body, explain=True) == ("UTF-8", "utf8")



def test_upstream_page_api_cardinality_groups_and_item_shapes():
    html = """<html><body>
    <section class="card"><h2>First</h2><a href="/one">One</a><p>alpha <b>bold</b> omega</p></section>
    <section class="card"><h2>Second</h2><a href="/two">Two</a><p>beta</p></section>
    </body></html>"""
    page = (
        Page()
        .field("title", "h2::text")
        .field_all("links", "a::attr(href)")
        .field_join("copy", "p::text", " ")
        .many("cards", "section.card", {
            "title": "h2::text",
            "links": ("a::attr(href)", "all"),
        })
        .one("first", "section.card", {"heading": "h2::text"})
    )
    item = page.extract(html)
    assert item.value("title") == "First"
    assert item.get("title") == "First"
    assert item.get_all("title") == ["First"]
    assert item.value("links") == ["/one", "/two"]
    assert item.value("cards") == [
        {"title": "First", "links": ["/one"]},
        {"title": "Second", "links": ["/two"]},
    ]
    assert item.value("first") == {"heading": "First"}
    assert item.to_dict()["first"] == {"heading": "First"}
    assert "missing" not in item.empty_fields()
    assert item.to_json().startswith("{")


def test_primitive_extract_grouped_and_schema_check():
    from frostwork import check, extract_grouped

    html = """<html><body>
    <section class="card"><h2>First</h2><a href="/one">One</a></section>
    <section class="card"><h2>Second</h2><a href="/two">Two</a></section>
    </body></html>"""
    flat, grouped = extract_grouped(
        html,
        ["h2::text"],
        [("section.card", {"heading": "h2::text", "link": "a::attr(href)"})],
    )
    assert flat == [["First", "Second"]]
    assert grouped == [[
        [["First"], ["/one"]],
        [["Second"], ["/two"]],
    ]]
    assert check({"heading": "h2::text"}).ok
    assert not check({"bad": "a:hover:not("}).ok


def test_page_rejects_duplicate_field_names_and_unsupported_parser_mode():
    page = Page().field("name", "h2::text")
    with pytest.raises(ValueError):
        page.field("name", "p::text")
    with pytest.raises(ValueError):
        Page(parser="unsupported")



def test_item_validation_required_counts_and_group_subfields():
    page = (
        Page()
        .field("title", "h1::text")
        .field_all("images", "img::attr(src)")
        .many("offers", ".offer", {
            "price": ".price::text",
            "name": "h2::text",
        })
    )
    html = """
    <h1>Catalog</h1><img src="/a.png"><img src="/b.png">
    <div class="offer"><h2>Basic</h2><span class="price">$5</span></div>
    <div class="offer"><h2>Missing price</h2></div>
    """
    item = page.extract(html)
    report = item.validate(
        required=["title", "images"],
        counts={"images": (1, 3), "offers": (1, 4)},
        group_required={"offers": ["price"]},
    )
    assert not report.ok
    assert any(issue.field == "offers[1].price" for issue in report.issues)
    assert item.empty_fields() == []


def test_item_validation_reports_missing_required_and_transform_failures():
    from frostwork import FieldProcessingError, ItemValidationError

    page = Page().field("title", "h1::text", map=lambda value: 1 / 0)
    item = page.extract("<main></main>")
    report = item.validate(required=["title"])
    assert not report.ok
    assert report.states["title"] == "no_match"
    with pytest.raises(FieldProcessingError):
        item.value("title")
    with pytest.raises(ItemValidationError):
        report.raise_for_status()


def test_page_extract_response_and_navigation_combined_api():
    from types import SimpleNamespace

    page = Page().field("title", "h1::text")
    response = SimpleNamespace(
        body=b"<h1>Response</h1>",
        headers={"Content-Type": b"text/html; charset=utf-8"},
        url="https://example.com/page",
        _encoding=None,
    )
    assert page.extract_response(response).value("title") == "Response"
    item, nav = page.extract_with_navigation(
        '<base href="/shop/"><h1>Combined</h1>',
        "https://example.com/page",
    )
    assert item.value("title") == "Combined"
    assert nav.base_url == "https://example.com/shop/"


def test_group_container_unsupported_is_empty_only_in_non_strict_mode():
    page = Page(strict=False).many("rows", "div:unsupported", {"title": "h2::text"})
    item = page.extract("<main><h2>ignored</h2></main>")
    assert item.value("rows") == []
    assert item.empty_fields() == ["rows"]



def test_encoding_prescan_continues_through_long_head_but_not_late_body():
    from frostwork.encoding import declared_encoding

    long_head = b"<html><head><!--" + b"x" * 1100 + b'--><meta charset="gbk"></head><body></body></html>'
    late_body = b"<html><head></head><body>" + b"x" * 1100 + b'<meta charset="gbk"></body></html>'
    early_body = b"<html><head></head><body>" + b"x" * 400 + b'<meta charset="gbk"></body></html>'
    assert declared_encoding(long_head) == "GBK"
    assert declared_encoding(late_body) is None
    assert declared_encoding(early_body) == "GBK"


def test_encoding_prescan_ignores_template_noscript_and_xml_leading_space():
    from frostwork.encoding import declared_encoding

    hidden = b'<template><meta charset="gbk"></template><noscript><meta charset="shift_jis"></noscript>'
    assert declared_encoding(hidden) is None
    assert declared_encoding(b'  <?xml version="1.0" encoding="gbk"?>') is None
    assert declared_encoding(b'<?xml version="1.0" encoding="gbk"?>') == "GBK"



@pytest.mark.parametrize(
    ("tld", "expected"),
    [
        ("com", "windows-1252"), ("de", "windows-1252"), ("fr", "windows-1252"),
        ("uk", "windows-1252"), ("br", "windows-1252"), ("in", "windows-1252"),
        ("jp", "Shift_JIS"), ("cn", "GBK"), ("tw", "Big5"), ("hk", "Big5"),
        ("kr", "EUC-KR"), ("ru", "windows-1251"), ("ua", "windows-1251"),
        ("bg", "windows-1251"), ("rs", "windows-1251"), ("gr", "ISO-8859-7"),
        ("cz", "windows-1250"), ("hu", "ISO-8859-2"), ("pl", "ISO-8859-2"),
        ("il", "windows-1255"), ("th", "windows-874"), ("tr", "windows-1254"),
        ("vn", "windows-1258"), ("lt", "windows-1257"), ("lv", "windows-1257"),
        ("eg", "windows-1256"), ("ir", "windows-1256"), ("sa", "windows-1256"),
        ("by", "windows-1251"),
    ],
)
def test_valid_utf8_network_default_matches_supported_tld_table(tld, expected):
    from frostwork.encoding import autodetect_encoding

    assert autodetect_encoding("café".encode("utf-8"), url=f"https://example.{tld}/") == expected



@pytest.mark.parametrize(
    ("declaration", "expected"),
    [
        (b'<meta data-http-equiv="content-type" content="text/html; charset=big5">', None),
        (b'<meta http-equiv="refresh" content="0;url=/x?charset=big5">', None),
        (b'<meta http-equiv="content-type" content="text/html" data-note="charset=big5">', None),
        (b'<meta http-equiv="Content-Type" content="text/html; charset=windows-1252" title="a>b">', "windows-1252"),
        (b"<meta charset\n=\nwindows-1252>", "windows-1252"),
        (b"<!-- <meta charset=big5> -->", None),
        (b'<meta content="text/html; charset=big5">', None),
        (b'<meta http-equiv="Content-Type" content="text/html; charset=windows-1252">', "windows-1252"),
        (b"<meta charset=utf-8>", "UTF-8"),
    ],
)
def test_html_meta_encoding_prescan_uses_real_attributes_only(declaration, expected):
    from frostwork.encoding import declared_encoding

    assert declared_encoding(declaration) == expected


def test_xml_declaration_precedes_later_meta_and_content_type():
    from frostwork.encoding import detect_encoding

    html = b'<?xml version="1.0" encoding="windows-1252"?><html><head><meta charset="utf-8"></head><body>caf\xe9</body></html>'
    assert detect_encoding(html, explain=True) == (
        "windows-1252",
        "xml-declaration",
    )
