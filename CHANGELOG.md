# Changelog

## 0.2.2+android — recovered baseline

- Preserves DroidPy's pure-Python navigation and common extraction implementation.
- Carries forward the original selector and navigation edge-case fixes.
- Separates package metadata, tests, compatibility notes, and roadmap from the DroidPy app.
- No claim of complete upstream API or standards parity.


## 0.2.3+android — non-strict extraction correctness

- Fixes `strict=False` so unsupported selectors produce empty field values instead of being raised later during extraction.
- Keeps supported fields available when another field uses an unsupported selector.
- Adds regression coverage for non-strict field modes, HTML comments, void elements, and entity decoding.


## 0.2.4+android — browser navigation and encoding corrections

- Match upstream Frostwork's URL/TLD defaults for valid UTF-8 network documents; local or URL-less documents use UTF-8.
- Preserve upstream Frostwork's shortest-delay meta-refresh behavior, with later declarations winning ties.
- Respect the first base element with an href attribute, including an empty href.
- Ignore script/template content and apply the scripting flag to noscript content, including base URL discovery.
- Add regression tests for navigation ordering, ignored elements, refresh reloads, and encoding fallback.

- Add CI integration coverage against the actual w3lib 2.6.0 package and a local-only dependency alias for DroidPy.

- Correct the private alias wheel builder to use an isolated build project, avoiding the public project's distribution metadata.

- Add pure-Python charset-normalizer fallback for common legacy encodings and expand WHATWG aliases for CP932, CP949, GB18030, ISO-2022-JP, and related codecs.
- Expose upstream-compatible encoding decision source labels for URL defaults and autodetection.

- Add html5lib + cssselect2 + elementpath pure-Python selector backend; expose positional extract/extract_grouped, Page many/one groups, and schema checks.
- Expand Page/Item cardinality, grouping, and JSON APIs while preserving explicit strict selector handling.

## 0.3.0+android — pure-Python selector API expansion

- Add an html5lib HTML5 tree builder, cssselect2 CSS matching, and elementpath XPath evaluation.
- Align top-level `extract()` with Frostwork's positional result-column API and add `extract_grouped()`.
- Expand `Page` with nested `many()` / `one()` groups, schema checks, response extraction, and navigation extraction.
- Align `Item` cardinality behavior, including `get()`, `get_all()`, `value()`, `empty_fields()`, and JSON output.
- Keep the Android dependency stack pure Python and preserve the local-only w3lib dependency alias.

- Add item validation reports, required-field/count checks, nested group validation, and transform error context.
- Make CI cancel superseded same-branch runs and build distributable wheel/sdist artifacts only after the full test matrix passes.

## 0.3.1+android — optional lxml backend and crawler-stack verification

- Add optional `parser="lxml"` mode for Termux installations with the prebuilt lxml package.
- Keep the default browser parser pure Python and dependency-free from lxml.
- Verify real Scrapy 2.20.0 / Parsel / w3lib 2.6.0 integration and the optional lxml backend in CI.

- Integrate the 0.3.1+android source, encoding module, selector engine, and pip-visible local distribution metadata into DroidPy 2.0's runtime seed. A cross-repository CI job confirms w3lib 2.6.0 resolves the local alias and does not download the upstream Rust package.

- Extend crawler-stack CI smoke coverage to requests, httpx, and BeautifulSoup alongside Parsel and Scrapy.

- Add a broad Linux smoke suite for the common crawler/web catalog: aiohttp, cloudscraper, fake-useragent, feedparser, Jinja2, Bottle, websockets, Starlette, PyJWT, Brotli, grpcio, curl-cffi, Selectolax/Lexbor, and Trafilatura.
- Gate package artifact creation on the extended crawler smoke suite and the exact DroidPy asset-seed resolver test.
