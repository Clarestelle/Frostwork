# Roadmap

## Phase 0 — Recover and isolate

- [x] Recover the pure-Python implementation from DroidPy.
- [x] Recover the existing navigation and extraction tests.
- [x] Establish an independent package layout and CI test entry point.
- [x] Create the dedicated GitHub repository and move this standalone tree into it.
- [x] Add a reproducible wheel/sdist build workflow and upload build artifacts.
- [ ] Publish a GitHub release with the verified artifacts.

## Phase 1 — API contract and correctness

- [x] Compare the exact w3lib 2.6 navigation and encoding call contract against its supported Frostwork surface.
- [x] Add signature and return-shape tests for navigation edge cases.
- [x] Add baseline regression cases for comments, void elements, and entity decoding.
- [ ] Expand malformed HTML, nested elements, and script/style regression coverage.
- [x] Establish cssselect2-backed CSS parsing and baseline tests for structural pseudo-classes, attributes, and invalid syntax.
- [ ] Expand CSS escape and comma-group terminal coverage.
- [x] Establish elementpath-backed XPath 2 parsing and baseline tests for functions, predicates, descendant axes, and empty results.
- [ ] Audit XPath result ordering and the upstream Frostwork compatibility corpus.
- [x] Define stable public exceptions and versioning rules.
- [x] Add basic item validation, transform error reporting, and required/count checks.

## Phase 2 — Selector coverage

- [ ] Expand CSS support incrementally against upstream Frostwork's compatibility corpus.
- [ ] Expand XPath support only where it can be tested reliably without native dependencies.
- [ ] Add parser behavior tests for common crawler pages and malformed HTML fixtures.
- [ ] Keep unsupported syntax explicit.

## Phase 3 — Android integration

- [x] Build versioned pure-Python wheels / source distributions, including the private Android dependency alias (never publish that alias to PyPI).
- [ ] Validate installation on DroidPy Android 11 and Android 13 devices.
- [x] Replace the duplicated APK-seeded Frostwork source with the pinned 0.3.1+android provider and pip-visible local metadata.
- [ ] Verify the seeded provider on physical Android 11 and Android 13 devices.
- [ ] Preserve a fallback path for offline installation.
- [x] Verify the w3lib 2.6.0 encoding and navigation integration against the real package in CI.
- [ ] Verify Parsel integration end-to-end, including its lxml dependency and selector backend.

## Non-goals for the Android baseline

- Requiring Rust, Cargo, Maturin, or a native compiler for Frostwork's own pure-Python core.
- Claiming full parity before the relevant tests exist.
- Breaking DroidPy's known-good `w3lib<2.6` fallback before the new integration is verified.

## Phase 4 — DroidPy package marketplace and storage lifecycle

These are runtime/package-manager responsibilities implemented in DroidPy and integrated with Frostwork; Frostwork must expose the compatibility/build metadata needed by the manager.

- [ ] Add an in-app package marketplace connected to the official PyPI package index and PyPI JSON API.
- [ ] Provide package search, project details, release/version selection, Python/Android compatibility indicators, dependency previews, and project links.
- [ ] Support install, upgrade, downgrade, uninstall, and install logs through the same resolver used by pip; do not create a separate incompatible package database.
- [ ] Track installed files, direct dependencies, reverse dependencies, native shared libraries, and ownership so uninstall never removes files still required by another package.
- [ ] Add safe temporary-build cleanup, failed-build cleanup, orphaned-artifact inspection, and separately controlled wheel-cache cleanup.
- [ ] Show storage usage by installed packages, build tools, native libraries, wheel cache, and temporary files; require confirmation before deleting reusable caches or build toolchains.
- [ ] Preserve offline reinstall where cached wheels and dependencies are available.

## Phase 5 — Android native wheel and shared-library build system

**Primary target: official CPython Android `aarch64-linux-android`, not the Termux Python ABI.** Keep Frostwork's own HTML extraction core pure Python. Native compilation is a separate backend capability for third-party packages that need it.

### Phase 5.1 — Reproducible runtime and ABI baseline

- [x] Pin official python.org CPython 3.14.11 and 3.15.3 Android ARM64 archives and SHA-256 digests.
- [x] Pin the initial Android API 29 / `arm64-v8a` wheel target and NDK r30 LTS baseline.
- [x] Verify each archive digest, safe archive paths, and version-matched libpython ELF64 AArch64 identity in CI.
- [x] Define official-PyPI-first compatibility tiers and prohibit relabeling Linux or Termux wheels.
- [x] Run the exact-runtime probe inside both official Android CPython versions and record SOABI, extension suffix, sysconfig platform, Android API, and compiler/linker configuration in the managed Android testbed.
- [ ] Confirm both official runtimes on a native ARM64 physical Android device.

**Probe boundary:** the successful managed-testbed runs execute the ARM64-targeted Android test app through x86_64 emulator translation. The interpreter reports ARM64 SOABI/MULTIARCH/extension suffix, while `platform.machine()` and the sysconfig platform string reflect the translated x86_64 execution environment. The probe identifies the target architecture separately and passes its Android-runtime checks. The observed runtime build configuration exposes Android API 24 and NDK r27.3.13750724; these are facts about the tested CPython runtime, not a replacement for the separately pinned API 29 / NDK r30 wheel-build target. Physical ARM64 confirmation remains outstanding.

### Phase 5.2 — First native extension proof

