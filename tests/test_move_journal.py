# Copyright (c) 2025 Vitalii Shkibtan
# Licensed under the MIT License.
# See LICENSE file in the project root for full license text.

import json
from pathlib import Path

import pytest

from duplicate_finder.move_journal import (JOURNAL_PREFIX, JournalError,
                                           MoveJournal, MoveRecord,
                                           read_journal, undo_moves)


@pytest.fixture
def root(tmp_path: Path) -> Path:
    folder = tmp_path.resolve() / "root"
    folder.mkdir()
    return folder


@pytest.fixture
def journal(root: Path) -> MoveJournal:
    """A journal of two moved files: one.txt and deep/er/two.txt."""
    store = root.parent / "store"
    result = MoveJournal(store, root)
    for name in ("one.txt", "deep/er/two.txt"):
        moved = store / name
        moved.parent.mkdir(parents=True, exist_ok=True)
        moved.write_text(name)
        result.add(MoveRecord(name, name, str(root / "kept"), len(name)))
    return result


def test_journal_round_trip(root: Path, journal: MoveJournal) -> None:
    assert journal.path.name.startswith(JOURNAL_PREFIX)
    assert read_journal(journal.path) == (root, [
        MoveRecord("one.txt", "one.txt", str(root / "kept"), 7),
        MoveRecord("deep/er/two.txt", "deep/er/two.txt",
                   str(root / "kept"), 15),
    ], 0)


def test_two_journals_in_one_second(root: Path) -> None:
    store = root.parent / "store"
    paths = {MoveJournal(store, root).path for _ in range(3)}
    assert len(paths) == 3


def test_undecodable_name_survives(root: Path) -> None:
    journal = MoveJournal(root.parent / "store", root)
    # What Python makes of the byte 0xE9 in a file name on Linux
    name = "caf\udce9"
    journal.add(MoveRecord(name, name, name, 1))
    assert read_journal(journal.path)[1][0].source == name


def test_journal_cannot_be_created(root: Path) -> None:
    (root / "file").write_text("x")
    with pytest.raises(JournalError, match="Can't create"):
        MoveJournal(root / "file", root)


def test_journal_cannot_be_written(root: Path, journal: MoveJournal) -> None:
    journal.path = root / "missing" / "journal"
    with pytest.raises(JournalError, match="Can't write"):
        journal.add(MoveRecord("a", "a", "b", 1))


@pytest.mark.parametrize(
    "content",
    ["", "text\n", "[]\n", "{}\n", '{"type": "move"}\n',
     '{"type": "header", "version": 2, "root": "/"}\n',
     '{"type": "header", "version": 1, "root": 5}\n',
     '{"type": "header", "version": 1}\n', "\u0444\n"])
def test_not_a_journal(tmp_path: Path, content: str) -> None:
    path = tmp_path / "file"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(JournalError, match="Can't read"):
        read_journal(path)


def test_missing_journal(tmp_path: Path) -> None:
    with pytest.raises(JournalError, match="Can't read"):
        undo_moves(str(tmp_path / "missing"))


def test_undo(root: Path, journal: MoveJournal,
              capsys: pytest.CaptureFixture[str]) -> None:
    assert undo_moves(str(journal.path)) == 0
    assert (root / "one.txt").read_text() == "one.txt"
    assert (root / "deep/er/two.txt").read_text() == "deep/er/two.txt"
    # Only the journal is left in the storage
    assert list(journal.path.parent.iterdir()) == [journal.path]
    assert "Total restored: 2" in capsys.readouterr().out


def test_undo_twice(journal: MoveJournal,
                    capsys: pytest.CaptureFixture[str]) -> None:
    undo_moves(str(journal.path))
    capsys.readouterr()
    assert undo_moves(str(journal.path)) == 0
    out = capsys.readouterr().out
    assert out.count("Already in place") == 2
    assert "Total restored: 0" in out


def test_undo_dry_run(root: Path, journal: MoveJournal,
                      capsys: pytest.CaptureFixture[str]) -> None:
    assert undo_moves(str(journal.path), dry_run=True) == 0
    assert list(root.iterdir()) == []
    out = capsys.readouterr().out
    assert out.count("[would restore]") == 2
    assert "Total possible restores: 2" in out


def test_undo_from_a_relocated_folder(
        root: Path, journal: MoveJournal) -> None:
    store = journal.path.parent.rename(root.parent / "archive")
    assert undo_moves(str(store / journal.path.name)) == 0
    assert (root / "one.txt").exists()


def test_undo_keeps_other_files(root: Path, journal: MoveJournal) -> None:
    other = journal.path.parent / "deep" / "other.txt"
    other.write_text("other")
    assert undo_moves(str(journal.path)) == 0
    assert other.exists()
    assert not (other.parent / "er").exists()


def test_undo_never_overwrites(root: Path, journal: MoveJournal,
                               capsys: pytest.CaptureFixture[str]) -> None:
    (root / "one.txt").write_text("new")
    assert undo_moves(str(journal.path)) == 1
    assert (root / "one.txt").read_text() == "new"
    assert (journal.path.parent / "one.txt").read_text() == "one.txt"
    out = capsys.readouterr().out
    assert "the path is taken" in out
    assert "Total failed: 1" in out


def test_undo_reports_lost_and_changed_files(
        root: Path, journal: MoveJournal,
        capsys: pytest.CaptureFixture[str]) -> None:
    store = journal.path.parent
    (store / "one.txt").unlink()
    (store / "deep/er/two.txt").write_text("changed")
    assert undo_moves(str(journal.path)) == 2
    assert list(root.iterdir()) == []
    out = capsys.readouterr().out
    assert "was changed after the move" in out
    assert (store / "deep/er/two.txt").exists()


def test_undo_refuses_a_folder(journal: MoveJournal,
                               capsys: pytest.CaptureFixture[str]) -> None:
    moved = journal.path.parent / "one.txt"
    moved.unlink()
    moved.mkdir()
    assert undo_moves(str(journal.path)) == 1
    assert "is not a regular file" in capsys.readouterr().out


def test_record_cut_short_is_ignored(
        root: Path, journal: MoveJournal) -> None:
    with open(journal.path, "a") as f:
        f.write('{"type": "move", "sou')
    assert undo_moves(str(journal.path)) == 0
    assert (root / "one.txt").exists()


@pytest.mark.parametrize(
    "line",
    ["garbage", "[]", "{}",
     json.dumps({"source": "../out", "destination": "one.txt",
                 "kept": "", "size": 7}),
     json.dumps({"source": "/out", "destination": "one.txt",
                 "kept": "", "size": 7}),
     json.dumps({"source": "out", "destination": "../root/x",
                 "kept": "", "size": 7})])
def test_damaged_record_is_reported(
        root: Path, journal: MoveJournal, line: str,
        capsys: pytest.CaptureFixture[str]) -> None:
    with open(journal.path, "a") as f:
        f.write(line + "\n")
    assert undo_moves(str(journal.path)) == 1
    # The other files are restored anyway
    assert (root / "one.txt").exists()
    assert "Line 4 of the journal is damaged" in capsys.readouterr().out
