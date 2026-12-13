# Python package compatibility policy

## Product goal
Frostwork's package-build backend exists to make ordinary Python packages usable in DroidPy with the least special handling possible. The primary compatibility target is the official Python Package Index (PyPI) package ecosystem running on the official CPython Android runtime.

C, C++, Rust, custom shared libraries, and Termux build tools are implementation options. None of them is a user-facing requirement when an already-compatible package can be installed.

## Standards and platform boundaries

Wheel compatibility follows the packaging standards rather than filename guesses:

- **PEP 425 / platform compatibility tags:** a wheel is identified by its Python, ABI, and platform tag triple. The installer must compare the wheel's complete tag set with tags supported by the exact target interpreter.
- **PEP 427:** wheel archive metadata, including the filename, `WHEEL` metadata and `RECORD`, must remain internally consistent.
- **PEP 738:** Android wheels use `android_<api-level>_<abi>` platform tags. A runtime at API level N may accept wheels built for API N or lower, but not a wheel requiring a higher API level. The ABI must match the runtime (for example, `arm64_v8a` or `x86_64`).
- **PEP 600:** `manylinux` describes compatibility for Linux systems using glibc. It is not an Android compatibility tag: Android uses Bionic, so a manylinux wheel must never be relabeled or accepted as an Android wheel.
- **PEP 656:** `musllinux` describes musl-based Linux systems. It is likewise not an Android wheel policy.

Frostwork's Android tooling uses the public tag-generation and wheel-filename parsing APIs from `packaging` (25.0 or newer), rather than maintaining a second implementation of PEP tag rules. On the actual DroidPy runtime, pip remains the installation resolver and its supported-tag list is authoritative.

## Installation and build preference order

The resolver and package workflow should follow this order:

1. **Install an existing compatible wheel from the package's normal index.** Prefer pure-Python wheels and wheels whose tags are actually supported by the running interpreter. Preserve normal dependency resolution and package metadata.
2. **Use an upstream Android wheel when available.** Accept it only when its Android API, architecture, Python ABI/SOABI, and native dependencies are compatible with the DroidPy runtime.
3. **Build an Android wheel from the upstream source distribution.** Prefer the package's declared build backend and standard PEP 517 build interface. Use cibuildwheel where its Android workflow fits; use a controlled NDK-based backend for cases it does not cover.
4. **Build or supply missing native dependencies.** Compile C or C++ with the Android NDK; compile Rust extensions with the Android target and NDK linker; build prerequisite shared libraries as needed. Produce correctly tagged wheels and keep their native dependencies packaged and auditable.
5. **Use a Frostwork-maintained compatibility recipe.** A recipe may patch build configuration or provide a reproducible Android build, but it must record the upstream version, source hash, patch set, toolchain, and test results.
6. **Offer Termux packages/toolchains as an explicit fallback.** They must be identified as Termux-environment packages, not silently renamed or presented as official CPython Android wheels. Use them only when the Android-native route is unavailable or unsuitable.

Never relabel a Linux manylinux wheel or a Termux wheel as an Android wheel. Never silently substitute a fork or a different package version to make installation appear successful.

## Native extension requirements

- Probe the Python version, SOABI, sysconfig values, include paths, linker flags, and supported wheel tags from the exact CPython runtime used by DroidPy. Do not infer ABI values from filenames.
- Match the Android ABI, minimum API level, CPython ABI, and Bionic environment.
- Link and package against the correct Android runtime libraries. Do not assume glibc or Linux desktop libraries exist on Android.
- Audit every ELF object for architecture, minimum API compatibility, DT_NEEDED, RPATH/RUNPATH, and unresolved symbols.
- Keep package-private native dependencies in a controlled location and ensure Android's dynamic loader can resolve them without polluting unrelated packages.
- C, C++, and Rust are all valid implementation languages. Use the least complex language and toolchain that safely satisfies the upstream package's build requirements.
- Prefer upstream source and reproducible build recipes over handwritten replacement implementations. A custom .so is appropriate when it is the smallest maintainable way to supply a missing native component.

## Compatibility is proven in stages

A successful compiler exit or the presence of a .so is not package compatibility. Every supported build must pass, as applicable:

1. Resolve the package and dependencies through the intended package index.
2. Build a wheel with correct metadata and platform/ABI tags.
3. Inspect all bundled ELF files and their native dependencies.
4. Install the wheel using the same pip/runtime combination shipped in DroidPy.
5. Import the extension in the official Android CPython testbed.
6. Run upstream smoke tests and focused functional tests on Android.
7. Run the same install/import/test path on an ARM64 physical device.
8. Verify the DroidPy package-manager flow, upgrades, uninstall behavior, and dependency cleanup.

Report results by package and tested runtime/API/device. Do not label an untested package as compatible.

## CI interpreter coverage

The portable compatibility suite tracks supported Python branches, including Python 3.15.
The CI matrix exercises the core suite on Python 3.10–3.15, the `w3lib` integration on
Python 3.11–3.15, and the crawler plus DroidPy-seed integration paths on Python 3.14
and 3.15. This host-side coverage does not by itself certify an Android runtime or
native extension wheel; those require the Android-specific stages listed above.

## Compatibility tiers

- **Tier A — Pure Python:** installs from the normal index and passes tests without native compilation.
- **Tier B — Existing Android wheel:** installs an upstream Android wheel and passes Android tests.
- **Tier C — Frostwork-built Android wheel:** built reproducibly from upstream source or a documented recipe, then passes Android tests.
- **Tier D — Termux fallback:** usable only through the explicitly identified Termux compatibility path; not counted as an Android-wheel success.

The package manager should expose the tier and any limitations when that information is available. The long-term goal is to grow Tier A/B coverage and make Tier C routine, while reducing reliance on Tier D.

## First implementation milestones

1. Probe the exact official CPython Android runtime and record its SOABI and sysconfig output.
2. Build and test a minimal C extension wheel using the Android target.
3. Repeat with a C++ extension.
4. Repeat with a Rust/PyO3 extension.
5. Integrate the build/test path with a small set of representative upstream packages, including packages with nontrivial native dependencies.
6. Add package-level compatibility results to CI before expanding the recipe catalog.
