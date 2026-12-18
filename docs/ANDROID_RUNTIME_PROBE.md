# Exact Android CPython runtime probe

The archive verifier proves only that a pinned download is intact and contains an ELF64 AArch64 libpython matching its lock. It cannot reveal the SOABI, extension suffix, sysconfig platform, compiler flags, or Android API configuration actually exposed by the interpreter.

`tools.android_build.probe_runtime` must therefore be run **inside the exact official Android CPython runtime**. In DroidPy, invoke it through the JNI-hosted interpreter; do not assume that the embeddable runtime provides a Termux-style executable or shell prefix.

Example invocation from the target interpreter:

```sh
python -m tools.android_build.probe_runtime --strict
```

The probe automatically checks the runtime's own CPython major/minor version unless `--expected-python` is supplied. The JSON report records the interpreter version, cache tag, SOABI, extension suffix, sysconfig platform, architecture, libpython name, build flags, and Android API value when the runtime exposes one. The API value is reported only from explicit sysconfig variables; it is never inferred from the device's marketing Android version.

A strict pass requires CPython, an Android sysconfig platform, an ARM64 target ABI, a non-empty SOABI, a shared-object extension suffix, and a shared libpython matching the running CPython minor version. The probe does not rely solely on `platform.machine()`, because Android's x86_64 emulator can execute the ARM64 test APK through native-code translation. A host Linux run remains diagnostic only and must fail the Android checks.

## Verified managed-testbed results

Both pinned official runtimes completed the exact-runtime probe in the managed Android testbed. The initial runtime-only CI run is [48658679695](https://github.com/sumengjin/Frostwork/actions/runs/48658679695). The subsequent native-extension build/import verification is [48662666480, attempt 2](https://github.com/sumengjin/Frostwork/actions/runs/48662666480).

| Runtime fact | CPython 3.14 | CPython 3.15 |
|---|---|---|
| Version | 3.14.11 | 3.15.3 |
| `sys.platform` | `android` | `android` |
| `platform.machine()` | `x86_64` | `x86_64` |
| Sysconfig platform | `android-24-x86_64` | `android-24-x86_64` |
| Detected target architecture | `aarch64` | `aarch64` |
| Execution mode | translated/emulated | translated/emulated |
| SOABI | `cpython-314-aarch64-linux-android` | `cpython-315-aarch64-linux-android` |
| Extension suffix | `.cpython-314-aarch64-linux-android.so` | `.cpython-315-aarch64-linux-android.so` |
| MULTIARCH | `aarch64-linux-android` | `aarch64-linux-android` |
| libpython | `libpython3.14.so` | `libpython3.15.so` |
| Exposed Android API | 24 | 24 |
| NDK compiler | r27.3.13750724 Clang | r27.3.13750724 Clang |
| Strict probe | passed | passed |

The emulator executes an ARM64-targeted Android test APK through x86_64 native-code translation. Consequently, `platform.machine()` and the sysconfig platform string describe the translated execution environment, while SOABI, MULTIARCH, extension suffix, and the runner's explicit target-ABI detection identify the ARM64 target. This is why the probe reports execution mode and target architecture separately.

The runtime exposes API 24 and compiler drivers targeting `aarch64-linux-android24`. These are observed properties of the tested official CPython runtime build. They do **not** change the independently pinned initial Frostwork wheel target of Android API 29 / `arm64-v8a` with NDK r30 LTS. The first C extension was compiled against the pinned API 29 target and imported successfully in both managed Android testbeds.

## First native C-extension proof

The native-extension job built the following modules with NDK r30 Clang:

- `frostwork_native_probe.cpython-314-aarch64-linux-android.so`
- `frostwork_native_probe.cpython-315-aarch64-linux-android.so`

For both outputs, CI checked ELF AArch64 identity, the ABI-specific SONAME, and a DT_NEEDED entry for the matching `libpythonX.Y.so`. Inside each official Android testbed, the module imported successfully; its compile-time CPython major/minor, `Py_GetVersion()`, and `sysconfig.EXT_SUFFIX` matched the running interpreter.

This is a first C-extension build/import proof, not an installable wheel certification. The testbed's Gradle wrapper may emit a non-fatal `error: closed` diagnostic while the runner continues and reports the runtime and extension markers; use the completed CI job and explicit markers as evidence, not that diagnostic by itself.

## What this proves — and what it does not

- Proven: both official CPython versions start inside the managed Android testbed, expose the expected ARM64 CPython ABI metadata, and load a matching NDK-built C extension linked to the matching libpython.
- Not proven: execution on a native ARM64 physical device, standards-compliant wheel metadata/tag acceptance, comprehensive RPATH/RUNPATH and dynamic-symbol auditing, or DroidPy package-manager lifecycle.
- The testbed is using x86_64 emulator translation for the ARM64-targeted app. It is not a physical ARM64 device test.

The next gate is a standards-compliant Android wheel: package the extension with the correct CPython ABI and Android platform tags, audit its metadata and ELF dependencies, then install it through pip in the Android testbed. Physical ARM64 device verification and DroidPy's real package-manager install/uninstall flow remain separate required gates.


## C++17 and pip-installed Android wheel follow-up

The first C extension proof above is historical. The subsequent C++17 wheel proof completed in [CI run 48706660440](https://github.com/sumengjin/Frostwork/actions/runs/48706660440): both CPython 3.14.11 and 3.15.3 built the C++17 module with NDK r30, passed the static ELF dependency-symbol audit, installed the `android_29_arm64_v8a` wheel through pip inside the Android testbed, and imported the extension successfully. The testbed import marker confirmed the compile-time and runtime CPython versions. This still uses the managed x86_64 emulator with ARM64 translation and does not certify a physical ARM64 device or arbitrary third-party PEP 517 packages.


## PEP 517 build prototype

The C++17 native probe is now also used as the source for a small setuptools PEP 517 fixture. The fixture pins isolated build requirements and invokes the actual `setuptools.build_meta` backend through `pip wheel`; Frostwork supplies the target Android CPython headers and libpython, NDK compiler/linker commands, probed extension suffix, and Android wheel tag. The produced wheel is validated and ELF-audited before it is sent through the existing Android testbed pip-install/import check. This prototype is awaiting CI validation and does not yet establish support for arbitrary upstream projects or build backends.


## curl-cffi 0.17.1 upstream Android wheel runtime proof

CI run [50303948556](https://github.com/sumengjin/Frostwork/actions/runs/50303948556) completed all 20 jobs successfully. In both official Android CPython testbeds (3.14.11 and 3.15.3), the workflow installed the pinned upstream `curl_cffi==0.17.1` Android ARM64 wheel together with `cffi==2.1.1` and `certifi==2026.10.19`. The package imported, libcurl-impersonate reported `libcurl/8.23.0-IMPERSONATE`, `certifi.where()` resolved to an installed CA bundle, and a loopback HTTP request passed (`FROSTWORK_ANDROID_CURL_CFFI_HTTP=success`).

The wheel tags are `cp314-cp314-android_24_arm64_v8a` and `cp315-cp315-android_24_arm64_v8a`. Frostwork's API 29 ARM64 wheelhouse preserves these upstream tags and records the pinned SHA-256 values in both per-runtime manifests and the integrated index. The final `Frostwork-Android-0.3.1+android` artifact contains both wheelhouses and the combined 12-wheel index.

This is a managed x86_64 Android emulator running the ARM64-targeted Android testbed through native-code translation. It proves the tested installation/import/libcurl/loopback path for these exact versions, not physical ARM64 device execution, broad curl-cffi API coverage, external-network reliability, or the DroidPy app's package-manager lifecycle. Those remain separate verification gates.
