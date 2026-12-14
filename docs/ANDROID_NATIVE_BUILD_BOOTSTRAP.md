# Android native build backend — bootstrap

This repository's Phase 5 is a native extension build backend for Python packages, not a C++/Rust IDE and not a native rewrite of Frostwork's HTML engine.

## Pinned runtime targets

| Field | CPython 3.14 baseline | CPython 3.15 baseline |
|---|---|---|
| Runtime | Official python.org Android embeddable CPython 3.14.11 | Official python.org Android embeddable CPython 3.15.3 |
| Architecture | aarch64-linux-android / arm64-v8a | aarch64-linux-android / arm64-v8a |
| Android minimum API | 29 | 29 |
| Wheel platform tag | android_29_arm64_v8a | android_29_arm64_v8a |
| C library | Bionic | Bionic |
| Android NDK | r30 LTS, revision 30.0.16248370 | r30 LTS, revision 30.0.16248370 |
| C/C++ compiler | NDK LLVM clang / clang++ | NDK LLVM clang / clang++ |
| Linker | LLD | LLD |
| Rust target | aarch64-linux-android | aarch64-linux-android |

Each runtime URL, archive name, SHA-256, and libpython name is pinned in its versioned lock under `toolchains/`. CI downloads both official archives, checks their digest, verifies the matching libpython is ELF64 AArch64, then extracts each release package and runs the ABI probe through CPython's embedded Android testbed app on a managed emulator.

## ABI rules

- SOABI must be queried from the exact official Android CPython runtime/testbed. It is intentionally not guessed from the archive filename.
- Android wheels must use the Android platform tag and exact CPython ABI.
- Every extension module must explicitly link against the matching version's libpython shared library and use Bionic-compatible dependencies.
- A Linux manylinux wheel or a Termux wheel must never be renamed and treated as an official CPython Android wheel.
- Rust build scripts must use the NDK clang driver for aarch64-linux-android rather than a host linker.

## C++17 extension proof

The same Android ARM64 build and ELF dependency-closure pipeline now supports C++17 sources. The driver selects the NDK `clang++` frontend for `.cc`, `.cpp`, and `.cxx` inputs, uses the pinned libc++ headers with the NDK static C++ runtime (`-static-libstdc++`) so the extension does not acquire an unbundled `libc++_shared.so` dependency, and retains the same Android API 29 target, exact CPython ABI, 16 KiB load-segment alignment, `--no-undefined` link policy, and recursive dependency-symbol audit. The C++ probe exercises standard-library containers, strings, and algorithms before exposing its result through the CPython C API. CI installs the resulting Android wheel through pip and imports it in both CPython 3.14 and 3.15 testbeds. The first C++ CI attempts did **not** establish a linker-namespace failure: the jobs stopped because the probe source file was missing from the branch. After restoring that source as a separate commit, the static C++ runtime configuration compiled, passed ELF auditing, and loaded successfully in both Android testbeds. The audited `DT_NEEDED` entries contain no `libc++_shared.so`; all 61 required dynamic symbols resolved, while `memfd_create` was reported separately as an unresolved weak symbol. Static C++ runtimes can duplicate runtime state across independently built extensions, so a production package manager will need an explicit shared-runtime policy and conflict handling rather than applying this choice blindly to every package. This validates the C++ compiler path and this probe's runtime dependencies; it is not yet a general PEP 517 build backend or certification of third-party C++ packages.

## Verified first C-extension proof

