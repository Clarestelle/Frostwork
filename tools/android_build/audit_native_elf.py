"""Static ELF policy checks and dependency-symbol resolution for Android ARM64 extensions."""
from __future__ import annotations

import re
import struct


class ElfAuditError(ValueError):
    """Raised when a native library violates Frostwork's Android ELF policy."""


def _elf_layout(data: bytes, minimum_load_alignment: int) -> dict[str, object]:
    if len(data) < 64 or data[:4] != b"\x7fELF":
        raise ElfAuditError("native extension is not a valid ELF file")
    if data[4] != 2:
        raise ElfAuditError("native extension must be ELF64")
    if data[5] != 1:
        raise ElfAuditError("native extension must be little-endian")
    if data[6] != 1:
        raise ElfAuditError("unsupported ELF identification version")
    e_type, e_machine = struct.unpack_from("<HH", data, 16)
    if e_type != 3:
        raise ElfAuditError("native extension must be an ELF shared object (ET_DYN)")
    if e_machine != 183:
        raise ElfAuditError("native extension is not ELF AArch64")
    e_ehsize = struct.unpack_from("<H", data, 52)[0]
    e_phentsize, e_phnum = struct.unpack_from("<HH", data, 54)
    e_shentsize, e_shnum = struct.unpack_from("<HH", data, 58)
    e_phoff = struct.unpack_from("<Q", data, 32)[0]
    e_shoff = struct.unpack_from("<Q", data, 40)[0]
    if e_ehsize != 64:
        raise ElfAuditError("invalid ELF64 header size")
    if e_shnum <= 0 or e_shoff <= 0 or e_shentsize != 64:
        raise ElfAuditError("Android native libraries must retain ELF section headers")
    if e_shoff + e_shentsize * e_shnum > len(data):
        raise ElfAuditError("ELF section header table exceeds file bounds")
    if e_phnum <= 0 or e_phoff <= 0 or e_phentsize != 56:
        raise ElfAuditError("ELF program header table is missing or malformed")
    if e_phoff + e_phentsize * e_phnum > len(data):
        raise ElfAuditError("ELF program header table exceeds file bounds")
    load_segments: list[dict[str, int]] = []
    for index in range(e_phnum):
        fields = struct.unpack_from("<IIQQQQQQ", data, e_phoff + index * e_phentsize)
        p_type, p_flags, p_offset, _, _, p_filesz, p_memsz, p_align = fields
        if p_type != 1:
            continue
        if p_filesz > p_memsz or p_offset + p_filesz > len(data):
            raise ElfAuditError("PT_LOAD segment exceeds file bounds")
        if p_flags & 0x2 and p_flags & 0x1:
            raise ElfAuditError("writable and executable PT_LOAD segments are forbidden")
        if p_align < minimum_load_alignment:
            raise ElfAuditError(f"PT_LOAD alignment must be at least {minimum_load_alignment} bytes")
        load_segments.append({"flags": p_flags, "alignment": p_align})
    if not load_segments:
        raise ElfAuditError("ELF file has no PT_LOAD segments")
    return {
        "load_segments": load_segments,
        "minimum_load_alignment": min(item["alignment"] for item in load_segments),
        "writable_executable_segments": 0,
    }


def _dynamic_values(output: str, tag: str) -> list[str]:
    pattern = re.compile(
        rf"\({re.escape(tag)}\).*?(?:Shared library|Library soname|Library rpath|Library runpath): \[([^\]]*)\]"
    )
    return pattern.findall(output)


def _symbol_records(output: str) -> tuple[set[str], set[str], set[str]]:
    """Return required undefined, weak undefined, and externally visible definitions."""
    required: set[str] = set()
    weak: set[str] = set()
    exports: set[str] = set()
    row = re.compile(r"^\s*\d+:\s+\S+\s+\S+\s+\S+\s+(\S+)\s+(\S+)\s+(\S+)\s+(.+?)\s*$")
    for line in output.splitlines():
        match = row.match(line)
        if not match:
            continue
        binding, visibility, section, raw_name = match.groups()
        name = re.sub(r"\s+\(\d+\)$", "", raw_name).strip()
        if not name or name == "0":
            continue
        if section == "UND":
            (weak if binding == "WEAK" else required).add(name)
        elif binding in {"GLOBAL", "WEAK", "GNU_UNIQUE"} and visibility in {"DEFAULT", "PROTECTED"}:
            exports.add(name)
    return required, weak, exports


