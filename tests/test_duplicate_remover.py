# Copyright (c) 2025 Vitalii Shkibtan
# Licensed under the MIT License.
# See LICENSE file in the project root for full license text.

import os
import random
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from duplicate_finder import file_ops
from duplicate_finder.duplicate_finder import DuplicateFinder
from duplicate_finder.duplicate_finder_config import DuplicateFinderConfig
from duplicate_finder.duplicate_remover import DuplicateRemover
from duplicate_finder.move_journal import (JOURNAL_PREFIX, JournalError,
                                           MoveJournal, undo_moves)

Tree = dict[str, bytes]


@pytest.fixture
def root(tmp_path: Path) -> Path:
    folder = tmp_path.resolve() / "root"
    folder.mkdir()
    return folder


@pytest.fixture
def store(root: Path) -> Path:
    return root.parent / "store"


def write_tree(folder: Path, tree: Tree) -> None:
    for name, content in tree.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)


def read_tree(folder: Path) -> Tree:
    # The journal is checked on its own
    return {path.relative_to(folder).as_posix(): path.read_bytes()
            for path in folder.rglob("*")
            if path.is_file() and not path.name.startswith(JOURNAL_PREFIX)}


def journals(folder: Path) -> list[Path]:
    return sorted(folder.glob(f"{JOURNAL_PREFIX}*"))


def move(root: Path, store: Path, dry_run: bool = False,
         report: str | None = None, answer: str = "y") -> DuplicateFinder:
    finder = DuplicateFinder()
    with patch("builtins.input", return_value=answer):
        finder.run(DuplicateFinderConfig(
            scan_folder_path=str(root), move_to_folder=str(store),
            dry_run=dry_run, delete_report_file_path=report))
    return finder


def test_move_keeps_relative_paths(
        root: Path, store: Path,
        capsys: pytest.CaptureFixture[str]) -> None:
    write_tree(root, {"a/1.jpg": b"one", "b/c/1.jpg": b"one", "2.jpg": b"2"})
    assert move(root, store).failed_count == 0
    assert read_tree(root) == {"a/1.jpg": b"one", "2.jpg": b"2"}
    assert read_tree(store) == {"b/c/1.jpg": b"one"}
    out = capsys.readouterr().out
    assert "Total moved: 1" in out
    assert "Total moved size (3 B)" in out
    assert f"Journal: {journals(store)[0]}" in out


def test_move_asks_first(root: Path, store: Path,
                         capsys: pytest.CaptureFixture[str]) -> None:
    write_tree(root, {"a": b"same", "b": b"same"})
    move(root, store, answer="n")
    assert read_tree(root) == {"a": b"same", "b": b"same"}
    assert not store.exists()
    assert "Move cancelled." in capsys.readouterr().out


def test_no_answer_cancels(root: Path,
                           capsys: pytest.CaptureFixture[str]) -> None:
    write_tree(root, {"a": b"same", "b": b"same"})
    with patch("builtins.input", side_effect=EOFError):
        DuplicateFinder().run(DuplicateFinderConfig(
            scan_folder_path=str(root), delete_duplicates=True))
    assert read_tree(root) == {"a": b"same", "b": b"same"}
    assert "Deletion cancelled." in capsys.readouterr().out


def test_move_dry_run_touches_nothing(
        root: Path, store: Path,
        capsys: pytest.CaptureFixture[str]) -> None:
    write_tree(root, {"a": b"same", "b.txt": b"same"})
    write_tree(store, {"b.txt": b"other"})
    move(root, store, dry_run=True)
    assert read_tree(root) == {"a": b"same", "b.txt": b"same"}
    assert read_tree(store) == {"b.txt": b"other"}
    assert not journals(store)
    out = capsys.readouterr().out
    assert (f"[would move] {root / 'b.txt'} -> {store / 'b (1).txt'}"
            in out)
    assert "Total possible moves: 1" in out


def test_move_never_overwrites(root: Path, store: Path) -> None:
    write_tree(root, {"a": b"same", "b.txt": b"same"})
    write_tree(store, {"b.txt": b"other"})
    move(root, store)
    assert read_tree(store) == {"b.txt": b"other", "b (1).txt": b"same"}
    assert undo_moves(str(journals(store)[0])) == 0
    assert read_tree(root) == {"a": b"same", "b.txt": b"same"}
    assert read_tree(store) == {"b.txt": b"other"}


