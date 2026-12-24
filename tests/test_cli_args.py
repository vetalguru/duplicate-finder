# Copyright (c) 2025 Vitalii Shkibtan
# Licensed under the MIT License.
# See LICENSE file in the project root for full license text.


import io
import os
import subprocess
import sys
from pathlib import Path
from typing import Optional
from unittest.mock import patch

import pytest

from duplicate_finder.__main__ import main
from duplicate_finder.duplicate_finder import DuplicateFinder


def create_file(path: Path, content: str = "data") -> str:
    path.write_text(content)
    return str(path)


def run_cli(
    *args: str, input_text: Optional[str] = None
) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        [sys.executable, "-m", "duplicate_finder", *args],
        capture_output=True,
        input=input_text,
        text=True,
    )
    return result


def test_help_shows_usage() -> None:
    result = run_cli("--help")
    assert result.returncode == 0
    assert "usage" in result.stdout.lower()


def test_find_duplicates_in_cli(tmp_path: Path) -> None:
    create_file(tmp_path / "a.txt", "dupe")
    create_file(tmp_path / "b.txt", "dupe")

    result = run_cli(str(tmp_path))
    assert result.returncode == 0
    assert "Duplicate files" in result.stdout


def test_dry_run_output(tmp_path: Path) -> None:
    create_file(tmp_path / "x1.txt", "dupe")
    create_file(tmp_path / "x2.txt", "dupe")

    result = run_cli(str(tmp_path), "--delete", "--dry-run")
    assert result.returncode == 0
    assert "[would delete]" in result.stdout


def test_exclude_via_cli(tmp_path: Path) -> None:
    create_file(tmp_path / "keep.txt", "abc")
    create_file(tmp_path / "skip.log", "abc")

    result = run_cli(str(tmp_path), "--exclude", "*.log")
    assert result.returncode == 0
    assert "Duplicate files" not in result.stdout


def call_main(*args: str) -> int:
    # In this process, so the coverage is measured
    with patch.object(sys, "argv", ["duplicate-finder", *args]):
        return main()


def test_interactive_dry_run_via_cli(tmp_path: Path) -> None:
    create_file(tmp_path / "a.txt", "dupe")
    create_file(tmp_path / "b.txt", "dupe")

    result = run_cli(str(tmp_path), "-t", "-n", input_text="1\n")
    assert result.returncode == 0
    assert "[would delete]" in result.stdout
    assert (tmp_path / "b.txt").exists()


def test_move_and_undo_via_cli(tmp_path: Path) -> None:
    folder = tmp_path / "folder"
    folder.mkdir()
    create_file(folder / "a.txt", "dupe")
    create_file(folder / "b.txt", "dupe")
    store = tmp_path / "store"

    result = run_cli(str(folder), "--move-to", str(store), input_text="y\n")
    assert result.returncode == 0, result.stderr
    assert not (folder / "b.txt").exists()
    assert (store / "b.txt").read_text() == "dupe"

    journal, = store.glob("duplicate-finder-moves-*.jsonl")
    assert call_main("--undo", str(journal), "--dry-run") == 0
    assert not (folder / "b.txt").exists()
    assert call_main("--undo", str(journal)) == 0
    assert (folder / "b.txt").read_text() == "dupe"
    # The file is gone from the storage and lost in the folder
    (folder / "b.txt").unlink()
    assert call_main("--undo", str(journal)) == 1


def test_documented_size_units(tmp_path: Path) -> None:
    assert call_main(str(tmp_path), "--min-size", "100K",
                     "--max-size", "100M") == 0


@pytest.mark.parametrize(
    "args",
    [[],
     [".", "--undo", "journal"],
     ["--undo", "journal", "--interactive"],
     ["--undo", "journal", "--delete"],
     [".", "--delete", "--move-to", "x"]])
def test_wrong_arguments(args: list[str]) -> None:
    with pytest.raises(SystemExit) as e:
        call_main(*args)
    assert e.value.code == 2


def test_wrong_values_are_explained(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert call_main(str(tmp_path / "missing")) == 2
    assert "is not a directory" in capsys.readouterr().err
    assert call_main("--undo", str(tmp_path / "missing")) == 1
    assert "Can't read the journal" in capsys.readouterr().err


def test_interrupt(tmp_path: Path) -> None:
    with patch.object(DuplicateFinder, "run", side_effect=KeyboardInterrupt):
        assert call_main(str(tmp_path)) == 130


def test_stdout_of_another_type(tmp_path: Path) -> None:
    with patch.object(sys, "stdout", io.StringIO()):
        assert call_main(str(tmp_path)) == 0


@pytest.mark.skipif(sys.platform != "linux",
                    reason="needs a file system that takes any bytes")
def test_undecodable_names_are_printed(tmp_path: Path) -> None:
    for name in (b"1\xe9", b"2\xe9"):
        create_file(tmp_path / os.fsdecode(name), "dupe")
    result = run_cli(str(tmp_path))
    assert result.returncode == 0, result.stderr
    assert "1\\udce9" in result.stdout
