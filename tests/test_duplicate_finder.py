# Copyright (c) 2025 Vitalii Shkibtan
# Licensed under the MIT License.
# See LICENSE file in the project root for full license text.

import os
from pathlib import Path
from typing import List, Optional
from unittest.mock import patch

import pytest

from duplicate_finder import utils
from duplicate_finder.duplicate_finder import DuplicateFinder
from duplicate_finder.duplicate_finder_config import DuplicateFinderConfig


def create_file(path: Path, content: bytes) -> Path:
    path.write_bytes(content)
    return path


def make_config(
    folder: Path,
    *,
    exclude_patterns: Optional[List[str]] = None,
    include_patterns: Optional[List[str]] = None,
    max_file_size_str: Optional[str] = None,
    min_file_size_str: Optional[str] = None,
    output_file_path: Optional[str] = None,
    sort_by_group_size: bool = False,
    sort_by_file_size: bool = False,
    threads_count: int = 1,
    verify_content: bool = False,
    delete_duplicates: bool = False,
    delete_report_file_path: Optional[str] = None,
    interactive_mode: bool = False,
    dry_run: bool = False,
    move_to_folder: Optional[str] = None,
) -> DuplicateFinderConfig:
    return DuplicateFinderConfig(
        scan_folder_path=str(folder),
        exclude_patterns=exclude_patterns,
        include_patterns=include_patterns,
        max_file_size_str=max_file_size_str,
        min_file_size_str=min_file_size_str,
        output_file_path=output_file_path,
        sort_by_group_size=sort_by_group_size,
        sort_by_file_size=sort_by_file_size,
        threads_count=threads_count,
        verify_content=verify_content,
        delete_duplicates=delete_duplicates,
        delete_report_file_path=delete_report_file_path,
        interactive_mode=interactive_mode,
        dry_run=dry_run,
        move_to_folder=move_to_folder,
    )


def test_finds_identical_files(tmp_path: Path) -> None:
    file1 = create_file(tmp_path / "a.txt", b"duplicate content")
    file2 = create_file(tmp_path / "b.txt", b"duplicate content")

    config = make_config(tmp_path, verify_content=True)
    finder = DuplicateFinder()
    result = finder.run(config)

    file_paths = {str(file1.resolve()), str(file2.resolve())}
    assert any(
        file_paths.issubset(set(group))
        for group in result
    ), f"Duplicate groups found: {result}"


def test_no_duplicates(tmp_path: Path) -> None:
    create_file(tmp_path / "a.txt", b"hello")
    create_file(tmp_path / "b.txt", b"world")

    config = make_config(tmp_path)
    finder = DuplicateFinder()
    result = finder.run(config)

    assert result == [] or all(len(group) == 1 for group in result)


def test_exclude_patterns(tmp_path: Path) -> None:
    create_file(tmp_path / "a.txt", b"same")
    create_file(tmp_path / "b.log", b"same")

    config = make_config(tmp_path, exclude_patterns=["*.log"])
    finder = DuplicateFinder()
    result = finder.run(config)

    assert not any("b.log" in str(f) for group in result for f in group)


def test_delete_duplicates(tmp_path: Path) -> None:
    create_file(tmp_path / "a.txt", b"dup")
    create_file(tmp_path / "b.txt", b"dup")

    config = make_config(tmp_path, delete_duplicates=True, dry_run=False)

    finder = DuplicateFinder()
    with patch("builtins.input", return_value="y"):
        finder.run(config)

    remaining_files = list(tmp_path.iterdir())
    assert len(remaining_files) == 1
    assert remaining_files[0].read_bytes() == b"dup"


def test_verify_content_true(tmp_path: Path) -> None:
    create_file(tmp_path / "a.txt", b"abcd")
    create_file(tmp_path / "b.txt", b"abce")

    config = make_config(tmp_path, verify_content=True)
    finder = DuplicateFinder()
    result = finder.run(config)

    assert all(len(group) == 1 for group in result)


def names(groups: List[List[str]]) -> List[List[str]]:
    return [[Path(path).name for path in group] for group in groups]


def test_verify_content_splits_equal_hashes(tmp_path: Path) -> None:
    # Two pairs that differ in content but got the same hash
    for name, content in (("a", b"1"), ("b", b"2"), ("c", b"1"), ("d", b"2")):
        create_file(tmp_path / name, content)

    config = make_config(tmp_path, verify_content=True)
    with patch.object(utils, "calc_file_sha256", return_value="collision"):
        result = DuplicateFinder().run(config)

    assert names(result) == [["a", "c"], ["b", "d"]]


