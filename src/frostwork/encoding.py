"""Pure-Python encoding compatibility surface used by w3lib 2.6 on Android.

This module implements the Frostwork encoding API consumed by w3lib. It is an
Android fallback, not a complete WHATWG Encoding Standard implementation.
"""
from __future__ import annotations

import codecs
import re
from html.parser import HTMLParser
from typing import Optional

_LABELS = {
    "utf-8": "UTF-8",
    "utf8": "UTF-8",
    "unicode-1-1-utf-8": "UTF-8",
    "ascii": "windows-1252",
    "us-ascii": "windows-1252",
    "iso-8859-1": "windows-1252",
    "iso8859-1": "windows-1252",
    "latin1": "windows-1252",
    "latin-1": "windows-1252",
    "l1": "windows-1252",
    "cp1252": "windows-1252",
    "windows-1252": "windows-1252",
    "utf-16": "UTF-16LE",
    "utf-16le": "UTF-16LE",
    "utf-16-le": "UTF-16LE",
    "utf-16be": "UTF-16BE",
    "utf-16-be": "UTF-16BE",
    "shift_jis": "Shift_JIS",
    "shift-jis": "Shift_JIS",
    "cp932": "Shift_JIS",
    "ms-kanji": "Shift_JIS",
    "sjis": "Shift_JIS",
    "windows-31j": "Shift_JIS",
    "x-sjis": "Shift_JIS",
    "euc-jp": "EUC-JP",
    "euc_jp": "EUC-JP",
    "gbk": "GBK",
    "gb2312": "GBK",
    "gb_2312-80": "GBK",
    "gb-2312-80": "GBK",
    "big5": "Big5",
    "big5-hkscs": "Big5",
    "euc-kr": "EUC-KR",
    "euc_kr": "EUC-KR",
    "cp949": "EUC-KR",
    "cp874": "windows-874",
    "cp866": "IBM866",
    "big5hkscs": "Big5",
    "mac-roman": "macintosh",
    "gb18030": "gb18030",
    "iso-2022-jp": "ISO-2022-JP",
    "iso-8859-8-i": "ISO-8859-8-I",
    "iso8859-8-i": "ISO-8859-8-I",
    "iso-8859-2": "ISO-8859-2",
    "iso8859-2": "ISO-8859-2",
    "iso-8859-5": "ISO-8859-5",
    "iso8859-5": "ISO-8859-5",
    "iso-8859-7": "ISO-8859-7",
    "iso8859-7": "ISO-8859-7",
    "iso-8859-8": "ISO-8859-8",
    "iso8859-8": "ISO-8859-8",
    "iso-8859-9": "windows-1254",
    "latin5": "windows-1254",
    "windows-874": "windows-874",
    "tis-620": "windows-874",
    "koi8-r": "KOI8-R",
    "koi8-u": "KOI8-U",
    "ibm866": "IBM866",
    "macintosh": "macintosh",
    "x-mac-cyrillic": "x-mac-cyrillic",
    "x-user-defined": "x-user-defined",
    "replacement": "replacement",
    "iso-2022-kr": "replacement",
    "hz-gb-2312": "replacement",
}
for _number in range(0, 9):
    _LABELS[f"windows-125{_number}"] = f"windows-125{_number}"
    _LABELS[f"cp125{_number}"] = f"windows-125{_number}"
for _number in (3, 4, 6, 10, 11, 13, 14, 15, 16):
    _LABELS[f"iso-8859-{_number}"] = f"ISO-8859-{_number}"
    _LABELS[f"iso8859-{_number}"] = f"ISO-8859-{_number}"

_CODECS = {
    "UTF-8": "utf-8",
    "UTF-16LE": "utf-16-le",
    "UTF-16BE": "utf-16-be",
    "Shift_JIS": "cp932",
    "EUC-JP": "euc_jp",
    "GBK": "gbk",
    "Big5": "big5hkscs",
    "EUC-KR": "cp949",
    "IBM866": "cp866",
    "gb18030": "gb18030",
    "ISO-2022-JP": "iso2022_jp",
    "ISO-8859-8-I": "iso8859-8",
    "macintosh": "mac_roman",
    "x-mac-cyrillic": "mac_cyrillic",
    "windows-874": "cp874",
    "KOI8-R": "koi8-r",
    "KOI8-U": "koi8-u",
}
for _number in range(0, 9):
    _CODECS[f"windows-125{_number}"] = f"cp125{_number}"
