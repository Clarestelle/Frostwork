# Android package scope

Frostwork is the HTML navigation, character-encoding, and extraction compatibility provider. It is not a general replacement for Python's package manager or native ABI. The goal of 80% common-package compatibility belongs to the DroidPy runtime and must be measured against a declared package list on Android ARM64.

## Frostwork's current dependency stack

| Component | Role | Android baseline |
|---|---|---|
| `html5lib` | HTML5 tree construction | Pure Python |
| `cssselect2` | CSS selector parsing and matching | Pure Python |
| `elementpath` | XPath evaluation | Pure Python |
| `charset-normalizer` | Legacy encoding detection fallback | Pure Python |
| `w3lib 2.6.0` | Real consumer integration target | CI-tested on CPython 3.11–3.14 using the local-only `frostwork` distribution alias |

These dependencies do not require Rust, Cargo, Maturin, lxml, C extensions, or Android-specific compiled wheels.

## Adjacent crawler packages

| Package | Status | Remaining work |
|---|---|---|
| `w3lib 2.6.0` | CI-tested with both the local wheel alias and the exact DroidPy asset seed; pip resolver does not fetch upstream Rust Frostwork | Expand encoding and URL helper coverage beyond the current public call paths |
| `Parsel` | CI integration tested through Scrapy 2.20.0 on Linux | Android use depends on Termux's native `python-lxml` package; full on-device validation remains pending |
| `requests` | Linux CI smoke-tested | Pure-Python HTTP session/cookie API; Android ARM64 validation pending |
| `aiohttp` | Linux CI smoke-tested | Async client and cookie jar; Android ARM64 validation pending |
| `cloudscraper` | Linux CI smoke-tested | Requests-compatible session wrapper; Android ARM64 validation pending |
| `fake-useragent` | Linux CI smoke-tested | Bundled local user-agent data path; Android ARM64 validation pending |
| `feedparser` | Linux CI smoke-tested | RSS/Atom parsing; Android ARM64 validation pending |
| `curl-cffi 0.17.1` | Android ARM64 CI-validated on CPython 3.14.11 and 3.15.3 | Pinned upstream `android_24_arm64_v8a` wheels; install/import, libcurl load, certifi CA path, and local HTTP request passed in the managed API 29 testbed; physical-device validation pending |
| `selectolax` | Linux CI smoke-tested using Lexbor backend | Native parser; Android requires a compatible Termux package, not a source build |
| `trafilatura` | Linux CI smoke-tested | Article extraction path; Android ARM64 validation pending |
| `jinja2`, `bottle`, `websockets`, `starlette`, `pyjwt` | Linux CI smoke-tested | Common templating, web, websocket, and token APIs; Android ARM64 validation pending |
| `grpcio` | Linux CI smoke-tested | Import/runtime surface; Android requires Termux ARM64 native package |
| `brotli` | Linux CI smoke-tested | Compression round-trip; Android uses Termux prebuilt package |
| `httpx` | Linux CI smoke-tested | Pure-Python sync client/cookie API; Android ARM64 validation pending |
| `Scrapy` | CI smoke test passed with Scrapy 2.20.0, Parsel, w3lib 2.6.0, and lxml | Android use still depends on Termux native packages for lxml, Twisted, cryptography, and other platform-sensitive components |
| `BeautifulSoup4` | Linux CI smoke-tested with `html.parser` | Independent pure-Python path; Android ARM64 install still needs device validation |
| `selectolax` | Not in the pure-Python baseline | Rust-backed parser; use html5lib/cssselect2/elementpath alternatives |

A green Frostwork test suite does not imply that all of these packages work. Linux CI covers w3lib 2.6.0, Scrapy 2.20.0 / Parsel / lxml, requests, httpx, BeautifulSoup, aiohttp, cloudscraper, fake-useragent, feedparser, Selectolax/Lexbor, Trafilatura, Jinja2, Bottle, websockets, Starlette, PyJWT, grpcio, and Brotli smoke paths. Separately, curl-cffi 0.17.1 has passed the managed official-CPython Android ARM64 testbed for CPython 3.14 and 3.15; this is emulator/translation testing, not a physical ARM64 device result. Other Android ARM64 packages still require their own device-level validation.

## Future official CPython Android runtime

