"""Integration checks against the real w3lib 2.6.0 call sites.

The test job installs the private Android distribution alias before w3lib so
its declared frostwork>=0.2.2 dependency resolves to this pure-Python package.
"""
import importlib.metadata

import pytest

pytest.importorskip("w3lib")

from w3lib.encoding import html_encoding, html_to_unicode, read_bom, resolve_encoding
from w3lib.html import get_base_url, get_meta_refresh


def test_w3lib_dependency_resolves_to_android_compat_distribution():
    assert importlib.metadata.version("frostwork") == "0.3.1+android"


def test_w3lib_valid_utf8_network_detection_uses_domain_default():
    body = "東京 café".encode("utf-8")
    assert html_encoding(None, body, url="https://example.jp/") == "cp932"
    assert html_encoding(None, body, url="https://example.com/") == "cp1252"
    assert html_to_unicode(None, body) == ("utf-8", "東京 café")


def test_w3lib_legacy_encoding_detection_uses_japanese_domain_fallback():
    body = bytes((0x82, 0xA0))
    assert html_encoding(None, body, url="https://example.jp/") == "cp932"
    assert html_to_unicode(None, body, url="https://example.jp/") == (
        "cp932",
        "あ",
    )


def test_w3lib_encoding_alias_and_bom_contract():
    assert resolve_encoding("latin1") == "cp1252"
    assert resolve_encoding("gb_2312-80") == "gbk"
    assert resolve_encoding("utf-32") is None
    assert read_bom(b"\xff\xfe\x34\x6c") == ("utf-16-le", b"\xff\xfe")


def test_w3lib_base_url_uses_first_href_even_when_empty():
    html = '<base href=""><base href="/later/">'
    assert get_base_url(html, "https://example.com/start") == "https://example.com/start"


def test_w3lib_meta_refresh_uses_shortest_delay_and_later_tie():
    html = """
    <base href="/shop/">
    <meta http-equiv="refresh" content="8;url=later">
    <meta http-equiv="refresh" content="2;url=earlier">
    """
    assert get_meta_refresh(html, "https://example.com/start") == (
        2.0,
        "https://example.com/shop/earlier",
    )


def test_w3lib_meta_refresh_ignores_script_and_template_content():
    html = """
    <script><meta http-equiv="refresh" content="0;url=/script"></script>
    <template><meta http-equiv="refresh" content="0;url=/template"></template>
    <meta http-equiv="refresh" content="3;url=/real">
    """
    assert get_meta_refresh(html, "https://example.com/start") == (
        3.0,
        "https://example.com/real",
    )


def test_w3lib_meta_refresh_without_url_reloads_base_url():
    html = '<base href="/shop/"><meta http-equiv="refresh" content="0.5">'
    assert get_meta_refresh(html, "https://example.com/start") == (
        0.0,
        "https://example.com/shop/",
    )