for _number in (2, 3, 4, 5, 6, 7, 8, 10, 11, 13, 14, 15, 16):
    _CODECS[f"ISO-8859-{_number}"] = f"iso8859-{_number}"


def resolve_label(label: str) -> Optional[str]:
    if not isinstance(label, str):
        return None
    return _LABELS.get(label.strip().lower().replace("_", "-"))


def codec_name(label: str) -> Optional[str]:
    name = resolve_label(label)
    return None if name is None else _CODECS.get(name, name.lower())


def bom_encoding(body) -> Optional[tuple[str, int]]:
    raw = bytes(body)
    if raw.startswith(codecs.BOM_UTF8):
        return "UTF-8", 3
    if raw.startswith(codecs.BOM_UTF16_LE):
        return "UTF-16LE", 2
    if raw.startswith(codecs.BOM_UTF16_BE):
        return "UTF-16BE", 2
    if raw.startswith(b"<\x00?\x00x\x00m\x00l\x00"):
        return "UTF-16LE", 0
    if raw.startswith(b"\x00<\x00?\x00x\x00m\x00l"):
        return "UTF-16BE", 0
    return None


def _charset(value: str) -> Optional[str]:
    match = re.search(r"charset\s*=\s*['\"]?([^;\s,'\"]+)", value, re.I)
    return resolve_label(match.group(1)) if match else None


