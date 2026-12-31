"""Cross-platform filesystem, permission, archive, and I/O fault builders."""

from __future__ import annotations

import errno
import io
import os
import stat
import tarfile
import zipfile
from pathlib import Path
from typing import Callable, List, Literal, Optional, Sequence, Tuple, TypeVar

T = TypeVar("T")

TarFaultMode = Literal[
    "truncated",
    "bad_header",
    "traversal",
    "symlink_escape",
    "hardlink_escape",
]

ZipFaultMode = Literal[
    "truncated",
    "bad_crc",
    "traversal",
    "duplicate_entry",
]


def create_corrupt_tar(
    target_path: Path | str,
    *,
    mode: TarFaultMode = "truncated",
    compressed: bool = True,
) -> Path:
    """Create a malformed or malicious ``.tar`` / ``.tar.gz`` archive for fault testing.

    :param target_path: Destination archive file path.
    :param mode: Fault category to embed.
    :param compressed: Whether to gzip-compress the tar stream.
    :returns: Path to the created archive.
    """
    archive = Path(target_path)
    archive.parent.mkdir(parents=True, exist_ok=True)
    open_mode: Literal["w:gz", "w"] = "w:gz" if compressed else "w"

    if mode == "bad_header":
        archive.write_bytes(b"NOT_A_VALID_TAR_ARCHIVE" * 64)
        return archive

    if mode == "truncated":
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode=open_mode) as tf:
            payload = b"x" * 8192
            info = tarfile.TarInfo(name="payload.bin")
            info.size = len(payload)
            tf.addfile(info, io.BytesIO(payload))
        raw = buf.getvalue()
        archive.write_bytes(raw[: max(16, len(raw) // 3)])
        return archive

    with tarfile.open(archive, mode=open_mode) as tf:
        if mode == "traversal":
            payload = b"escaped"
            info = tarfile.TarInfo(name="../escaped.txt")
            info.size = len(payload)
            tf.addfile(info, io.BytesIO(payload))
        elif mode == "symlink_escape":
            info = tarfile.TarInfo(name="escape_link")
            info.type = tarfile.SYMTYPE
            info.linkname = "../../outside.txt"
            tf.addfile(info)
        elif mode == "hardlink_escape":
            info = tarfile.TarInfo(name="escape_hardlink")
            info.type = tarfile.LNKTYPE
            info.linkname = "../../outside.txt"
            tf.addfile(info)
        else:
            raise ValueError(f"Unsupported tar fault mode: {mode}")

    return archive


def create_corrupt_zip(
    target_path: Path | str,
    *,
    mode: ZipFaultMode = "truncated",
) -> Path:
    """Create a generic malformed or malicious ZIP archive for fault testing."""
    archive = Path(target_path)
    archive.parent.mkdir(parents=True, exist_ok=True)

    if mode == "truncated":
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("data/sample.txt", "sample-content-" * 128)
        raw = buf.getvalue()
        archive.write_bytes(raw[: max(16, len(raw) // 2)])
        return archive

    if mode == "traversal":
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("../escape.txt", "escaped")
        return archive

    if mode == "duplicate_entry":
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("duplicate.txt", "first")
            zf.writestr("duplicate.txt", "second")
        return archive

    if mode == "bad_crc":
        buf = io.BytesIO()
        payload = b"checksum-protected-payload-data"
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_STORED) as zf:
            zf.writestr("file.bin", payload)
        mutated = bytearray(buf.getvalue())
        idx = mutated.find(payload)
        if idx == -1:
            raise RuntimeError("Failed to locate stored payload in ZIP buffer")
        mutated[idx] ^= 0xFF
        archive.write_bytes(bytes(mutated))
        return archive

    raise ValueError(f"Unsupported zip fault mode: {mode}")


def create_symlink_tree(
    root: Path | str,
    *,
    outside_target: Optional[Path | str] = None,
    link_name: str = "escape_link",
) -> Tuple[Path, Path]:
    """Create a directory containing a symlink pointing to ``outside_target``.

    Returns ``(link_path, resolved_target)``. Callers on Windows without
    Developer Mode or ``SeCreateSymbolicLinkPrivilege`` may receive
    :class:`OSError` (winerror 1314) and should skip symlink-specific assertions
    when unprivileged.
    """
    root_path = Path(root)
    root_path.mkdir(parents=True, exist_ok=True)
    if outside_target is None:
        target = root_path.parent / f"{root_path.name}_outside.txt"
        target.write_text("outside-secret", encoding="utf-8")
    else:
        target = Path(outside_target)
    link_path = root_path / link_name
    os.symlink(target, link_path, target_is_directory=target.is_dir())
    return link_path, target


def make_readonly(path: Path | str) -> int:
    """Strip write permission bits from a file or directory and return the prior mode."""
    target = Path(path)
    original_mode = stat.S_IMODE(target.stat().st_mode)
    readonly_mode = original_mode & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH)
    os.chmod(target, readonly_mode)
    return original_mode


def restore_writable(path: Path | str, mode: Optional[int] = None) -> None:
    """Restore write permissions on a file or directory so teardown cleanup succeeds."""
    target = Path(path)
    if not target.exists():
        return
    if mode is not None:
        os.chmod(target, mode)
    else:
        current = stat.S_IMODE(target.stat().st_mode)
        os.chmod(target, current | stat.S_IWUSR)


class PermissionTracker:
    """Track permission-mutated paths and automatically restore them on teardown."""

    def __init__(self) -> None:
        self._records: List[Tuple[Path, int]] = []

    def make_readonly(self, path: Path | str) -> Path:
        """Make ``path`` read-only and register it for automatic restoration."""
        target = Path(path)
        prior_mode = make_readonly(target)
        self._records.append((target, prior_mode))
        return target

    def restore_all(self) -> None:
        """Restore all tracked paths in reverse order (children before parents)."""
        for target, prior_mode in reversed(self._records):
            try:
                restore_writable(target, prior_mode)
            except OSError:
                pass
        self._records.clear()


class DiskFullFault:
    """Callable wrapper that raises ``OSError(errno.ENOSPC, ...)`` after ``allow_calls``."""

    def __init__(
        self,
        *,
        allow_calls: int = 0,
        message: str = "No space left on device",
    ) -> None:
        if allow_calls < 0:
            raise ValueError("allow_calls must be >= 0")
        self._allow_calls = allow_calls
        self._message = message
        self.calls = 0

    def trigger(self) -> None:
        """Increment call count and raise ``ENOSPC`` once the threshold is exceeded."""
        self.calls += 1
        if self.calls > self._allow_calls:
            raise OSError(errno.ENOSPC, self._message)

    def wrap(self, fn: Callable[..., T]) -> Callable[..., T]:
        """Return a wrapper around ``fn`` that injects ``ENOSPC`` after ``allow_calls``."""

        def _wrapped(*args: object, **kwargs: object) -> T:
            self.trigger()
            return fn(*args, **kwargs)

        return _wrapped


class TransientIOFault:
    """Callable wrapper that fails with an ``OSError`` for ``fail_times`` calls then succeeds."""

    def __init__(
        self,
        *,
        fail_times: int = 1,
        err_no: int = errno.EIO,
        message: str = "Transient I/O error",
        fail_on_calls: Optional[Sequence[int]] = None,
    ) -> None:
        if fail_times < 0:
            raise ValueError("fail_times must be >= 0")
        self._fail_times = fail_times
        self._err_no = err_no
        self._message = message
        self._fail_on_calls = set(fail_on_calls) if fail_on_calls is not None else None
        self.calls = 0
        self.failures = 0

    def check(self) -> None:
        """Advance call counter and raise ``OSError`` if this call is configured to fail."""
        self.calls += 1
        should_fail = (
            self.calls in self._fail_on_calls
            if self._fail_on_calls is not None
            else self.failures < self._fail_times
        )
        if should_fail:
            self.failures += 1
            raise OSError(self._err_no, self._message)

    def wrap(self, fn: Callable[..., T]) -> Callable[..., T]:
        """Return a wrapper around ``fn`` that injects configured transient I/O errors."""

        def _wrapped(*args: object, **kwargs: object) -> T:
            self.check()
            return fn(*args, **kwargs)

        return _wrapped
