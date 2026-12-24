# Copyright (c) 2025 Vitalii Shkibtan
# Licensed under the MIT License.
# See LICENSE file in the project root for full license text.

import contextlib
import errno
import os
import shutil
import stat
import tempfile
from collections.abc import Iterator
from pathlib import Path

from duplicate_finder import utils


def candidate_names(target: Path) -> Iterator[Path]:
    """Yield 'name.ext', then 'name (1).ext', 'name (2).ext' and so on."""
    yield target
    number = 1
    while True:
        yield target.with_name(f"{target.stem} ({number}){target.suffix}")
        number += 1


def reserve(target: Path) -> None:
    """
    Create an empty placeholder at the target path.

    Raises FileExistsError if anything is already there, so an existing
    file is never overwritten, even if it appeared a moment ago.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    os.close(os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY))


def reserve_free_name(target: Path) -> Path:
    """Reserve the target path or the nearest free name next to it."""
    target.parent.mkdir(parents=True, exist_ok=True)
    names = candidate_names(target)
    while True:
        candidate = next(names)
        with contextlib.suppress(FileExistsError):
            reserve(candidate)
            return candidate


def move_into(source: Path, reserved: Path) -> None:
    """
    Move the source file over a placeholder made by reserve().

    Between file systems the file is copied, the copy is compared with the
    source byte by byte, and only then the source is removed. If anything
    fails, the source stays and the placeholder is cleaned up.
    """
    try:
        try:
            os.replace(source, reserved)
        except OSError as e:
            if e.errno != errno.EXDEV:
                raise
            _copy_verified(source, reserved)
            os.unlink(source)
    except BaseException:
        # An interrupt can arrive right after a successful move. The target
        # is then the only copy, so it is removed only if the source exists.
        if os.path.lexists(source):
            reserved.unlink(missing_ok=True)
        raise


def _copy_verified(source: Path, target: Path) -> None:
    # Copy under a temporary name, so a half-written file never gets
    # the final name
    fd, temp_name = tempfile.mkstemp(
        prefix=".duplicate-finder-", suffix=".part", dir=target.parent)
    os.close(fd)
    try:
        shutil.copyfile(source, temp_name)
        with open(temp_name, "rb+") as f:
            os.fsync(f.fileno())
        # Only root can change the owner, and Windows has no os.chown
        with contextlib.suppress(OSError, AttributeError):
            info = os.stat(source)
            os.chown(temp_name, info.st_uid, info.st_gid)
        shutil.copystat(source, temp_name)
        if not utils.files_are_identical(str(source), temp_name):
            raise OSError("the copy differs from the original")
        os.replace(temp_name, target)
    except BaseException:
        Path(temp_name).unlink(missing_ok=True)
        raise
    _sync_folder(target.parent)


def _sync_folder(folder: Path) -> None:
    # Windows can't open a folder; there the file itself is already synced
    with contextlib.suppress(OSError):
        fd = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def is_regular_file(path: str) -> bool:
    """Check that the path is a file itself, not a link to one."""
    return stat.S_ISREG(os.lstat(path).st_mode)


def is_true_duplicate(path: str, kept: str) -> bool:
    """
    Check right before removing the path that its content is still kept.

    Files can change between hashing and removal, so both files are read
    again and compared byte by byte.
    """
    return (is_regular_file(path)
            and is_regular_file(kept)
            and utils.files_are_identical(path, kept))
