"""Tests for cross-platform filesystem, archive, and I/O fault builders."""

from __future__ import annotations

import errno
import os
import tarfile
import zipfile

import pytest

from bsm_test_utils.faults import (
    DiskFullFault,
    PermissionTracker,
    TransientIOFault,
    create_corrupt_tar,
    create_corrupt_zip,
    create_symlink_tree,
)


@pytest.mark.parametrize(
    "mode",
    ["truncated", "bad_header", "traversal", "symlink_escape", "hardlink_escape"],
)
def test_create_corrupt_tar_modes(tmp_path, mode):
    archive = create_corrupt_tar(tmp_path / f"{mode}.tar.gz", mode=mode)
    assert archive.is_file()
    if mode in ("traversal", "symlink_escape", "hardlink_escape"):
        with tarfile.open(archive, "r:gz") as tf:
            members = tf.getmembers()
            assert len(members) == 1
            if mode == "traversal":
                assert members[0].name == "../escaped.txt"
            elif mode == "symlink_escape":
                assert members[0].issym()
                assert members[0].linkname == "../../outside.txt"
            else:
                assert members[0].islnk()
                assert members[0].linkname == "../../outside.txt"
    else:
        with pytest.raises((tarfile.ReadError, EOFError, OSError)):
            with tarfile.open(archive, "r:gz") as tf:
                for member in tf.getmembers():
                    extracted = tf.extractfile(member)
                    if extracted is not None:
                        extracted.read()


@pytest.mark.parametrize(
    "mode",
    ["truncated", "bad_crc", "traversal", "duplicate_entry"],
)
def test_create_corrupt_zip_modes(tmp_path, mode):
    archive = create_corrupt_zip(tmp_path / f"{mode}.zip", mode=mode)
    assert archive.is_file()
    if mode == "truncated":
        with pytest.raises(zipfile.BadZipFile):
            zipfile.ZipFile(archive, "r")
    elif mode == "bad_crc":
        with zipfile.ZipFile(archive, "r") as zf:
            assert zf.testzip() == "file.bin"
    elif mode == "traversal":
        with zipfile.ZipFile(archive, "r") as zf:
            assert "../escape.txt" in zf.namelist()
    elif mode == "duplicate_entry":
        with zipfile.ZipFile(archive, "r") as zf:
            assert zf.namelist().count("duplicate.txt") == 2


def test_create_symlink_tree(tmp_path):
    try:
        link_path, target = create_symlink_tree(tmp_path / "sandbox")
    except OSError as exc:
        if getattr(exc, "winerror", None) == 1314:
            pytest.skip("Windows symlink privilege not available")
        raise
    assert link_path.is_symlink()
    assert target.exists()
    assert link_path.resolve() == target.resolve()


def test_permission_tracker_restores_readonly_paths(tmp_path, permission_tracker):
    sample = tmp_path / "locked.txt"
    sample.write_text("hello", encoding="utf-8")
    permission_tracker.make_readonly(sample)
    assert (
        not os.access(sample, os.W_OK) or os.geteuid() == 0
        if hasattr(os, "geteuid")
        else True
    )

    tracker2 = PermissionTracker()
    sample2 = tmp_path / "locked2.txt"
    sample2.write_text("world", encoding="utf-8")
    tracker2.make_readonly(sample2)
    tracker2.restore_all()
    sample2.write_text("updated", encoding="utf-8")
    assert sample2.read_text(encoding="utf-8") == "updated"


def test_disk_full_and_transient_io_faults():
    disk_full = DiskFullFault(allow_calls=1)
    wrapped = disk_full.wrap(lambda x: x * 2)
    assert wrapped(5) == 10
    with pytest.raises(OSError) as exc_info:
        wrapped(6)
    assert exc_info.value.errno == errno.ENOSPC

    transient = TransientIOFault(fail_times=2, err_no=errno.EIO)
    wrapped_io = transient.wrap(lambda: "ok")
    for _ in range(2):
        with pytest.raises(OSError) as io_exc:
            wrapped_io()
        assert io_exc.value.errno == errno.EIO
    assert wrapped_io() == "ok"
