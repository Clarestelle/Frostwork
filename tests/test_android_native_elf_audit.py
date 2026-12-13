import struct

import pytest

from tools.android_build.audit_native_elf import (
    ElfAuditError, audit_native_elf, resolve_dynamic_symbols,
)


def _elf(*, flags=5, alignment=16384, section_count=1):
    data = bytearray(184)
    data[:4] = b"\x7fELF"
    data[4:7] = bytes((2, 1, 1))
    struct.pack_into("<HHIQQQIHHHHHH", data, 16,
                     3, 183, 1, 0, 64, 120, 0, 64, 56, 1, 64, section_count, 0)
    struct.pack_into("<IIQQQQQQ", data, 64, 1, flags, 0, 0, 0, len(data), len(data), alignment)
    return bytes(data)


def _fixtures(*, dynamic_extra=""):
    dynamic = """ 0x000000000000000e (SONAME) Library soname: [frostwork_native_probe.cpython-314-aarch64-linux-android.so]
 0x0000000000000001 (NEEDED) Shared library: [libpython3.14.so]
 0x0000000000000001 (NEEDED) Shared library: [libc.so]
""" + dynamic_extra
    symbols = """Symbol table '.dynsym' contains 6 entries:
   Num:    Value          Size Type    Bind   Vis      Ndx Name
     0: 0000000000000000     0 NOTYPE  LOCAL  DEFAULT  UND
     1: 0000000000000000     0 FUNC    GLOBAL DEFAULT  UND PyModule_Create2
     2: 0000000000000000     0 FUNC    GLOBAL DEFAULT  UND Py_BuildValue
     3: 0000000000000000     0 FUNC    GLOBAL DEFAULT  UND Py_GetVersion
     4: 0000000000000000     0 FUNC    GLOBAL DEFAULT  UND __cxa_atexit@LIBC (2)
     5: 0000000000000000     0 FUNC    GLOBAL DEFAULT  UND __cxa_finalize@LIBC (2)
"""
    dependencies = {
        "libpython3.14.so": """ 1: 0000000000001000 20 FUNC GLOBAL DEFAULT 12 PyModule_Create2
 2: 0000000000001010 20 FUNC GLOBAL DEFAULT 12 Py_BuildValue
 3: 0000000000001020 20 FUNC GLOBAL DEFAULT 12 Py_GetVersion
""",
        "libc.so": """ 1: 0000000000001000 20 FUNC GLOBAL DEFAULT 12 __cxa_atexit@@LIBC
 2: 0000000000001010 20 FUNC GLOBAL DEFAULT 12 __cxa_finalize@@LIBC
""",
    }
    return dynamic, symbols, dependencies


def _audit(dynamic_extra="", *, elf_data=None, dependencies=None):
    dynamic, symbols, default_dependencies = _fixtures(dynamic_extra=dynamic_extra)
    return audit_native_elf(
        elf_data=elf_data if elf_data is not None else _elf(),
        dynamic=dynamic, dynamic_symbols=symbols,
        filename="frostwork_native_probe.cpython-314-aarch64-linux-android.so",
        expected_libpython="libpython3.14.so", declared_android_api=29,
        dependency_symbol_tables=dependencies if dependencies is not None else default_dependencies,
    )


def test_audits_android_arm64_elf_and_resolves_dependency_symbols():
    result = _audit()
    assert result["status"] == "passed"
    assert result["machine"] == "AArch64"
    assert result["needed"] == ["libpython3.14.so", "libc.so"]
    assert result["minimum_load_alignment"] == 16384
    assert result["undefined_dynamic_symbol_count"] == 5
    assert result["symbol_resolution"]["resolved"] is True
    assert result["symbol_resolution"]["dependency_libraries"] == ["libc.so", "libpython3.14.so"]


@pytest.mark.parametrize(
    ("dynamic_extra", "message"),
    [
        (" 0x000000000000000f (RPATH) Library rpath: [/tmp/build/lib]\n", "DT_RPATH"),
        (" 0x000000000000001d (RUNPATH) Library runpath: [/tmp/build/lib]\n", "DT_RUNPATH"),
        (" 0x0000000000000016 (TEXTREL) 0x0\n", "DT_TEXTREL"),
        (" 0x0000000000000001 (NEEDED) Shared library: [/tmp/libpython3.14.so]\n", "SONAMEs"),
    ],
)
def test_rejects_unsafe_dynamic_entries(dynamic_extra, message):
    with pytest.raises(ElfAuditError, match=message):
        _audit(dynamic_extra)


def test_allows_relocatable_origin_runpath():
    assert _audit(" 0x000000000000001d (RUNPATH) Library runpath: [$ORIGIN/lib]\n")["runpath"] == ["$ORIGIN/lib"]


def test_rejects_writable_executable_load_segment():
    with pytest.raises(ElfAuditError, match="writable and executable"):
        _audit(elf_data=_elf(flags=7))


def test_rejects_insufficient_load_alignment():
    with pytest.raises(ElfAuditError, match="alignment"):
        _audit(elf_data=_elf(alignment=4096))


def test_rejects_missing_section_headers():
    with pytest.raises(ElfAuditError, match="section headers"):
        _audit(elf_data=_elf(section_count=0))


def test_rejects_wrong_android_api_declaration():
    dynamic, symbols, dependencies = _fixtures()
    with pytest.raises(ElfAuditError, match="below Frostwork"):
        audit_native_elf(
            elf_data=_elf(), dynamic=dynamic, dynamic_symbols=symbols,
            filename="frostwork_native_probe.cpython-314-aarch64-linux-android.so",
            expected_libpython="libpython3.14.so", declared_android_api=24,
            dependency_symbol_tables=dependencies,
        )


def test_rejects_non_aarch64_elf():
    data = bytearray(_elf())
    struct.pack_into("<H", data, 18, 62)
    with pytest.raises(ElfAuditError, match="AArch64"):
        _audit(elf_data=bytes(data))


def test_rejects_unresolved_required_import():
    dynamic, symbols, dependencies = _fixtures()
    dependencies["libpython3.14.so"] = dependencies["libpython3.14.so"].replace("Py_GetVersion", "NotPy_GetVersion")
    with pytest.raises(ElfAuditError, match="Py_GetVersion"):
        audit_native_elf(
            elf_data=_elf(), dynamic=dynamic, dynamic_symbols=symbols,
            filename="frostwork_native_probe.cpython-314-aarch64-linux-android.so",
            expected_libpython="libpython3.14.so", declared_android_api=29,
            dependency_symbol_tables=dependencies,
        )


def test_resolves_versioned_import_against_matching_versioned_export():
    undefined = " 1: 0000000000000000 0 FUNC GLOBAL DEFAULT UND api_call@LIBC (2)\n"
    exports = {"libc.so": " 1: 0000000000001000 20 FUNC GLOBAL DEFAULT 12 api_call@@LIBC\n"}
    assert resolve_dynamic_symbols(undefined, exports)["resolved"] is True


def test_rejects_wrong_symbol_version():
    undefined = " 1: 0000000000000000 0 FUNC GLOBAL DEFAULT UND api_call@LIBC (2)\n"
    exports = {"libc.so": " 1: 0000000000001000 20 FUNC GLOBAL DEFAULT 12 api_call@@LIBM\n"}
    with pytest.raises(ElfAuditError, match="api_call@LIBC"):
        resolve_dynamic_symbols(undefined, exports)