CI run [48675581815](https://github.com/sumengjin/Frostwork/actions/runs/48675581815) completed successfully with all 20 jobs passing. For CPython 3.14.11 and 3.15.3 it compiled the probe with NDK r30, audited the ELF, packaged a PEP 427 Android wheel, installed it through pip in the official Android testbed, and imported the extension. The managed testbed uses x86_64 with ARM64 translation; this is not physical-device certification.

## ELF dependency-symbol audit

The ELF gate now inspects the extension's undefined dynamic imports and resolves required symbols against the exports of the complete `DT_NEEDED` dependency closure. The builder discovers each direct and transitive dependency from the CPython prefix and the NDK's Android API-specific ARM64 sysroot, reads its dynamic symbol table, and fails closed if a required library or symbol is missing. Versioned imports are checked against the provider's symbol version. Weak undefined imports are reported separately because ELF permits them to remain unresolved.

This is a static dependency-closure check, not a replacement for Android's runtime linker. It does not prove every relocation, namespace policy, symbol interposition behavior, or API-level availability on a physical device. Those remain separate device/runtime gates.

## Remaining verification boundary

1. Repeat the install/import/API test on a physical ARM64 device.
2. Verify installation, upgrade, and uninstall through DroidPy's real pip/package-manager flow.
3. Extend the builder from the minimal probe to representative third-party C/C++ packages, then Rust/PyO3 packages, with reproducible dependency recipes.
4. Add full runtime-linker validation and API-level symbol availability checks before claiming broad package compatibility.

The checked-in baselines remain marked not device verified until the physical-device gates pass.


## Verified C++17 wheel proof

CI run [48706660440](https://github.com/sumengjin/Frostwork/actions/runs/48706660440) completed successfully with all 20 jobs passing. CPython 3.14.11 and 3.15.3 each compiled the C++17 probe with NDK r30 for Android API 29, passed the ELF64/AArch64/16 KiB alignment and dependency-symbol checks, produced the matching `cp314`/`cp315` Android wheel, installed it through pip inside the managed Android testbed, and imported the extension. The import marker confirmed the compile-time Python version, runtime version, and C++ standard-library checksum. The testbed is translated/emulated x86_64, not a physical ARM64 device. The wheel is manually assembled as a PEP 427 wheel; a general PEP 517 third-party package build pipeline remains a separate milestone.


## PEP 517 third-party source-build prototype

The next CI gate now uses a minimal third-party-style setuptools project under `tests/fixtures/pep517_cpp_probe`. Its `pyproject.toml` pins the isolated build requirements (`setuptools==80.9.0`, `wheel==0.45.1`) and selects `setuptools.build_meta`. Frostwork invokes it through `pip wheel` with PEP 517 build isolation enabled, injects the target CPython headers/libpython and NDK compiler/linker environment, overrides the extension suffix and Android wheel tags from the probed target ABI, then validates the produced wheel and audits its ELF dependency closure. The resulting wheel is passed to the existing Android testbed pip-install/import path.

CI run [48711683529](https://github.com/sumengjin/Frostwork/actions/runs/48711683529) completed all 20 jobs successfully. Both CPython 3.14.11 and 3.15.3 built the isolated setuptools PEP 517 C++17 wheel, passed ELF dependency/symbol auditing, installed it through pip inside the Android testbed, and imported it. The runner now captures subprocess output and fails closed unless it sees the runtime-probe, pip-install, and native-extension import markers. This closes the controlled-fixture milestone; it does not certify arbitrary third-party projects or physical ARM64 devices.

This remains an initial controlled proof, not yet a general cross-compilation adapter for arbitrary upstream build backends. The fixture uses a small setuptools extension with a Frostwork-specific build configuration; broader backend support, declarative configuration, dependency recipe management, and physical-device validation remain open.


## First upstream PyPI native package: PyYAML

Frostwork now has a source-build recipe for PyYAML 6.0.4 and LibYAML 0.2.6. It compiles LibYAML into a static Android ARM64 archive, then invokes the upstream custom PEP 517 backend in an isolated environment. The resulting wheel is retagged only after cross-compilation, its RECORD is regenerated, and its extension must pass the ELF dependency/symbol audit. The PyYAML source sdist has no PyPI provenance metadata; the recipe pins its exact SHA-256 and documents that limitation. The build remains unverified until CI and Android testbed installation succeed.

## CI wheelhouse artifacts

The Android native matrix now preserves the runtime-ready package wheels after the managed Android testbed has installed and exercised them. Each CPython job uploads a separate `Frostwork-Android-Wheels-cp3.14-api29-arm64-v8a` or `Frostwork-Android-Wheels-cp3.15-api29-arm64-v8a` artifact containing:

- PyYAML 6.0.4, built from its pinned upstream source and LibYAML dependency.
- bcrypt 5.1.0, built from its pinned upstream source through setuptools-rust.
- MarkupSafe 3.0.4, downloaded as an official PyPI Android ARM64 wheel and hash-verified.

The controlled C++17 and PyO3 probe wheels remain test-only and are deliberately excluded from the distributable wheelhouse. Each wheelhouse includes `wheelhouse-manifest.json`, recording the wheel filenames, package metadata, Android/CPython tags, native extension paths, SHA-256 digests, official CPython runtime archive digest, NDK revision, target API, and source commit.

The aggregate `Frostwork-Android-0.3.1+android` workflow artifact includes both per-version wheelhouses under `android-native/`, alongside the pure-Python package wheels and local-only dependency alias. These CI artifacts are validated build outputs, not physical ARM64 device certification or an automatic package-index publication.


## Aggregated Android wheel index

The package job validates both downloaded wheelhouse manifests and their wheel files, then writes `dist/android-native/index.json` before uploading the aggregate artifact. The index is deterministic and records each CPython target, runtime archive digest, Android ABI/API, NDK provenance, wheel path, package/version, compatibility tags, native extension paths, size, and SHA-256. A mismatched source commit, missing wheel, unsupported platform/ABI tag, or changed wheel digest fails the package job. This index is a machine-readable contract inside the CI artifact; it is not yet a public package feed or a DroidPy runtime download endpoint.
