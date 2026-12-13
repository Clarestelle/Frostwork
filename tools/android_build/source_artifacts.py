"""Download and safely unpack SHA-256-pinned Android build source archives."""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import tarfile
from pathlib import Path, PurePosixPath
from typing import Callable
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


class SourceArtifactError(ValueError):
    """Raised when a source archive fails provenance or extraction checks."""


ALLOWED_SOURCE_HOSTS = {"www.python.org", "github.com", "codeload.github.com", "pypi.org", "files.pythonhosted.org"}


def verify_sha256(path: str | Path, expected_sha256: str) -> str:
    path = Path(path)
    if not re.fullmatch(r"[0-9a-f]{64}", expected_sha256 or ""):
        raise SourceArtifactError("expected SHA-256 must be 64 lowercase hexadecimal characters")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    actual = digest.hexdigest()
    if actual != expected_sha256:
        raise SourceArtifactError(
            f"SHA-256 mismatch for {path.name}: expected {expected_sha256}, got {actual}"
        )
    return actual


def download_verified_source(
    url: str,
    expected_sha256: str,
    destination: str | Path,
    *,
    opener: Callable = urlopen,
) -> Path:
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED_SOURCE_HOSTS:
        raise SourceArtifactError("source URL must use HTTPS from an approved source host")
    if not re.fullmatch(r"[0-9a-f]{64}", expected_sha256 or ""):
        raise SourceArtifactError("expected SHA-256 must be 64 lowercase hexadecimal characters")

    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + ".download")
    digest = hashlib.sha256()
    try:
        request = Request(url, headers={"User-Agent": "Frostwork-Android-Build/1"})
        with opener(request, timeout=60) as response:
            final_url = urlsplit(response.geturl() if hasattr(response, "geturl") else url)
            if final_url.scheme != "https" or final_url.hostname not in ALLOWED_SOURCE_HOSTS:
                raise SourceArtifactError("source download redirected to an unapproved host")
            with temporary.open("wb") as output:
                while chunk := response.read(1024 * 1024):
                    digest.update(chunk)
                    output.write(chunk)
        actual = digest.hexdigest()
        if actual != expected_sha256:
            raise SourceArtifactError(
                f"SHA-256 mismatch for {destination.name}: expected {expected_sha256}, got {actual}"
            )
        os.replace(temporary, destination)
        return destination
    except Exception:
        temporary.unlink(missing_ok=True)
        raise


def safe_extract_source_tarball(
    archive_path: str | Path,
    destination: str | Path,
) -> Path:
    destination = Path(destination)
    if destination.exists() and (destination.is_symlink() or not destination.is_dir()):
        raise SourceArtifactError("extraction destination must be a real directory")
    destination.mkdir(parents=True, exist_ok=True)
    root = destination.resolve()
    seen: set[str] = set()

    with tarfile.open(archive_path, mode="r:*") as archive:
        members = archive.getmembers()
        for member in members:
            name = member.name
            path = PurePosixPath(name)
            if (
                not name
                or "\\" in name
                or path.is_absolute()
                or ".." in path.parts
                or (len(path.parts) > 0 and re.match(r"^[A-Za-z]:", path.parts[0]))
                or (not path.parts and not member.isdir())
            ):
                raise SourceArtifactError(f"unsafe path in source archive: {name}")
            if name in seen:
                raise SourceArtifactError(f"duplicate path in source archive: {name}")
            seen.add(name)
            if member.issym() or member.islnk() or not (member.isdir() or member.isfile()):
                raise SourceArtifactError(f"unsupported special file in source archive: {name}")

        for member in members:
            parts = PurePosixPath(member.name).parts
            if not parts:
                continue
            target = destination.joinpath(*parts)
            parent = target.parent.resolve()
            if parent != root and root not in parent.parents:
                raise SourceArtifactError(f"source archive path escapes destination: {member.name}")
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            source = archive.extractfile(member)
            if source is None:
                raise SourceArtifactError(f"cannot read source archive member: {member.name}")
            with source, target.open("xb") as output:
                shutil.copyfileobj(source, output)

    return destination