def test_store_inside_scanned_folder(
        root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write_tree(root, {"a": b"same", "b": b"same"})
    store = root / "0-dupes"
    move(root, store)
    assert read_tree(root) == {"a": b"same", "0-dupes/b": b"same"}

    # Neither the next move nor an ordinary scan looks into the store
    assert move(root, store).duplicates == []
    finder = DuplicateFinder()
    config = DuplicateFinderConfig(scan_folder_path=str(root))
    assert finder.run(config) == []
    assert "Skipping folder with moved duplicates" in capsys.readouterr().out

    # But it can be scanned on purpose
    write_tree(store, {"c": b"same"})
    config = DuplicateFinderConfig(scan_folder_path=str(store))
    assert len(finder.run(config)) == 1


def test_first_move_does_not_scan_the_store(root: Path) -> None:
    # There is no journal yet that would mark the folder
    tree = {"a": b"same", "0-dupes/mine": b"same"}
    write_tree(root, tree)
    assert move(root, root / "0-dupes").duplicates == []
    assert read_tree(root) == tree


def test_changed_file_is_not_removed(root: Path) -> None:
    write_tree(root, {"a": b"same", "b": b"diff"})
    remover = DuplicateRemover(str(root))
    remover.remove(str(root / "b"), str(root / "a"))
    assert read_tree(root) == {"a": b"same", "b": b"diff"}
    assert remover.done_count == 0
    assert remover.failed_count == 1
    assert "no longer identical" in remover.report_lines[0]


def test_nothing_is_removed_without_the_kept_file(
        root: Path, store: Path) -> None:
    write_tree(root, {"b": b"same"})
    for move_to in (None, str(store)):
        remover = DuplicateRemover(str(root), move_to=move_to)
        remover.remove(str(root / "b"), str(root / "a"))
        assert remover.failed_count == 1
    assert read_tree(root) == {"b": b"same"}


def test_failed_deletion_is_not_counted(
        root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write_tree(root, {"a": b"same", "b": b"same"})
    remover = DuplicateRemover(str(root))
    with patch("os.unlink", side_effect=PermissionError("denied")):
        remover.remove(str(root / "b"), str(root / "a"))
    remover.print_summary()
    out = capsys.readouterr().out
    assert "Total deleted: 0" in out
    assert "Total freed (0 B)" in out
    assert "Total failed: 1" in out


def test_hard_link_to_kept_file_is_skipped(root: Path) -> None:
    write_tree(root, {"a": b"same", "c": b"same"})
    os.link(root / "a", root / "b")
    finder = DuplicateFinder()
    with patch("builtins.input", return_value="y"):
        finder.run(DuplicateFinderConfig(scan_folder_path=str(root),
                                         delete_duplicates=True))
    assert sorted(read_tree(root)) == ["a", "b"]
    assert finder.failed_count == 0


@pytest.mark.parametrize("dry_run", [False, True])
@pytest.mark.parametrize("moving", [False, True])
def test_size_of_hard_links_is_counted_once(
        root: Path, store: Path, dry_run: bool, moving: bool) -> None:
    write_tree(root, {"a": b"same", "b": b"same"})
    os.link(root / "b", root / "c")
    remover = DuplicateRemover(str(root), dry_run=dry_run,
                               move_to=str(store) if moving else None)
    remover.remove(str(root / "b"), str(root / "a"))
    assert remover.total_size == (4 if moving else 0)
    remover.remove(str(root / "c"), str(root / "a"))
    assert remover.total_size == 4


def test_nothing_moves_without_a_journal(root: Path, store: Path) -> None:
    tree = {"a": b"same", "b": b"same", "c": b"same"}
    write_tree(root, tree)
    with patch.object(MoveJournal, "add", side_effect=JournalError("full")):
        with pytest.raises(JournalError):
            move(root, store)
    assert read_tree(root) == tree
    assert read_tree(store) == {}


def test_interrupted_move_can_be_undone(root: Path, store: Path) -> None:
    tree = {name: b"same" for name in "abcde"}
    write_tree(root, tree)
    report = root.parent / "report.txt"
    real_move = file_ops.move_into

    def move_into(source: Path, reserved: Path) -> None:
        if source.name == "d":
            raise KeyboardInterrupt
        real_move(source, reserved)

    with patch.object(file_ops, "move_into", move_into):
        with pytest.raises(KeyboardInterrupt):
            move(root, store, report=str(report))
    assert sorted(read_tree(root)) == ["a", "d", "e"]
    assert report.read_text(encoding="utf-8").count("Moved: ") == 2

    # The placeholder of "d" is what a killed process leaves behind
    assert read_tree(store) == {"b": b"same", "c": b"same", "d": b""}
    assert undo_moves(str(journals(store)[0])) == 0
    assert read_tree(root) == tree


def test_empty_file_is_not_taken_for_a_placeholder(
        root: Path, store: Path) -> None:
    write_tree(root, {"a": b"", "b": b""})
    move(root, store)
    (root / "b").write_bytes(b"new")
    assert undo_moves(str(journals(store)[0])) == 1
    assert read_tree(root) == {"a": b"", "b": b"new"}
    assert read_tree(store) == {"b": b""}


def test_move_report(root: Path, store: Path) -> None:
    write_tree(root, {"a": b"same", "b": b"same"})
    report = root.parent / "report.txt"
    move(root, store, report=str(report))
    text = report.read_text(encoding="utf-8")
    assert text.startswith("Duplicate File Move Report\n")
    assert f"Moved: {root / 'b'} -> {store / 'b'}\n" in text


def test_report_failure(root: Path,
                        capsys: pytest.CaptureFixture[str]) -> None:
    DuplicateRemover(str(root)).save_report(str(root), "Report")
    assert "Failed to save report" in capsys.readouterr().out


def interactive(root: Path, answers: list[str | type[BaseException]],
                store: Path | None = None, dry_run: bool = False,
                report: str | None = None) -> None:
    with patch("builtins.input", side_effect=answers):
        DuplicateFinder().run(DuplicateFinderConfig(
            scan_folder_path=str(root), interactive_mode=True,
            move_to_folder=str(store) if store else None,
            dry_run=dry_run, delete_report_file_path=report))


def test_interactive_deletion(root: Path) -> None:
    write_tree(root, {"a": b"1", "b": b"1", "c": b"1",
                      "d": b"22", "e": b"22"})
    report = root.parent / "report.txt"
    interactive(root, ["x", "0", "4", "\u00b2", "2", ""],
                report=str(report))
    assert sorted(read_tree(root)) == ["b", "d", "e"]
    text = report.read_text(encoding="utf-8")
    assert text.startswith("Interactive Deletion Report\n")
    assert "Group 2 skipped" in text


def test_interactive_dry_run_deletes_nothing(
        root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write_tree(root, {"a": b"same", "b": b"same"})
    interactive(root, ["2"], dry_run=True)
    assert sorted(read_tree(root)) == ["a", "b"]
    assert f"[would delete] {root / 'a'}" in capsys.readouterr().out


def test_interactive_move(root: Path, store: Path) -> None:
    write_tree(root, {"a": b"same", "b": b"same"})
    interactive(root, ["2"], store=store)
    assert sorted(read_tree(root)) == ["b"]
    assert sorted(read_tree(store)) == ["a"]


def test_interactive_without_answers_removes_nothing(root: Path) -> None:
    write_tree(root, {"a": b"1", "b": b"1", "c": b"22", "d": b"22"})
    interactive(root, [EOFError, EOFError])
    assert sorted(read_tree(root)) == ["a", "b", "c", "d"]


@pytest.mark.skipif(sys.platform != "linux",
                    reason="needs a file system that takes any bytes")
def test_undecodable_names(root: Path, store: Path) -> None:
    name = os.fsdecode("\u0444\u043e\u0442\u043e.jpg".encode("cp1251"))
    write_tree(root, {"a": b"same", name: b"same"})
    report = root.parent / "report.txt"
    move(root, store, report=str(report))
    assert sorted(read_tree(store)) == [name]
    assert os.fsencode(name) in report.read_bytes()
    assert undo_moves(str(journals(store)[0])) == 0
    assert sorted(read_tree(root)) == sorted(["a", name])


@pytest.mark.parametrize("seed", range(25))
def test_random_tree(root: Path, store: Path, seed: int) -> None:
    rnd = random.Random(seed)
    contents = [rnd.randbytes(rnd.randrange(5)) for _ in range(6)]
    tree = {
        "/".join([*rnd.choices(["x", "y", "z"], k=rnd.randrange(3)),
                  f"{number}.bin"]): rnd.choice(contents)
        for number in range(40)
    }
    write_tree(root, tree)
    stranger = {"x/1.bin": b"stranger", "2.bin": b"stranger"}
    write_tree(store, stranger)

    assert move(root, store).failed_count == 0
    left, moved = read_tree(root), read_tree(store)
    # One copy of every content stays under its own name
    assert left.items() <= tree.items()
    assert sorted(left.values()) == sorted(set(tree.values()))
    # Nothing is lost and nothing is overwritten
    assert stranger.items() <= moved.items()
    assert (sorted([*left.values(), *moved.values()])
            == sorted([*tree.values(), *stranger.values()]))

    assert undo_moves(str(journals(store)[0])) == 0
    assert read_tree(root) == tree
    assert read_tree(store) == stranger
