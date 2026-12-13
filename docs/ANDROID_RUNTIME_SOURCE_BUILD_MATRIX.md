# Android ARM64 CPython source-build matrix

This is the source-build plan for extending Frostwork's Android runtime coverage below Python 3.14. It is deliberately separate from the verified python.org Android embeddable runtime locks.

## Pinned CPython source releases

| Runtime | Source archive | Build route | Lifecycle |
|---|---|---|---|
| 3.10.22 | Python-3.10.22.tgz | Frostwork legacy NDK cross-build driver (not implemented yet) | End of life |
| 3.11.18 | Python-3.11.18.tgz | Frostwork legacy NDK cross-build driver (not implemented yet) | Security fixes only |
| 3.12.16 | Python-3.12.16.tgz | Frostwork legacy NDK cross-build driver (not implemented yet) | Security fixes only |
| 3.13.18 | Python-3.13.18.tgz | CPython official Android/android.py build entrypoint | Security fixes only |

Every source archive URL and SHA-256 is recorded in toolchains/android-arm64-cpython-source-matrix.json. These are source inputs, not evidence that the Android runtime has already been built or tested. Python 3.10 is retained only because the compatibility matrix explicitly requires it; it is end-of-life and must not be presented as receiving security updates.

## Native build dependencies

The AArch64 runtime dependency set is bzip2 1.0.8, libffi 3.4.4, OpenSSL 3.5.9, SQLite 3.50.4, and XZ 5.2.5. Their source archives and SHA-256 digests are pinned in the matrix, using CPython 3.13.18's authoritative Misc/externals.spdx.json manifest as the provenance reference. Frostwork will build these sources itself with the pinned NDK; it will not consume the precompiled Chaquopy dependency archives as runtime inputs.

The upstream Chaquopy build scripts are a technical reference for the legacy CPython branches only. Frostwork will own its build driver, environment validation, toolchain selection, dependency graph, artifact layout, ABI probing, and test gates. No Chaquopy runtime binary or wheel is silently substituted for a Frostwork-built runtime.

## Build and verification gates

1. Verify every CPython source archive SHA-256 before extraction.
2. Verify every native dependency source SHA-256 before extraction.
3. Build the ARM64 dependencies with the NDK and pinned Android API target.
4. Build the CPython runtime for aarch64-linux-android.
5. Probe sys.platform, machine/target ABI, SOABI, EXT_SUFFIX, MULTIARCH, sysconfig paths, compiler, and linker.
6. Produce the runtime package and run the Android testbed.
7. Build a CPython-version-matched native probe wheel.
8. Install it using pip inside that Android runtime, import the extension, and compare its compiled ABI with the runtime.
9. Repeat on a physical ARM64 device before marking device compatibility.

All CPython and native dependency source hashes are now pinned. The matrix is source-pinned but not build-ready: Frostwork's dependency and CPython build drivers still need to be implemented and tested. The verified 3.14/3.15 wheel pipeline remains the active baseline.