class _MetaScanner(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.result = None
        self._ignored_depth = 0

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in ("template", "noscript"):
            self._ignored_depth += 1
            return
        if self.result is not None or self._ignored_depth or tag != "meta":
            return
        values = {}
        for key, value in attrs:
            if key and key.lower() not in values:
                values[key.lower()] = value or ""
        if "charset" in values:
            self.result = resolve_label(values["charset"])
        elif values.get("http-equiv", "").strip().lower() == "content-type":
            self.result = _charset(values.get("content", ""))

    def handle_startendtag(self, tag, attrs):
        tag = tag.lower()
        self.handle_starttag(tag, attrs)
        if tag in ("template", "noscript") and self._ignored_depth:
            self._ignored_depth -= 1

    def handle_endtag(self, tag):
        if tag.lower() in ("template", "noscript") and self._ignored_depth:
            self._ignored_depth -= 1


def _prescan_bytes(raw: bytes) -> bytes:
    """First 1024 bytes unconditionally, then only the remaining head."""
    lower = raw.lower()
    head_end = lower.find(b"</head>")
    body_start = lower.find(b"<body")
    if head_end >= 0:
        head_limit = head_end + len(b"</head>")
    elif body_start >= 0:
        head_limit = body_start
    else:
        head_limit = len(raw)
    return raw[:min(len(raw), max(1024, head_limit))]


def declared_encoding(body) -> Optional[str]:
    raw = bytes(body)
    bom = bom_encoding(raw)
    if bom is not None:
        label, length = bom
        if label == "UTF-8":
            text = raw[length:].decode("latin-1")
        else:
            codec = "utf-16-le" if label == "UTF-16LE" else "utf-16-be"
            text = raw[length:].decode(codec, "ignore")
    else:
        text = raw.decode("latin-1")

    # XML declarations are recognized only at byte offset zero.
    xml = re.match(r"""^<\?xml\s+[^>]*encoding\s*=\s*['"]([^'"]+)['"]""", text, re.I)
    if xml:
        name = resolve_label(xml.group(1))
        if name:
            return "UTF-8" if name in ("UTF-16LE", "UTF-16BE") else name

    scanner = _MetaScanner()
    try:
        scanner.feed(_prescan_bytes(raw).decode("latin-1"))
        scanner.close()
    except Exception:
        pass
    name = scanner.result
    if name in ("UTF-16LE", "UTF-16BE"):
        return "UTF-8"
    if name == "x-user-defined":
        return "windows-1252"
    return name




def decode(body, label: str) -> str:
    """Decode bytes with the WHATWG encoding named by *label*."""
    name = resolve_label(label)
    if name is None:
        raise LookupError(f"unknown encoding: {label}")
    raw = bytes(body)
    if name == "replacement":
        return "" if not raw else "�"
    if name == "x-user-defined":
        return "".join(
            chr(byte) if byte < 128 else chr(0xF780 + byte - 128)
            for byte in raw
        )
    codec = _CODECS.get(name)
    if codec is None:
        raise LookupError(f"unsupported encoding: {name}")
    return raw.decode(codec, "replace")

def autodetect_encoding(body, *, url: Optional[str] = None) -> str:
    """Guess an undeclared encoding using URL defaults and a pure-Python detector."""
    raw = bytes(body)
    try:
        raw.decode("utf-8")
        valid_utf8 = True
    except UnicodeDecodeError:
        valid_utf8 = False

    host = ""
    scheme = ""
    if url:
        from urllib.parse import urlsplit

        try:
            parsed = urlsplit(url)
            host = (parsed.hostname or "").lower()
            scheme = parsed.scheme.lower()
        except ValueError:
            pass
    suffix = host.rsplit(".", 1)[-1] if "." in host else ""
    defaults = {
        "com": "windows-1252",
        "de": "windows-1252",
        "fr": "windows-1252",
        "uk": "windows-1252",
        "br": "windows-1252",
        "in": "windows-1252",
        "jp": "Shift_JIS",
        "cn": "GBK",
        "tw": "Big5",
        "hk": "Big5",
        "kr": "EUC-KR",
        "ru": "windows-1251",
        "ua": "windows-1251",
        "bg": "windows-1251",
        "rs": "windows-1251",
        "gr": "ISO-8859-7",
        "cz": "windows-1250",
        "hu": "ISO-8859-2",
        "pl": "ISO-8859-2",
        "il": "windows-1255",
        "th": "windows-874",
        "tr": "windows-1254",
        "vn": "windows-1258",
        "lt": "windows-1257",
        "lv": "windows-1257",
        "eg": "windows-1256",
        "ir": "windows-1256",
        "sa": "windows-1256",
        "by": "windows-1251",
    }
    if valid_utf8:
        if scheme in ("http", "https"):
            return defaults.get(suffix, "windows-1252")
        return "UTF-8"

    # charset-normalizer is pure Python and covers common legacy encodings. It
    # is a best-effort substitute for upstream's chardetng implementation.
    try:
        from charset_normalizer import from_bytes

        match = from_bytes(raw).best()
        if match is not None:
            label = resolve_label(match.encoding)
            if label and label not in ("UTF-8", "replacement"):
                return label
    except (ImportError, LookupError, ValueError):
        pass
    return defaults.get(suffix, "windows-1252")


def detect_encoding(html, encoding: Optional[str] = None, *, content_type: Optional[str] = None,
                    url: Optional[str] = None, explain: bool = False):
    if isinstance(html, str):
        result, source = "UTF-8", "str"
    else:
        raw = bytes(html)
        bom = bom_encoding(raw)
        if bom:
            result, source = bom[0], "bom" if bom[1] else "utf16-prefix"
        elif encoding and resolve_label(encoding):
            result, source = resolve_label(encoding), "encoding"
        elif content_type and _charset(content_type):
            result, source = _charset(content_type), "content-type"
        else:
            result = declared_encoding(raw)
            if result is not None:
                xml_match = re.match(r"""^<\?xml\s+[^>]*encoding\s*=\s*['"]([^'"]+)['"]""", raw[:1024].decode("latin-1"), re.I)
                source = "xml-declaration" if xml_match else "meta"
            else:
                result = autodetect_encoding(raw, url=url)
                try:
                    from urllib.parse import urlsplit

                    scheme = urlsplit(url).scheme.lower() if url else ""
                    raw.decode("utf-8")
                    valid_utf8 = True
                except (UnicodeDecodeError, ValueError):
                    valid_utf8 = False
                    scheme = ""
                source = "default" if valid_utf8 and scheme in ("http", "https") else "utf8" if valid_utf8 else "autodetect"
    return (result, source) if explain else result


__all__ = [
    "autodetect_encoding", "bom_encoding", "codec_name", "declared_encoding",
    "decode", "detect_encoding", "resolve_label",
]