- [x] Build a minimal C extension against each probed CPython ABI and link it to the matching libpython.
- [x] Parse ELF64 headers/program headers directly and audit AArch64/ET_DYN identity, SONAME, matching libpython DT_NEEDED, dependency path hygiene, RPATH/RUNPATH policy, DT_TEXTREL, W^X segments, retained section headers, and 16 KiB PT_LOAD alignment.
- [x] Resolve all required undefined dynamic imports against the exports in the recursively discovered `DT_NEEDED` dependency closure; report unresolved weak imports separately.
- [x] Import the extension and exercise its version-reporting API in each official Android testbed.
- [x] Build and audit a standards-compliant PEP 427 Android wheel with the exact CPython ABI and Android platform tag.
- [x] Install the wheel through pip in the official Android testbed.
- [x] Extend the native probe path to C++17 and statically link the NDK C++ runtime for this proof; verify the wheel installs and imports on both runtimes.
- [ ] Repeat the install/import/API test on a physical ARM64 device.
- [ ] Verify installation and uninstall through DroidPy's real pip/package-manager flow.

**Verified CI:** [run 48669809127](https://github.com/sumengjin/Frostwork/actions/runs/48669809127) passed all 20 jobs for the first C extension and pip-installed wheel. The later C++17 extension and wheel proof is [run 48706660440](https://github.com/sumengjin/Frostwork/actions/runs/48706660440), also 20/20 successful. Both CPython 3.14.11 and 3.15.3 Android jobs compiled the C++17 extension, audited the ELF dependency closure (61 required symbols resolved), installed the ABI-tagged Android wheel through pip, and imported it with matching compile-time/runtime Python versions. The testbed uses x86_64 emulator translation for the ARM64-targeted Android test app; physical ARM64 device validation is not implied.

### Phase 5.3 — Source-built CPython runtime expansion

- [x] Pin official CPython source archives for 3.10.22, 3.11.18, 3.12.16, and 3.13.18 with SHA-256 digests.
- [x] Pin source archives and SHA-256 digests for bzip2, libffi, OpenSSL, SQLite, and XZ using CPython's SPDX manifest.
- [ ] Implement Frostwork-owned NDK dependency builder and legacy CPython cross-build driver for 3.10–3.12.
- [ ] Integrate CPython's official Android build entrypoint for 3.13.
- [ ] Build all four runtimes, probe their ABIs, and repeat the Android pip/wheel/import proof.
- [ ] Add physical ARM64 device validation for each supported runtime.

### Phase 5.4 — Self-owned ARM64 native builder

**Verified controlled PEP 517 milestone:** [run 48711683529](https://github.com/sumengjin/Frostwork/actions/runs/48711683529) passed all 20 jobs. The isolated setuptools fixture built a C++17 Android wheel for both CPython 3.14.11 and 3.15.3; both wheels passed ELF dependency/symbol auditing, installed through pip inside their Android testbeds, and imported with matching compile-time/runtime ABI markers. The runner now fails closed if the runtime, pip-install, or native-import proof markers are missing. This remains a controlled fixture proof, not yet a general adapter for arbitrary upstream projects or physical-device certification.

- [x] Establish and verify the first C and C++17 NDK build drivers, ELF dependency audit, and ABI-tagged Android wheel proof for CPython 3.14/3.15.
- [ ] Generalize the probe-specific driver into Frostwork-owned build orchestration with isolated build environments, dependency graphs, reproducible recipes, and provenance.
- [x] Validate the initial isolated setuptools PEP 517 C++17 Android wheel proof in CI for CPython 3.14/3.15, including build requirements, backend invocation, wheel tagging, ELF audit, pip install, and import/API tests.
- [x] Build the first real upstream PyPI native source package (PyYAML 6.0.4) for CPython 3.14/3.15: verify pinned PyYAML/LibYAML inputs, cross-compile LibYAML, invoke PyYAML's PEP 517 backend with Android-only include/library paths, audit and tag the Android wheels, then pip-install and exercise the LibYAML-backed loader/dumper in the Android testbeds.
- [x] Build the first real upstream Rust/PyO3 source package (bcrypt 5.1.0) as a CPython stable-ABI Android ARM64 wheel: verify the pinned source archive, build through isolated setuptools-rust PEP 517, audit ELF dependencies/symbols, then pip-install and exercise password hashing plus correct/incorrect password verification on CPython 3.14/3.15.
- [ ] Generalize the PEP 517 integration beyond this PyYAML recipe to representative upstream third-party projects and backend-specific cross-compilation adapters.
- [ ] Integrate LLVM/Clang/LLD and the Android NDK as replaceable compiler/linker backends rather than hard-coding one toolchain forever.
- [ ] Add Rust/Cargo/PyO3 and custom shared-library build paths when real package demand requires them.
- [ ] Build, audit, cache, and publish Android wheels with complete ABI/toolchain provenance.
- [ ] Keep Termux as an explicit final fallback lane, never as an implicit source of official Android wheels.


**First real upstream PyPI package proof:** [run 48744923838](https://github.com/sumengjin/Frostwork/actions/runs/48744923838) passed all 19 jobs. PyYAML 6.0.4 and LibYAML 0.2.6 source archives were hash-verified; LibYAML was cross-compiled for Android ARM64; PyYAML's PEP 517 backend produced ABI-tagged wheels for CPython 3.14.11 and 3.15.3; both wheels passed ELF auditing, installed through pip, and passed the LibYAML-backed runtime checks. Each Android testbed job also completed its 75-test backend suite. The managed testbed uses x86_64 emulator translation for the ARM64-targeted Android test app, so this is not physical ARM64 device certification.
