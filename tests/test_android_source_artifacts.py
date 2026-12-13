import hashlib
import io
import tarfile
from pathlib import Path
from urllib.request import Request

import pytest

from tools.android_build.source_artifacts import (
    SourceArtifactError,
    download_verified_source,
    safe_extract_source_tarball,
    verify_sha256,
)


class FakeResponse(io.BytesIO):
    def __init__(self, payload: bytes, final_url: str):
        super().__init__(payload)
        self.final_url = final_url

    def geturl(self):
        return self.final_url


def test_verify_sha256_accepts_exact_content(tmp_path):
    artifact = tmp_path / "source.tgz"
    artifact.write_bytes(b"pinned-source")
    expected = hashlib.sha256(b"pinned-source").hexdigest()
    assert verify_sha256(artifact, expected) == expected


def test_verify_sha256_rejects_mismatch(tmp_path):
    artifact = tmp_path / "source.tgz"
    artifact.write_bytes(b"unexpected")
    with pytest.raises(SourceArtifactError, match="SHA-256 mismatch"):
        verify_sha256(artifact, "0" * 64)


def test_download_verified_source_checks_hash_before_replacing_destination(tmp_path):
    payload = b"verified source bytes"
    expected = hashlib.sha256(payload).hexdigest()
    destination = tmp_path / "cache" / "source.tgz"

    def opener(request: Request, timeout: int):
        assert request.full_url == "https://www.python.org/ftp/python/3.13.18/Python-3.13.18.tgz"
        assert timeout == 60
        return FakeResponse(payload, request.full_url)

    result = download_verified_source(
        "https://www.python.org/ftp/python/3.13.18/Python-3.13.18.tgz",
        expected,
        destination,
        opener=opener,
    )
    assert result == destination
    assert destination.read_bytes() == payload
    assert not destination.with_name(destination.name + ".download").exists()


def test_download_verified_source_rejects_unapproved_host(tmp_path):
    with pytest.raises(SourceArtifactError, match="approved source host"):
        download_verified_source(
            "https://example.com/source.tgz", "0" * 64, tmp_path / "source.tgz"
        )


def test_download_verified_source_rejects_unapproved_redirect(tmp_path):
    def opener(request: Request, timeout: int):
        return FakeResponse(b"payload", "https://example.invalid/payload")

    with pytest.raises(SourceArtifactError, match="redirected to an unapproved host"):
        download_verified_source(
            "https://github.com/source.tgz", "0" * 64, tmp_path / "source.tgz", opener=opener
        )


def test_download_verified_source_does_not_replace_existing_file_on_hash_failure(tmp_path):
    destination = tmp_path / "source.tgz"
    destination.write_bytes(b"old-good-cache")

    def opener(request: Request, timeout: int):
        return FakeResponse(b"bad-new-source", request.full_url)

    with pytest.raises(SourceArtifactError, match="SHA-256 mismatch"):
        download_verified_source(
            "https://www.python.org/source.tgz", "0" * 64, destination, opener=opener
        )
    assert destination.read_bytes() == b"old-good-cache"


def _make_tar(path: Path, name: str, payload: bytes = b"source"):
    with tarfile.open(path, "w:gz") as archive:
        info = tarfile.TarInfo(name)
        info.size = len(payload)
        archive.addfile(info, io.BytesIO(payload))


def test_safe_extract_source_tarball_extracts_regular_files(tmp_path):
    archive = tmp_path / "source.tgz"
    _make_tar(archive, "Python-3.13.18/README", b"ok")
    output = safe_extract_source_tarball(archive, tmp_path / "out")
    assert (output / "Python-3.13.18" / "README").read_bytes() == b"ok"


def test_safe_extract_source_tarball_ignores_root_directory_entries(tmp_path):
    archive = tmp_path / "root-entry.tgz"
    with tarfile.open(archive, "w:gz") as bundle:
        root = tarfile.TarInfo(".")
        root.type = tarfile.DIRTYPE
        bundle.addfile(root)
        info = tarfile.TarInfo("Python-3.13.18/README")
        payload = b"ok"
        info.size = len(payload)
        bundle.addfile(info, io.BytesIO(payload))

    output = safe_extract_source_tarball(archive, tmp_path / "out")
    assert (output / "Python-3.13.18" / "README").read_bytes() == b"ok"


@pytest.mark.parametrize("name", ["../escape", "/absolute", "C:/escape", "dir\\..\\escape"])
def test_safe_extract_source_tarball_rejects_unsafe_paths(tmp_path, name):
    archive = tmp_path / "unsafe.tgz"
    _make_tar(archive, name)
    with pytest.raises(SourceArtifactError, match="unsafe path"):
        safe_extract_source_tarball(archive, tmp_path / "out")


def test_safe_extract_source_tarball_rejects_symlinks(tmp_path):
    archive = tmp_path / "symlink.tgz"
    with tarfile.open(archive, "w:gz") as bundle:
        info = tarfile.TarInfo("source/link")
        info.type = tarfile.SYMTYPE
        info.linkname = "../../escape"
        bundle.addfile(info)
    with pytest.raises(SourceArtifactError, match="special file"):
        safe_extract_source_tarball(archive, tmp_path / "out")
