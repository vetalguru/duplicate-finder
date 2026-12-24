# Copyright (c) 2025 Vitalii Shkibtan
# Licensed under the MIT License.
# See LICENSE file in the project root for full license text.

import errno
import os
import shutil
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from duplicate_finder import file_ops


@pytest.fixture
def cross_device(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make every move between two folders look like a move between disks."""
    real_replace = os.replace

    def replace(src: str | Path, dst: str | Path) -> None:
        if Path(src).parent != Path(dst).parent:
            raise OSError(errno.EXDEV, "Invalid cross-device link")
        real_replace(src, dst)

    monkeypatch.setattr(os, "replace", replace)


@pytest.fixture
def files(tmp_path: Path) -> tuple[Path, Path]:
    source = tmp_path / "a" / "photo.jpg"
    source.parent.mkdir()
    source.write_bytes(b"content")
    os.utime(source, (1_000_000_000, 1_000_000_000))
    target = tmp_path / "b" / "photo.jpg"
    file_ops.reserve(target)
    return source, target


def names(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir())


def test_reserve_never_overwrites(tmp_path: Path) -> None:
    target = tmp_path / "file.txt"
    target.write_text("mine")
    with pytest.raises(FileExistsError):
        file_ops.reserve(target)
    assert target.read_text() == "mine"


def test_reserve_free_name(tmp_path: Path) -> None:
    target = tmp_path / "sub" / "file.tar.gz"
    assert file_ops.reserve_free_name(target) == target
    assert file_ops.reserve_free_name(target).name == "file.tar (1).gz"
    assert file_ops.reserve_free_name(target).name == "file.tar (2).gz"


def test_reserve_free_name_fails_if_parent_is_file(tmp_path: Path) -> None:
    (tmp_path / "sub").write_text("not a folder")
    with pytest.raises(OSError):
        file_ops.reserve_free_name(tmp_path / "sub" / "file.txt")


def test_move_on_one_file_system(files: tuple[Path, Path]) -> None:
    source, target = files
    file_ops.move_into(source, target)
    assert not source.exists()
    assert target.read_bytes() == b"content"


@pytest.mark.usefixtures("cross_device")
def test_move_between_file_systems(files: tuple[Path, Path]) -> None:
    source, target = files
    # Windows can't delete read-only files
    mode = 0o666 if os.name == "nt" else 0o440
    source.chmod(mode)
    file_ops.move_into(source, target)
    assert not source.exists()
    assert target.read_bytes() == b"content"
    assert target.stat().st_mtime == 1_000_000_000
    assert target.stat().st_mode & 0o777 == mode
    assert names(target.parent) == ["photo.jpg"]


@pytest.fixture
def other_disk() -> Iterator[Path]:
    folder = Path("/dev/shm/duplicate-finder-test")
    if not folder.parent.is_dir():
        pytest.skip("needs /dev/shm")
    folder.mkdir()
    yield folder
    shutil.rmtree(folder)


def test_move_between_real_file_systems(
        files: tuple[Path, Path], other_disk: Path) -> None:
    source, _ = files
    if source.stat().st_dev == other_disk.stat().st_dev:
        pytest.skip("the same file system")
    target = other_disk / "photo.jpg"
    file_ops.reserve(target)
    file_ops.move_into(source, target)
    assert not source.exists()
    assert target.read_bytes() == b"content"
    assert target.stat().st_mtime == 1_000_000_000


def corrupt(src: str | Path, dst: str | Path) -> None:
    Path(dst).write_bytes(b"c0ntent")


def disk_full(src: str | Path, dst: str | Path) -> None:
    Path(dst).write_bytes(b"con")
    raise OSError(errno.ENOSPC, "No space left on device")


def interrupted(src: str | Path, dst: str | Path) -> None:
    Path(dst).write_bytes(b"con")
    raise KeyboardInterrupt


@pytest.mark.usefixtures("cross_device")
@pytest.mark.parametrize(
    "copyfile, error",
    [(corrupt, OSError),
     (disk_full, OSError),
     (interrupted, KeyboardInterrupt)])
def test_failed_copy_keeps_source(
    files: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    copyfile: Callable[[str | Path, str | Path], None],
    error: type[BaseException],
) -> None:
    source, target = files
    monkeypatch.setattr(shutil, "copyfile", copyfile)
    with pytest.raises(error):
        file_ops.move_into(source, target)
    assert source.read_bytes() == b"content"
    assert names(target.parent) == []


@pytest.mark.usefixtures("cross_device")
def test_source_that_cannot_be_removed_stays_alone(
        files: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    source, target = files
    real_unlink = os.unlink

    def unlink(path: str | Path) -> None:
        if Path(path) == source:
            raise PermissionError(errno.EACCES, "Permission denied")
        real_unlink(path)

    monkeypatch.setattr(os, "unlink", unlink)
    with pytest.raises(PermissionError):
        file_ops.move_into(source, target)
    assert source.read_bytes() == b"content"
    assert names(target.parent) == []


def test_failed_rename_keeps_source(
        files: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    source, target = files

    def replace(src: str | Path, dst: str | Path) -> None:
        raise PermissionError(errno.EACCES, "Permission denied")

    monkeypatch.setattr(os, "replace", replace)
    with pytest.raises(PermissionError):
        file_ops.move_into(source, target)
    assert source.read_bytes() == b"content"
    assert names(target.parent) == []


def test_interrupt_right_after_move_keeps_target(
        files: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    # The target is the only copy at this moment
    source, target = files
    real_replace = os.replace

    def replace(src: str | Path, dst: str | Path) -> None:
        real_replace(src, dst)
        raise KeyboardInterrupt

    monkeypatch.setattr(os, "replace", replace)
    with pytest.raises(KeyboardInterrupt):
        file_ops.move_into(source, target)
    assert target.read_bytes() == b"content"


def test_is_true_duplicate(tmp_path: Path) -> None:
    for name, content in (("a", "same"), ("b", "same"), ("c", "diff")):
        (tmp_path / name).write_text(content)
    a, b, c = (str(tmp_path / name) for name in "abc")
    assert file_ops.is_true_duplicate(a, b)
    assert not file_ops.is_true_duplicate(a, c)


def test_symlink_is_not_a_true_duplicate(tmp_path: Path) -> None:
    for name in "ab":
        (tmp_path / name).write_text("same")
    link = tmp_path / "link"
    try:
        link.symlink_to(tmp_path / "a")
    except OSError:
        pytest.skip("symlinks are not allowed")
    assert not file_ops.is_true_duplicate(str(link), str(tmp_path / "b"))
    assert not file_ops.is_true_duplicate(str(tmp_path / "b"), str(link))
