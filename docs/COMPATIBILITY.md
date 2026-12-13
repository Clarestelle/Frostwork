# Compatibility matrix

This document describes the recovered 0.3.1+android baseline. It is intentionally conservative: passing the listed tests does not imply standards-complete browser parsing.

## Navigation

| Capability | Status | Notes |
|---|---|---|
| `navigation(html, url, encoding=None, content_type=None, base_url=True, meta_refresh=True, scripting=True)` | Implemented subset | Returns `Navigation(base_url, meta_refresh)`. |
| First `<base href>` element | Implemented subset | First href attribute freezes the base, including empty values; resolved with `urllib.parse.urljoin`. |
| Meta refresh | Implemented subset | Selects the shortest delay; ties resolve to the later declaration. Template and script contents are ignored, and noscript behavior follows the scripting flag. |
| Ignore refresh inside `noscript` when scripting is enabled | Implemented | Uses ancestor inspection. |
| UTF-8 / UTF-16 BOM | Implemented | Decodes with replacement for invalid sequences. |
| Explicit encoding / HTTP charset / basic meta charset | Implemented | Valid UTF-8 network responses use a URL/TLD default; local or URL-less documents use UTF-8. Invalid streams use charset-normalizer as an approximate fallback. |

## Extraction

| API / syntax | Status |
|---|---|
| `Page.field(name, selector, syntax="css", map=None)` | Implemented |
| `Page.field_all(...)` | Implemented |
| `Page.field_join(..., separator="")` | Implemented |
| `Item.get()`, `value()`, `get_all()`, `to_dict()`, `to_json()`, `empty_fields()`, `validate()` | Implemented subset |
| `extract(html, queries, strict=True)` | Implemented; returns one list column per selector in query order |
| `extract_grouped(html, queries, groups, ...)` | Implemented subset; container-scoped groups return `[group][row][subfield][value]` |
| `Page.many()` / `Page.one()` | Implemented subset; nested subfields support first/all/join cardinality |
| `Page.check()` / `check()` | Implemented subset; compile-time selector audit without scanning HTML |
| `Page.extract_response()` / `extract_with_navigation()` | Implemented subset |
| CSS selectors | Implemented through `cssselect2`; common Selectors 4 syntax is supported, with explicit dynamic-state pseudo-class exclusions |
| CSS attribute presence, equality, and cssselect2-supported operators | Implemented subset |
| CSS descendant, child, sibling, groups, and structural pseudo-classes | Implemented subset |
| CSS `::text` and `::attr(name)` | Implemented extension |
| XPath 1.0/2.0 expressions | Implemented through `elementpath` XPath 2 parser; coverage is broader than the recovered hand-written subset |
| XPath predicates, functions, attributes, and text | Implemented subset through elementpath |
| XPath terminal `/text()` and `/@attr` | Implemented subset |

## Explicitly unsupported / not promised

- Full browser/upstream CSS parity, pseudo-element semantics beyond `::text`/`::attr`, and all CSS escaping edge cases.
- Exact upstream XPath support matrix and all namespace/extension edge cases.
- Exact Chrome/Firefox tree-construction parity for malformed markup; html5lib provides a standards-based pure-Python baseline.
- The optional lxml parser mode requires an externally installed lxml package.
- Complete WHATWG encoding sniffing and chardetng-identical detection.
- Streaming extraction, parser performance parity, and full upstream Frostwork API parity.

Unsupported syntax should raise `UnsupportedSelector` where detected. If a construct is not recognized correctly, add a regression test before claiming support.


## Real w3lib integration

The CI workflow installs the actual `w3lib==2.6.0` package on Python 3.11–3.14 and exercises its public encoding and HTML-navigation call paths against this implementation. The project also builds a local-only distribution alias named `frostwork` so pip can satisfy w3lib's declared dependency inside DroidPy. This alias is not a public PyPI release and must never be published there.


## Runtime dependencies

The default runtime dependencies are `html5lib`, `cssselect2`, `elementpath`, and `charset-normalizer`. They are pure-Python implementations with no Rust, Cargo, Maturin, lxml, C-extension, or platform-specific wheel requirement. An optional `parser="lxml"` mode uses lxml when it is installed. `charset-normalizer` is a best-effort substitute for upstream chardetng when a document is neither declared nor valid UTF-8; rare detector decisions can differ.