def _symbol_key(name: str) -> tuple[str, str | None]:
    if "@@" in name:
        base, version = name.split("@@", 1)
        return base, version
    if "@" in name:
        base, version = name.split("@", 1)
        return base, version
    return name, None


def resolve_dynamic_symbols(
    dynamic_symbols: str,
    dependency_symbol_tables: dict[str, str],
) -> dict[str, object]:
    """Resolve imports against exports in the DT_NEEDED dependency closure.

    Symbol versions printed by llvm-readelf are compared when the import carries
    a version. Unversioned imports may bind to any visible version of that name.
    """
    required, weak, _ = _symbol_records(dynamic_symbols)
    exported: dict[str, set[str | None]] = {}
    dependency_names: list[str] = []
    for soname, table in sorted(dependency_symbol_tables.items()):
        dependency_names.append(soname)
        _, _, definitions = _symbol_records(table)
        for definition in definitions:
            base, version = _symbol_key(definition)
            exported.setdefault(base, set()).add(version)

    unresolved: list[str] = []
    for symbol in sorted(required):
        base, version = _symbol_key(symbol)
        versions = exported.get(base, set())
        if not versions or (version is not None and version not in versions):
            unresolved.append(symbol)
    unresolved_weak: list[str] = []
    for symbol in sorted(weak):
        base, version = _symbol_key(symbol)
        versions = exported.get(base, set())
        if not versions or (version is not None and version not in versions):
            unresolved_weak.append(symbol)
    if unresolved:
        raise ElfAuditError(
            "unresolved required dynamic symbols: " + ", ".join(unresolved)
        )
    return {
        "resolved": True,
        "dependency_libraries": dependency_names,
        "required_symbol_count": len(required),
        "resolved_required_symbol_count": len(required),
        "unresolved_weak_symbols": unresolved_weak,
    }


def audit_native_elf(*, elf_data: bytes, dynamic: str, dynamic_symbols: str,
                     filename: str, expected_libpython: str,
                     declared_android_api: int,
                     dependency_symbol_tables: dict[str, str],
                     minimum_load_alignment: int = 16384) -> dict[str, object]:
    layout = _elf_layout(elf_data, minimum_load_alignment)
    if declared_android_api < 29:
        raise ElfAuditError("declared Android API is below Frostwork's API 29 baseline")
    sonames = _dynamic_values(dynamic, "SONAME")
    if sonames != [filename]:
        raise ElfAuditError(f"ELF SONAME must exactly match its filename: {filename}")
    needed = _dynamic_values(dynamic, "NEEDED")
    if expected_libpython not in needed:
        raise ElfAuditError(f"DT_NEEDED must include {expected_libpython}")
    if any("/" in name or "\\" in name or re.match(r"^[A-Za-z]:", name) for name in needed):
        raise ElfAuditError("DT_NEEDED entries must be library SONAMEs, not build-host paths")
    if re.search(r"\(TEXTREL\)", dynamic):
        raise ElfAuditError("DT_TEXTREL is forbidden for Android native extensions")
    if _dynamic_values(dynamic, "RPATH"):
        raise ElfAuditError("DT_RPATH is forbidden; use a relocatable DT_RUNPATH only when required")
    runpaths = _dynamic_values(dynamic, "RUNPATH")
    for runpath in runpaths:
        for entry in runpath.split(":"):
            if entry and not (entry == "$ORIGIN" or entry.startswith("$ORIGIN/")):
                raise ElfAuditError(f"DT_RUNPATH must be relocatable via $ORIGIN: {entry}")
    if not dynamic_symbols.strip():
        raise ElfAuditError("dynamic symbol table inspection returned no output")
    required, weak, _ = _symbol_records(dynamic_symbols)
    resolution = resolve_dynamic_symbols(dynamic_symbols, dependency_symbol_tables)
    return {
        "status": "passed",
        "elf_class": "ELF64",
        "endianness": "little",
        "machine": "AArch64",
        "type": "ET_DYN",
        "soname": sonames[0],
        "needed": needed,
        "rpath": [],
        "runpath": runpaths,
        "text_relocations": False,
        "load_segments": len(layout["load_segments"]),
        "minimum_load_alignment": layout["minimum_load_alignment"],
        "writable_executable_segments": layout["writable_executable_segments"],
        "undefined_dynamic_symbols": sorted(required | weak),
        "undefined_dynamic_symbol_count": len(required | weak),
        "symbol_resolution": resolution,
        "declared_android_api": declared_android_api,
        "android_api_validation": "compiler-target-declaration; not inferred from ELF",
        "section_headers_present": True,
    }
