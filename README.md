# Frostwork

**A pure-Python HTML navigation, encoding, and extraction compatibility layer for DroidPy's Android-first Python runtime.**

Frostwork is an independently maintained Python project. It provides the HTML navigation and extraction layer used by DroidPy's crawler workflows, while also developing a separate Android ARM64 native-wheel build and compatibility backend.

The first recovered implementation came from DroidPy's pure-Python compatibility layer, originally added on 2026-11-25 and incrementally fixed through 2026-11-25. This repository preserves that implementation as the starting point; it does **not** claim full feature or performance parity with every upstream Frostwork release.

## Project identity and related projects

- **Frostwork source repository:** [sumengjin/Frostwork](https://github.com/sumengjin/Frostwork)
- **DroidPy Android application:** [sumengjin/DroidPy-2.0](https://github.com/sumengjin/DroidPy-2.0)
- **Original DroidPy repository:** [sumengjin/DroidPy](https://github.com/sumengjin/DroidPy) — historical reference; not the active native application repository.
- **Termux Android terminal and Linux environment:** [Termux app project](https://github.com/termux/termux-app)
- **Termux package recipes and package repository:** [termux/termux-packages](https://github.com/termux/termux-packages)
- **Official CPython source:** [python/cpython](https://github.com/python/cpython)
- **Official Python documentation for Android:** [Using Python on Android](https://docs.python.org/3/using/android.html)
- **Android Native Development Kit:** [Android NDK documentation](https://developer.android.com/ndk)

### How these projects fit together

| Project / component | Responsibility |
|---|---|
| **DroidPy** | Android user interface, Python runtime integration, crawler workflow, package marketplace, PyPI/Termux source selection, package installation and removal, and user-facing logs. |
| **Termux** | Android terminal environment and a source of prebuilt Android command-line and Python packages. It remains a compatibility/legacy lane during the runtime transition. |
| **Official Android CPython** | The planned embedded Python runtime for DroidPy. The official Android build has its own ABI and is not interchangeable with Termux Python. |
| **Frostwork** | HTML navigation, encoding and extraction APIs; compatibility tests; Android ARM64 wheel build experiments and compatibility metadata. |
| **PyPI** | The public Python package index used by pip for Python libraries and compatible wheels. Frostwork does not replace PyPI or pip. |

**Termux is not a mandatory dependency for Frostwork's pure-Python core.** The default parser and selector stack can run without Termux, Rust, Cargo, Maturin, or lxml. Termux becomes relevant when DroidPy uses its existing Termux Python lane or installs Android-native system packages such as `python-lxml`. The planned official CPython Android runtime is a separate integration target: a Termux-compiled native extension must not be assumed compatible with it.

## Important package-name distinction

The upstream Scrapy project already owns the PyPI distribution named `frostwork` and provides a Rust/PyO3 implementation. This repository is DroidPy's Android compatibility implementation, not a fork or release of that upstream package.

Its installable project name is `droidpy-frostwork-compat`, while its Python import namespace remains `frostwork` so DroidPy can provide the API surface consumed by `w3lib 2.6`. Do not publish this project under the `frostwork` distribution name.

The repository includes `setup_android_alias.py` to build a **local-only** `frostwork` distribution alias for DroidPy. That wheel is installed only inside DroidPy's isolated environment so pip can satisfy w3lib's declared dependency without downloading the upstream Rust package. Never upload the alias wheel to PyPI.

## Project goals

- Keep the core implementation pure Python and usable on Android ARM64 without Rust, Cargo, or Maturin.
- Provide the `navigation()` result shape and behavior needed by the w3lib 2.6 integration path.
- Provide a reusable extraction API with positional CSS/XPath columns, named Page fields, nested many/one groups, and schema checks.
- Keep unsupported selector behavior explicit instead of silently returning misleading results.
- Maintain a portable test suite that runs outside Android as well as in DroidPy's CI, including real w3lib, Scrapy/Parsel, requests, httpx, and BeautifulSoup smoke tests.
- Evolve the API and compatibility matrix independently from the DroidPy application.
- Develop a reproducible Android ARM64 native-wheel build path for third-party packages that need compiled extensions, without making Frostwork's own core depend on native compilation.

## Current status

**Current version: 0.3.1+android — early compatibility implementation.**

The CI suite tests Python 3.10–3.15 and runs integration checks against the real `w3lib 2.6.0` on supported Python versions.

Implemented today:

- `navigation()`: browser-oriented first base href and shortest-delay meta-refresh selection (later declaration wins ties).
- UTF-8 / UTF-16 BOM handling, explicit encoding, HTTP content-type charset, meta charset fallback, and browser-oriented URL/TLD-aware autodetection with a pure-Python legacy detector.
- `extract()` and `extract_grouped()` with ordered result columns.
- `Page.field()`, `Page.field_all()`, `Page.field_join()`, `Page.many()`, and `Page.one()`.
- `Page.check()` and `check()` for selector schema audits.
- `Item.get()`, `Item.value()`, `Item.get_all()`, `Item.to_dict()`, `Item.to_json()`, `Item.empty_fields()`, and `Item.validate()`.
- CSS selectors through cssselect2, including common structural pseudo-classes and attribute operators; `::text` and `::attr(name)` extensions.
- XPath expressions through elementpath's XPath 2.0 parser, with a pure-Python HTML5 tree built by html5lib.
- Explicit `UnsupportedSelector` errors for unsupported syntax.
- `strict=False` extraction that preserves supported fields and returns empty values for unsupported selectors.

Not yet implemented: full browser/upstream selector parity, upstream chardetng-equivalent encoding detection, full upstream Frostwork validation and web-poet APIs, streaming parsing, or native-parser performance. See [Compatibility](docs/COMPATIBILITY.md) and [Roadmap](docs/ROADMAP.md).

## Dependencies explained

The exact dependency declarations live in [pyproject.toml](pyproject.toml). The links below point to each dependency's upstream project so readers can inspect its source, documentation, releases, and issue tracker.

### Required runtime dependencies

These are installed automatically with the Frostwork package.

| Dependency | What it does | Why Frostwork needs it | Project |
|---|---|---|---|
| `html5lib` | Parses HTML using an HTML5-oriented tree-building algorithm. | Builds the document tree used by the default pure-Python parser. | [html5lib-python](https://github.com/html5lib/html5lib-python) |
| `cssselect2` | Parses and matches CSS selectors against an element tree. | Implements the CSS selector extraction path, including common structural selectors. | [cssselect2](https://github.com/Kozea/cssselect2) |
| `elementpath` | Evaluates XPath expressions. | Provides the XPath 2.0 evaluation path without requiring a native parser. | [elementpath](https://github.com/sissaschool/elementpath) |
| `charset-normalizer` | Detects likely text encodings. | Supplies a best-effort fallback when encoding cannot be determined from BOM, explicit settings, HTTP headers, or HTML metadata. | [charset-normalizer](https://github.com/jawah/charset_normalizer) |

All four default runtime dependencies are Python packages. The default Frostwork path does not require Rust, Cargo, Maturin, a C compiler, lxml, or a platform-specific native wheel.

### Development and test dependencies

| Dependency | When it is needed | Project |
|---|---|---|
| `setuptools>=68` | Build backend used to create the Python distribution. | [setuptools](https://github.com/pypa/setuptools) |
| `wheel` | Wheel packaging support in the build environment. | [wheel](https://github.com/pypa/wheel) |
| `pytest>=8` | Runs Frostwork's automated test suite; installed by the `[test]` extra. | [pytest](https://github.com/pytest-dev/pytest) |
| `build` | Used by CI to build wheel and source-distribution artifacts. | [PyPA build](https://github.com/pypa/build) |

The build backend requirements are declared under `[build-system]` in `pyproject.toml`. The test extra is declared under `[project.optional-dependencies]`.

### Optional lxml parser backend

| Dependency | Role | Android guidance | Project |
|---|---|---|---|
| `lxml` | Optional fast parser backend based on libxml2/libxslt. | On the Termux lane, use the prebuilt `python-lxml` package from the Termux package repository; do not ask pip to compile lxml on-device. | [lxml](https://github.com/lxml/lxml) |
| `cssselect` | Translates CSS selectors for lxml's selector integration. | Install from PyPI when using the optional lxml backend. It is not required by the default html5lib/cssselect2 backend. | [cssselect](https://github.com/scrapy/cssselect) |

The optional extra is `lxml` (installable as `droidpy-frostwork-compat[lxml]` in environments where compatible wheels are available). The default Frostwork parser remains pure Python. On Android, native lxml availability depends on the selected runtime and package source; a Termux binary is not automatically compatible with the future official CPython Android runtime.

### Related integration package

| Package | Role | Project |
|---|---|---|
| `w3lib` | A real downstream consumer whose 2.6.0 HTML navigation and encoding call paths are exercised in CI. | [w3lib](https://github.com/scrapy/w3lib) |
| `Scrapy` | A crawler framework used in extended compatibility smoke tests. | [Scrapy](https://github.com/scrapy/scrapy) |
| `Parsel` | Scrapy's selector layer; its Android use depends on a compatible lxml backend. | [Parsel](https://github.com/scrapy/parsel) |

These are integration/test targets, not additional mandatory Frostwork runtime dependencies.

## Installation

### Install the core package for development

From the repository root:

```bash
python -m pip install -e ".[test]"
python -m pytest
```

This editable installation installs the runtime dependencies and the pytest test extra.

### Install the optional lxml extra

On a platform with compatible lxml wheels:

```bash
python -m pip install -e ".[lxml]"
```

For the Termux Android environment, install its prebuilt lxml package first, then install the pure-Python CSS selector helper:

```bash
pkg update
pkg install python-lxml
python -m pip install cssselect
```

The `pkg` command is provided by [Termux](https://github.com/termux/termux-app), and its Android package recipes are maintained in [termux/termux-packages](https://github.com/termux/termux-packages). These Termux commands apply only when running inside Termux or DroidPy's Termux-based environment; they are not commands for a standard desktop Python installation.

### Run tests and build distributions

```bash
python -m pip install -e ".[test]"
python -m pytest -q
python -m pip install build
python -m build --wheel --sdist
```

## Basic usage

```python
from frostwork import Page, navigation

nav = navigation(
    b'<base href="/shop/"><meta http-equiv="refresh" content="3;url=sale">',
    "https://example.com/products",
)
print(nav.base_url)
print(nav.meta_refresh)

item = (
    Page()
    .field("title", "article h1::text")
    .field_all("images", "img::attr(src)")
    .field_join("description", "//article//p/text()", " ", syntax="xpath")
    .extract(html, url="https://example.com")
)
print(item.to_dict())
```

## Official Android CPython direction

The long-term DroidPy runtime target is the official CPython Android `aarch64-linux-android` distribution, initially pinned to a Python 3.14 maintenance release. The official Android package is an embeddable runtime loaded by the Android app through JNI; it is not a drop-in Termux `python` executable.

DroidPy will migrate in stages and keep its Termux shell/PTY separate from the Python engine during the transition.

Frostwork has two distinct responsibilities:

- Maintain this standalone pure-Python HTML navigation, encoding and extraction compatibility package.
- Develop the planned Android ARM64 wheel/shared-library build and compatibility backend for the exact official CPython Android ABI.

DroidPy alone owns the package marketplace, pip/PyPI resolver, install/update/uninstall lifecycle, runtime selection and user-facing storage controls. Frostwork supplies tested compatibility metadata and build artifacts; it does not become a second package manager.

See [Official CPython Android backend](docs/ANDROID_CPYTHON_BACKEND.md) and [Android package scope](docs/ANDROID_PACKAGE_SCOPE.md).

## Android native build dependencies and compatibility boundary

The native build backend is separate from Frostwork's pure-Python runtime dependency list. It targets official CPython Android ARM64 wheels for `arm64-v8a` / `aarch64-linux-android`, Android's Bionic C library, and a declared Android API level.

The current documented build baseline uses:

- **Official CPython Android runtime/source:** [CPython](https://github.com/python/cpython) and [Python on Android documentation](https://docs.python.org/3/using/android.html).
- **Android compiler and system headers:** [Android NDK](https://developer.android.com/ndk), including the NDK Clang toolchain and Android linker.
- **Android test environment:** [Android SDK](https://developer.android.com/studio) and Java tooling for the managed Android testbed.
- **Python packaging backend:** [setuptools](https://github.com/pypa/setuptools), [wheel](https://github.com/pypa/wheel), and [PEP 517](https://peps.python.org/pep-0517/) build isolation.
- **Optional native-language toolchains:** Rust/Cargo or other project-specific build tools only when a third-party package actually requires them. They are not requirements for Frostwork's own core.

The documented initial wheel target is Android API 29 / `arm64-v8a`, with NDK r30 LTS as the pinned build baseline. Exact versions and hashes are recorded in the toolchain manifests and CI recipes, not inferred from the Android version of a user's phone.

Important compatibility rules:

- A Linux `manylinux` wheel, generic `linux_aarch64` wheel, or Termux wheel must not be relabeled as an Android wheel.
- A Termux native `.so` must not be copied into official CPython Android's site-packages unless the ABI, linkage and runtime API have been independently verified.
- Native wheels must match the exact CPython version/SOABI, Android ABI/API target and Bionic-compatible dependency set.
- A successful CI testbed run is not the same as physical-device certification. The managed ARM64-targeted test app may run through x86_64 emulator translation; physical ARM64 validation is tracked separately.

See [Android CPython backend](docs/ANDROID_CPYTHON_BACKEND.md) for the build contract and [Android package scope](docs/ANDROID_PACKAGE_SCOPE.md) for package-by-package status.

## Android / DroidPy integration

DroidPy originally seeded this module into its embedded Termux Python user path and included distribution metadata so Python package tooling could discover it. The standalone project is now the source of truth for future Frostwork development. DroidPy 2.0 seeds the pinned 0.3.1+android source and local distribution metadata into its runtime import path.

CI verifies that pip recognizes this exact asset seed, installs w3lib 2.6.0 without pulling the upstream Rust package, and successfully exercises the w3lib HTML helpers.

The external Termux Bridge previously used the conservative `w3lib<2.6` installation route. The new CI tests real `w3lib==2.6.0` against a private local distribution alias. The build artifact contains both wheels; install them in this order inside DroidPy's isolated environment:

```bash
python -m pip install droidpy_frostwork_compat-0.3.1+android-py3-none-any.whl
python -m pip install --no-deps frostwork-0.3.1+android-py3-none-any.whl
python -m pip install --no-deps w3lib==2.6.0
python -m pip check
```

The alias must be installed before w3lib so pip does not fetch the upstream Rust distribution. Keep this package and w3lib pinned together; do not publish the alias to PyPI.

## Development principles

1. Keep runtime dependencies pure Python or demonstrably Android-compatible.
2. Do not add Rust/native build requirements to the Android baseline.
3. Add tests before expanding selector or navigation behavior.
4. Document unsupported behavior and compatibility boundaries.
5. Preserve the original recovered implementation and test history when making major rewrites.
6. Keep Termux and official CPython Android compatibility claims separate; verify each runtime lane independently.

## License

Apache-2.0. See [LICENSE](LICENSE).
