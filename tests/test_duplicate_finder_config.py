# Copyright (c) 2025 Vitalii Shkibtan
# Licensed under the MIT License.
# See LICENSE file in the project root for full license text.

import tempfile
from collections.abc import Generator
from pathlib import Path

import pytest

from duplicate_finder.duplicate_finder_config import DuplicateFinderConfig


@pytest.fixture
def temp_dir() -> Generator[str, None, None]:
    with tempfile.TemporaryDirectory() as tmpdir:
        yield tmpdir


def test_normalize_dir_path_valid(temp_dir: str) -> None:
    cfg = DuplicateFinderConfig(scan_folder_path=temp_dir)
    assert Path(cfg.scan_folder_path) == Path(temp_dir).resolve()


def test_normalize_dir_path_invalid() -> None:
    with pytest.raises(ValueError):
        DuplicateFinderConfig(scan_folder_path="/non/existent/path")


def test_normalize_pattern() -> None:
    cfg = DuplicateFinderConfig(scan_folder_path=".",
                                exclude_patterns=[" a ", "", "b"])
    assert cfg.exclude_patterns == ["a", "b"]


def test_normalize_pattern_none() -> None:
    cfg = DuplicateFinderConfig(scan_folder_path=".")
    assert cfg.exclude_patterns is None


def test_normalize_str_file_size_valid(temp_dir: str) -> None:
    cfg = DuplicateFinderConfig(
        scan_folder_path=temp_dir,
        max_file_size_str="10MB",
        min_file_size_str="1KB"
    )
    assert isinstance(cfg.max_file_size, int)
    assert isinstance(cfg.min_file_size, int)
    assert cfg.max_file_size > cfg.min_file_size


@pytest.mark.parametrize("size_str", ["10", "2.5GB", "100KiB", "10M"])
def test_normalize_str_file_size_various(size_str: str, temp_dir: str) -> None:
    cfg = DuplicateFinderConfig(scan_folder_path=temp_dir,
                                max_file_size_str=size_str)
    assert isinstance(cfg.max_file_size, int)


@pytest.mark.parametrize("size_str", ["abc", "1.2.3GB", ""])
def test_normalize_str_file_size_invalid(size_str: str, temp_dir: str) -> None:
    with pytest.raises(ValueError):
        DuplicateFinderConfig(scan_folder_path=temp_dir,
                              max_file_size_str=size_str)


def test_normalize_file_path_none(temp_dir: str) -> None:
    cfg = DuplicateFinderConfig(scan_folder_path=temp_dir,
                                output_file_path=None)
    assert cfg.output_file_path is None


def test_normalize_file_path_valid(temp_dir: str) -> None:
    path = Path(temp_dir) / "output.txt"
    cfg = DuplicateFinderConfig(scan_folder_path=temp_dir,
                                output_file_path=str(path))
    assert cfg.output_file_path == str(path.resolve())


def test_normalize_threads_counter_default(temp_dir: str) -> None:
    cfg = DuplicateFinderConfig(scan_folder_path=temp_dir,
                                threads_count=0)
    assert cfg.threads_count > 0


def test_normalize_threads_counter_custom(temp_dir: str) -> None:
    cfg = DuplicateFinderConfig(scan_folder_path=temp_dir,
                                threads_count=4)
    assert cfg.threads_count == 4


def test_normalize_threads_counter_warns(
        temp_dir: str, capsys: pytest.CaptureFixture[str]) -> None:
    cfg = DuplicateFinderConfig(scan_folder_path=temp_dir,
                                threads_count=33)
    assert cfg.threads_count == 33
    assert "WARNING: Using 33 threads" in capsys.readouterr().out


def test_move_folder_is_resolved(tmp_path: Path) -> None:
    cfg = DuplicateFinderConfig(scan_folder_path=str(tmp_path),
                                move_to_folder=str(tmp_path / "x" / ".."
                                                   / "dupes"))
    assert cfg.move_to_folder == str((tmp_path / "dupes").resolve())


def test_move_folder_must_be_a_folder(tmp_path: Path) -> None:
    (tmp_path / "file").write_text("x")
    with pytest.raises(ValueError, match="not a directory"):
        DuplicateFinderConfig(scan_folder_path=str(tmp_path),
                              move_to_folder=str(tmp_path / "file"))


@pytest.mark.parametrize("move_to", [".", ".."])
def test_move_folder_must_not_hold_scanned(
        tmp_path: Path, move_to: str) -> None:
    with pytest.raises(ValueError, match="contains the scanned folder"):
        DuplicateFinderConfig(scan_folder_path=str(tmp_path),
                              move_to_folder=str(tmp_path / move_to))


def test_move_folder_must_not_be_empty(tmp_path: Path) -> None:
    # An unset shell variable must not turn into the current folder
    with pytest.raises(ValueError, match="empty"):
        DuplicateFinderConfig(scan_folder_path=str(tmp_path),
                              move_to_folder="")


def test_move_and_delete_exclude_each_other(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="not both"):
        DuplicateFinderConfig(scan_folder_path=str(tmp_path),
                              move_to_folder=str(tmp_path / "dupes"),
                              delete_duplicates=True)
