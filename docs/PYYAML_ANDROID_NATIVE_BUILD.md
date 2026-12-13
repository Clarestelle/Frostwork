# PyYAML Android ARM64 source-build recipe

PyYAML 6.0.4 is the first real upstream PyPI native source package in Frostwork's builder track. Its selected source distribution has no Android ARM64 CPython 3.14/3.15 wheel, so this recipe exercises the source-build fallback rather than relabeling Linux or Termux wheels.

| Input | Version | SHA-256 |
|---|---|---|
| PyYAML PyPI sdist | 6.0.4 | e24bf71af8a432d7808fabff134d38dfe16d3cbb41f2873bb4b1e42422de0a1a |
| yaml/libyaml source archive | 0.2.6 | d872e14e3439245919bc0ec2793182e89b4dc6dcc156ef7db47fe3510dee8bc7 |

PyPI reports no provenance metadata for the PyYAML sdist. Frostwork pins the exact bytes and records this limitation; a checksum is not proof of publisher identity.

The build safely extracts both archives, cross-compiles LibYAML's eight C translation units into static libyaml.a with NDK Clang, and invokes PyYAML's own _pyyaml_pep517 backend through isolated pip wheel. PEP 517 config settings inject Android include/library directories and PYYAML_FORCE_LIBYAML=1 prevents silent fallback to pure Python. The recipe applies a narrow, fail-closed patch to PyYAML's custom build_ext class to force NDK Clang and LLD rather than the host interpreter's sysconfig compiler. The wheel's internal extension filename and wheel tags are rewritten only after cross-compilation; RECORD is recalculated with its self-entry left unhashed. The resulting ELF must pass the same architecture, SONAME, API declaration, 16 KiB alignment, dependency-closure and symbol audit as Frostwork's probe.

This CI recipe targets CPython 3.14/3.15, Android API 29, ARM64, and NDK r30.

**Verified:** [run 48744923838](https://github.com/sumengjin/Frostwork/actions/runs/48744923838) passed all 19 workflow jobs. The PyYAML Android wheels for CPython 3.14.11 and 3.15.3 passed the ELF audit, installed through pip in their matching Android testbeds, and passed the runtime checks including `yaml.__with_libyaml__`, `CLoader`, `CDumper`, and safe-loader behavior. Both Android backend test suites reported 75 passed. The testbed executes the ARM64-targeted Android app through x86_64 emulator translation; CI success is not physical ARM64 device certification. Physical Android validation remains outstanding.