def test_verify_content_leaves_out_unreadable_files(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    for name in "ab":
        create_file(tmp_path / name, b"same")

    config = make_config(tmp_path, verify_content=True)
    with patch.object(utils, "files_are_identical", side_effect=OSError):
        assert DuplicateFinder().run(config) == []
    assert "Failed to compare" in capsys.readouterr().out


def test_verify_content_skips_single_files() -> None:
    assert DuplicateFinder._verify_content({"hash": ["a"]}) == {}


def test_unreadable_file_is_not_hashed(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    for name in "ab":
        create_file(tmp_path / name, b"same")

    with patch.object(utils, "calc_file_sha256", side_effect=OSError("bad")):
        assert DuplicateFinder().run(make_config(tmp_path)) == []
    assert "Failed to hash" in capsys.readouterr().out


def test_empty_folder(tmp_path: Path) -> None:
    assert DuplicateFinder().run(make_config(tmp_path)) == []


def test_empty_steps() -> None:
    assert DuplicateFinder._remove_single_files_from_file_list({}) == {}
    assert DuplicateFinder._group_files_by_hash({}) == {}
    DuplicateFinder._print_duplicates([])


def test_folder_disappears_before_scan(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    tmp_path.rmdir()
    assert DuplicateFinder().run(config) == []


def test_unreadable_folder_is_reported(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with patch("os.scandir", side_effect=PermissionError(13, "No", "sub")):
        assert DuplicateFinder().run(make_config(tmp_path)) == []
    assert "Skipping sub due to access error" in capsys.readouterr().out


def test_file_that_disappears_during_scan(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    create_file(tmp_path / "a", b"same")
    config = make_config(tmp_path)
    error = FileNotFoundError(2, "Gone", "a")
    with patch.object(Path, "lstat", side_effect=error):
        assert DuplicateFinder().run(config) == []
    assert "Skipping a due to access error" in capsys.readouterr().out


def test_symlinks_are_ignored(tmp_path: Path) -> None:
    folder = tmp_path / "folder"
    folder.mkdir()
    create_file(folder / "a", b"same")
    try:
        (tmp_path / "file_link").symlink_to(folder / "a")
        (tmp_path / "folder_link").symlink_to(folder)
    except OSError:
        pytest.skip("symlinks are not allowed")
    assert DuplicateFinder().run(make_config(tmp_path)) == []


def test_hard_links_are_not_duplicates(tmp_path: Path) -> None:
    os.link(create_file(tmp_path / "a", b"same"), tmp_path / "b")
    assert DuplicateFinder().run(make_config(tmp_path)) == []


def test_group_of_disappeared_files(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    group = [str(tmp_path / name) for name in "ab"]
    assert DuplicateFinder._group_duplicates({"hash": group}) == []
    assert DuplicateFinder._group_file_size(group) == 0
    assert "due to access error" in capsys.readouterr().out


@pytest.mark.parametrize(
    "min_size, max_size, expected",
    [(None, None, [["a", "b"], ["c", "d"], ["e", "f"]]),
     (None, "0", [["a", "b"]]),
     ("0", None, [["a", "b"], ["c", "d"], ["e", "f"]]),
     ("1", "1", [["c", "d"]]),
     ("1", None, [["c", "d"], ["e", "f"]])])
def test_size_limits(tmp_path: Path, min_size: Optional[str],
                     max_size: Optional[str],
                     expected: List[List[str]]) -> None:
    for name, content in zip("abcdef", (b"", b"", b"1", b"1", b"22", b"22")):
        create_file(tmp_path / name, content)

    config = make_config(tmp_path, min_file_size_str=min_size,
                         max_file_size_str=max_size)
    assert names(DuplicateFinder().run(config)) == expected


@pytest.mark.parametrize(
    "pattern, matched",
    [("temp/*", ["1", "2"]),
     ("**/deep/temp/**", ["1", "2"]),
     ("*/temp/x/deep/*", ["1", "2"]),
     ("1", ["1"]),
     ("*.log", [])])
def test_patterns(tmp_path: Path, pattern: str, matched: List[str]) -> None:
    # The path to the scanned folder itself must not count
    folder = tmp_path / "temp" / "x"
    (folder / "deep" / "temp" / "sub").mkdir(parents=True)
    create_file(folder / "deep" / "temp" / "1", b"")
    create_file(folder / "deep" / "temp" / "sub" / "2", b"")
    create_file(folder / "temporary", b"")

    def selected(include: Optional[List[str]] = None,
                 exclude: Optional[List[str]] = None) -> List[str]:
        found = DuplicateFinder._get_files_list(
            str(folder), include_patterns=include, exclude_patterns=exclude)
        return sorted(Path(path).name for path in found.get(0, []))

    others = [n for n in ("1", "2", "temporary") if n not in matched]
    assert selected(include=[pattern]) == matched
    assert selected(exclude=[pattern]) == others


def test_sorting(tmp_path: Path) -> None:
    for name, content in (("a", b"1"), ("b", b"1"),
                          ("c", b"2"), ("d", b"2"), ("e", b"2"),
                          ("f", b"333"), ("g", b"333")):
        create_file(tmp_path / name, content)
    ab, cde, fg = ["a", "b"], ["c", "d", "e"], ["f", "g"]

    def result(config: DuplicateFinderConfig) -> List[List[str]]:
        return names(DuplicateFinder().run(config))

    assert result(make_config(tmp_path)) == [ab, cde, fg]
    assert result(make_config(tmp_path, sort_by_group_size=True)
                  ) == [cde, ab, fg]
    assert result(make_config(tmp_path, sort_by_file_size=True)
                  ) == [fg, ab, cde]


def test_output_report(tmp_path: Path) -> None:
    folder = tmp_path / "x"
    folder.mkdir()
    for name in "ab":
        create_file(folder / name, b"same")
    output = tmp_path / "out.txt"
    DuplicateFinder().run(make_config(folder, output_file_path=str(output)))
    text = output.read_text(encoding="utf-8")
    assert "Group 1/1 (2 file(s), size: 4 bytes)" in text
    assert str(folder.resolve() / "a") in text


def test_output_report_failure(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    for name in "ab":
        create_file(tmp_path / name, b"same")
    DuplicateFinder().run(
        make_config(tmp_path, output_file_path=str(tmp_path)))
    assert "Failed to save to file" in capsys.readouterr().out
