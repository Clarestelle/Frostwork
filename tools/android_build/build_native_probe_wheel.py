"""Package and validate the native probe as a PEP 427 Android wheel."""
from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import io
import re
import zipfile
from pathlib import Path, PurePosixPath


class WheelBuildError(ValueError):
    """Raised when the native probe cannot be packaged as a valid wheel."""


def _record_hash(data: bytes) -> str:
    digest = hashlib.sha256(data).digest()
    return "sha256=" + base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def _wheel_files(extension: Path, python_minor: str, platform_tag: str,
                 version: str) -> tuple[str, dict[str, bytes]]:
    if not re.fullmatch(r"3\.(14|15)", python_minor):
        raise WheelBuildError(f"unsupported CPython minor: {python_minor}")
    if not re.fullmatch(r"android_[0-9]+_arm64_v8a", platform_tag):
        raise WheelBuildError(f"invalid Android ARM64 platform tag: {platform_tag}")
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise WheelBuildError(f"invalid probe package version: {version}")
    cp_tag = "cp" + python_minor.replace(".", "")
    suffix = f".cpython-{python_minor.replace('.', '')}-aarch64-linux-android.so"
    if not extension.is_file() or not extension.name.endswith(suffix):
        raise WheelBuildError(f"extension filename does not match CPython {python_minor}: {extension.name}")
    dist = "frostwork_native_probe"
    dist_info = f"{dist}-{version}.dist-info"
    wheel_name = f"{dist}-{version}-{cp_tag}-{cp_tag}-{platform_tag}.whl"
    files = {
        extension.name: extension.read_bytes(),
        f"{dist_info}/METADATA": (
            "Metadata-Version: 2.1\n"
            f"Name: {dist.replace('_', '-')}\n"
            f"Version: {version}\n"
            "Summary: Frostwork Android ARM64 native extension ABI probe\n"
            "Requires-Python: >=3.14\n"
            "\n"
        ).encode("utf-8"),
        f"{dist_info}/WHEEL": (
            "Wheel-Version: 1.0\n"
            "Generator: frostwork-native-builder\n"
            "Root-Is-Purelib: false\n"
            f"Tag: {cp_tag}-{cp_tag}-{platform_tag}\n"
            "\n"
        ).encode("utf-8"),
    }
    return wheel_name, files


def _record_bytes(files: dict[str, bytes], record_path: str) -> bytes:
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    for name in sorted(files):
        data = files[name]
        writer.writerow((name, _record_hash(data), str(len(data))))
    writer.writerow((record_path, "", ""))
    return output.getvalue().encode("utf-8")


def build_native_probe_wheel(*, extension: str | Path, python_minor: str,
                             platform_tag: str, output_dir: str | Path,
                             version: str = "0.1.0") -> Path:
    extension = Path(extension)
    wheel_name, files = _wheel_files(extension, python_minor, platform_tag, version)
    dist_info = f"frostwork_native_probe-{version}.dist-info"
    record_path = f"{dist_info}/RECORD"
    files[record_path] = _record_bytes(files, record_path)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    destination = output_dir / wheel_name
    with zipfile.ZipFile(destination, "w") as archive:
        for name in sorted(files):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, files[name])
    validate_native_probe_wheel(destination, python_minor=python_minor,
                                platform_tag=platform_tag)
    return destination


def validate_native_probe_wheel(wheel: str | Path, *, python_minor: str,
                                platform_tag: str) -> None:
    wheel = Path(wheel)
    cp_tag = "cp" + python_minor.replace(".", "")
    expected_name = (
        f"frostwork_native_probe-0.1.0-{cp_tag}-{cp_tag}-{platform_tag}.whl"
    )
    if wheel.name != expected_name:
        raise WheelBuildError(f"wheel filename does not match expected tags: {wheel.name}")
    try:
        with zipfile.ZipFile(wheel) as archive:
            names = archive.namelist()
            if len(names) != len(set(names)):
                raise WheelBuildError("wheel contains duplicate paths")
            for name in names:
                path = PurePosixPath(name)
                if path.is_absolute() or ".." in path.parts or "\\" in name:
                    raise WheelBuildError(f"unsafe wheel path: {name}")
            extension_names = [n for n in names if n.startswith("frostwork_native_probe.") and n.endswith(".so")]
            if len(extension_names) != 1:
                raise WheelBuildError("wheel must contain exactly one native extension")
            suffix = f".cpython-{python_minor.replace('.', '')}-aarch64-linux-android.so"
            if not extension_names[0].endswith(suffix):
                raise WheelBuildError("wheel extension suffix does not match CPython ABI")
            dist_info = "frostwork_native_probe-0.1.0.dist-info"
            required = {extension_names[0], f"{dist_info}/METADATA",
                        f"{dist_info}/WHEEL", f"{dist_info}/RECORD"}
            optional = {f"{dist_info}/top_level.txt"}
            if set(names) not in (required, required | optional):
                raise WheelBuildError(f"unexpected wheel contents: {sorted(set(names) ^ required)}")
            if f"{dist_info}/top_level.txt" in names:
                top_level = archive.read(f"{dist_info}/top_level.txt").decode("utf-8")
                if top_level.splitlines() != ["frostwork_native_probe"]:
                    raise WheelBuildError("top_level.txt does not match the extension module")
            metadata = archive.read(f"{dist_info}/METADATA").decode("utf-8")
            wheel_metadata = archive.read(f"{dist_info}/WHEEL").decode("utf-8")
            expected_tag = f"{cp_tag}-{cp_tag}-{platform_tag}"
            if "Name: frostwork-native-probe\n" not in metadata or "Version: 0.1.0\n" not in metadata:
                raise WheelBuildError("METADATA name/version does not match wheel")
            if "Root-Is-Purelib: false\n" not in wheel_metadata or f"Tag: {expected_tag}\n" not in wheel_metadata:
                raise WheelBuildError("WHEEL metadata does not match wheel filename")
            record_path = f"{dist_info}/RECORD"
            rows = list(csv.reader(io.StringIO(archive.read(record_path).decode("utf-8"))))
            record = {row[0]: row[1:] for row in rows if len(row) == 3}
            if len(record) != len(rows) or set(record) != set(names):
                raise WheelBuildError("RECORD entries do not exactly match wheel contents")
            for name in names:
                digest, size = record[name]
                if name == record_path:
                    if digest or size:
                        raise WheelBuildError("RECORD must have empty hash and size for itself")
                    continue
                data = archive.read(name)
                if digest != _record_hash(data) or size != str(len(data)):
                    raise WheelBuildError(f"RECORD hash or size mismatch: {name}")
    except (OSError, zipfile.BadZipFile, UnicodeDecodeError, csv.Error) as exc:
        raise WheelBuildError(f"cannot validate wheel: {exc}") from exc


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extension", required=True)
    parser.add_argument("--python-minor", required=True, choices=("3.14", "3.15"))
    parser.add_argument("--platform-tag", required=True)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()
    wheel = build_native_probe_wheel(
        extension=args.extension, python_minor=args.python_minor,
        platform_tag=args.platform_tag, output_dir=args.output_dir,
    )
    print(f"FROSTWORK_ANDROID_WHEEL={wheel}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
