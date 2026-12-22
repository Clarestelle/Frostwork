# Official CPython Android backend

## Purpose

Frostwork is an independent project with a pure-Python HTML compatibility library and a planned Android ARM64 wheel/shared-library build backend. The backend exists to supply tested Android-compatible artifacts to DroidPy's runtime and package manager. It does not replace pip or the DroidPy package marketplace.

## Target ABI

Initial target:
- CPython: official python.org Android embeddable release, pinned to a Python 3.14 maintenance version.
- Architecture: `aarch64-linux-android` / Android `arm64-v8a`.
- Android C library: Bionic.
- Wheel platform tag: `android_<minimum-api>_arm64_v8a`.
- CPython ABI: exact version and SOABI of the official runtime.
- Native linkage: extension modules explicitly linked to the matching `libpython3.x.so`.

The current DroidPy app declares Android API 29 as its minimum, while the exact official CPython runtime reports Android API 24 as its wheel compatibility platform. Build native wheels against API 24 and emit `android_24_arm64_v8a`, so pip accepts them; these wheels remain usable on the app's API 29+ devices. The API 24 claim must be backed by actual NDK API 24 compilation and runtime tests. Never infer the API level from the phone's marketing Android version.

The official CPython Android package is an embeddable runtime. DroidPy must load it through JNI; Frostwork must not assume a Termux-style `python` executable, `$PREFIX`, dpkg database, or Termux Python ABI.

## Frostwork responsibilities

1. Keep the core `frostwork` import API pure Python and portable. Its distribution name remains `droidpy-frostwork-compat`.
2. Maintain the local-only `frostwork` distribution alias needed by `w3lib 2.6.0`. Never publish that alias to PyPI; the upstream Scrapy project owns the public `frostwork` distribution name.
3. Build Android-tagged wheels and shared libraries for packages that require native code when upstream sources and build systems permit it.
4. Maintain a reproducible build and compatibility manifest for every artifact.
5. Run package API smoke tests against the exact official CPython Android runtime and target API.

DroidPy owns:
- Runtime selection and lifecycle.
- pip/PyPI resolution and the package marketplace UI.
- Install, upgrade, downgrade, uninstall and dependency tracking.
- User package backups, cache/storage cleanup and offline reinstall.
- User-facing compatibility indicators and package operation logs.

Frostwork returns build artifacts and machine-readable compatibility metadata to DroidPy; it does not maintain a second package database or package UI.

## Build inputs and artifact identity

Every native build must record:
- Source distribution URL, version and SHA-256.
- Build recipe revision and patch hashes.
- CPython version, implementation and SOABI.
- Android API level and ABI.
- NDK version, clang/clang++ and linker versions.
- Rust/Cargo/Maturin versions when the upstream project requires Rust.
- Dependency graph, feature flags, environment and build arguments.
- Wheel filename, wheel SHA-256, shared-library SONAMEs and ELF dependencies.
- Test results, test device/emulator ABI and Android API level.

The cache key must include all ABI-relevant fields above. A Python patch-version, SOABI, API, NDK or dependency change must not silently reuse an incompatible wheel.

## Build rules

- Prefer an upstream Android wheel when its tag and metadata match the target runtime exactly.
- Otherwise build from source in a reproducible Android cross-compilation environment.
- Use the Android NDK and Bionic-compatible libraries. Do not assume glibc/Linux binaries can load on Android.
- Do not rename a `manylinux_aarch64`, generic `linux_aarch64`, or Termux wheel to an Android tag.
- Do not copy Termux native `.so` files into the official CPython site-packages without ABI and runtime verification.
- Link extension modules against the exact official `libpython3.x.so` required by the CPython Android model.
- Keep Frostwork's own extraction engine pure Python; native dependencies belong to optional package backends, not the Frostwork core.
- If an upstream native build cannot be made reproducible or its system API assumptions cannot be satisfied, report the package unsupported and offer a tested pure-Python alternative where practical.

## Test levels

A package is not Android-compatible merely because it built on Linux or installed successfully.

1. **Metadata/static validation:** correct wheel tags, SOABI, ELF architecture, SONAMEs and dynamic dependencies.
2. **Android emulator:** install/import and exercise core APIs using the official CPython Android testbed. Run on the emulator ABI actually under test.
3. **ARM64 device:** validate the produced `aarch64` artifact on an ARM64 Android runtime before marking it device-verified.
4. **DroidPy integration:** install through DroidPy's actual pip/package flow, verify dependency resolution and uninstall safety, then run crawler and user-script regression suites.

Record emulator and physical-device evidence separately. An x86_64 emulator pass does not establish ARM64 device compatibility.

## First package cohorts

Prioritize the packages that unlock the crawler stack and common scripts:
- Pure Python: Frostwork, w3lib, requests, httpx, BeautifulSoup, cssselect2, html5lib, elementpath, aiohttp and Scrapy's pure-Python portions.
- Native/ABI-sensitive: lxml, Twisted dependencies, cryptography, brotli, grpcio, numpy, pandas, scipy, Pillow and selectolax.

Do not claim the whole Scrapy stack is supported until its Twisted reactor, TLS/cryptography, lxml/Parsel and subprocess assumptions are individually tested on the official Android runtime.

## Migration gates

- Keep the existing Termux compatibility lane while DroidPy introduces the official CPython provider.
- Frostwork's official-ABI wheel lane must be independently reproducible before DroidPy switches its default runtime.
- The package compatibility target belongs to DroidPy and must be measured against a fixed, versioned package list on the official runtime.
- Termux Python may be demoted only after script execution, crawler handoff, package operations, backup/restore and stop/input behavior pass the parity suite.