The long-term DroidPy baseline is the official CPython Android embeddable distribution for `aarch64-linux-android`, initially Python 3.14.x. This is a separate ABI from Termux Python even though both target ARM64 Android.

- Android CPython is embedded through `libpython3.x.so` and JNI; do not assume a standalone `python` executable or Termux-style prefix semantics.
- Build native wheels for the official runtime's actual pip compatibility tag, `android_24_arm64_v8a`. The app itself retains its API 29 minimum; API 24 wheels are valid on those API 29+ devices. Do not emit API 29 wheel tags when the interpreter advertises API 24, because pip may reject them.
- Native extensions must match the exact CPython version/SOABI, link against the corresponding `libpython`, and depend only on Android/Bionic-compatible system libraries.
- Do not install Termux-native `.so` files into the official runtime unless ABI inspection and actual import/API tests prove compatibility.
- Keep the current Termux package mapping as a legacy lane during migration; it must not be used as proof that a wheel supports official CPython Android.
- Use the official CPython Android testbed and emulator for integration tests. An x86_64 emulator result is not an ARM64 physical-device result.

Frostwork's pure-Python navigation/encoding/extraction package remains usable across both lanes. Its future native wheel backend must build against the official CPython Android ABI and emit an explicit compatibility manifest. DroidPy continues to own package installation, dependency resolution, marketplace UI, and storage lifecycle.

See [Official CPython Android backend](ANDROID_CPYTHON_BACKEND.md) for the build contract.

## DroidPy's 80% compatibility measurement

The 80% target must use a fixed, versioned list of commonly requested packages. Count a package as compatible only when it installs from the configured Termux/PyPI sources, imports successfully, and passes its core smoke tests on the supported Android/Python matrix. A package that installs but cannot import or execute its main API does not count.

Frostwork contributes the web-scraping and HTML extraction layer. DroidPy's runtime package manager remains responsible for Termux native packages, prebuilt ARM64 wheels, ABI/Python-version matching, and pure-Python alternatives for packages that otherwise require unsupported native builds.

## Install order for w3lib 2.6.0

Inside DroidPy's isolated environment, install the main `droidpy-frostwork-compat` wheel first (it installs the pure-Python dependencies), then install the local-only `frostwork` alias wheel with `--no-deps`, then install `w3lib==2.6.0` with `--no-deps`, and run `pip check`. This prevents pip from replacing the local alias with the upstream Rust/PyO3 distribution. Keep the three packages pinned together.

## Optional lxml backend

The default Frostwork browser parser stays pure Python. When using Termux's prebuilt lxml package, install `python-lxml` from the Termux repository and `cssselect` from PyPI, then create `Page(parser="lxml")`. Do not ask pip to compile lxml from source on Android. The CI integration job exercises this optional backend with the Linux lxml wheel; Android ARM64 package availability remains a separate verification step.


## Official upstream Android wheels

MarkupSafe 3.0.4 publishes CPython 3.14 and 3.15 Android ARM64 wheels on PyPI using the `android_24_arm64_v8a` tag. Frostwork's Android test workflow pins each official file URL and SHA-256, installs the wheel with pip into the matching official CPython Android testbed, and exercises the compiled `markupsafe._speedups` extension. The wheel's API 24 minimum matches the interpreter's supported wheel tag; its platform tag is retained rather than rewritten. This path validates using an upstream Android wheel directly and does not count as a Frostwork source-built wheel.


## curl-cffi 0.17.1 upstream Android wheels

The managed Android ARM64 CI testbed has validated the official PyPI `curl_cffi==0.17.1` wheels for CPython 3.14.11 and 3.15.3. The pinned wheel tags are `cp314-cp314-android_24_arm64_v8a` and `cp315-cp315-android_24_arm64_v8a`; both retain their API 24 tags and are accepted by the API 29+ testbed without retagging. The workflow verifies the upstream wheel SHA-256, installs `curl_cffi`, `cffi`, and `certifi` from the local wheelhouse, imports the package, loads the bundled libcurl-impersonate runtime, checks `certifi.where()`, and completes a loopback HTTP request. The resulting index and manifests retain the upstream origin and exact wheel hashes.

This is Tier B evidence for the exact versions and managed testbed matrix above. It does not certify arbitrary curl-cffi versions, all libcurl options, external-network behavior, or a physical ARM64 handset. DroidPy's package-manager lifecycle and physical-device testing remain separate gates.
