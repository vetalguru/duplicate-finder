# Copyright (c) 2025 Vitalii Shkibtan
# Licensed under the MIT License.
# See LICENSE file in the project root for full license text.

import contextlib
import json
import os
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from duplicate_finder import file_ops

# A folder that holds a file with this prefix is a storage of moved
# duplicates, and later scans skip it
JOURNAL_PREFIX = "duplicate-finder-moves-"
JOURNAL_VERSION = 1


class JournalError(Exception):
    """The journal can't be written or read."""


@dataclass(frozen=True)
class MoveRecord:
    # Path of the file before the move, relative to the scanned folder
    source: str
    # Path of the file after the move, relative to the journal's folder
    destination: str
    # Identical file that was left in place
    kept: str
    size: int


class MoveJournal:
    """
    List of moved files, enough to put every file back.

    The journal is a JSON Lines file: a header, then one record per file.
    Each record reaches the disk before its file is moved, so the journal
    is complete even if the program or the machine stops halfway.
    """

    def __init__(self, folder: Path, scan_root: Path) -> None:
        name = f"{JOURNAL_PREFIX}{datetime.now():%Y%m%d-%H%M%S}.jsonl"
        try:
            self.path = file_ops.reserve_free_name(folder / name)
        except OSError as e:
            raise JournalError(f"Can't create a journal in {folder}: {e}"
                               ) from e
        self._write({"type": "header",
                     "version": JOURNAL_VERSION,
                     "root": str(scan_root)})

    def add(self, record: MoveRecord) -> None:
        self._write({"type": "move", **vars(record)})

    def _write(self, data: dict[str, Any]) -> None:
        try:
            # json escapes undecodable file names, so ASCII is enough
            with open(self.path, "a", encoding="ascii") as f:
                f.write(json.dumps(data) + "\n")
                f.flush()
                os.fsync(f.fileno())
        except OSError as e:
            raise JournalError(f"Can't write to the journal {self.path}: {e}"
                               ) from e


def read_journal(path: Path) -> tuple[Path, list[MoveRecord], int]:
    """
    Read a journal.

    Returns the scanned folder, the records and the number of damaged
    lines.
    """
    try:
        text = path.read_text(encoding="ascii")
        # Text after the last line break is a record cut short by a power
        # failure. Its file was not moved yet.
        lines = text.split("\n")[:-1]
        header = json.loads(lines[0])
        if (header["type"] != "header"
                or header["version"] != JOURNAL_VERSION):
            raise ValueError("unknown format")
        root = Path(header["root"])
    except (OSError, ValueError, LookupError, TypeError) as e:
        raise JournalError(f"Can't read the journal {path}: {e}") from e

    records = []
    broken = 0
    for number, line in enumerate(lines[1:], start=2):
        try:
            records.append(_parse_record(line))
        except (ValueError, LookupError, TypeError) as e:
            print(f"ERROR: Line {number} of the journal is damaged: {e}")
            broken += 1
    return root, records, broken


def _parse_record(line: str) -> MoveRecord:
    data = json.loads(line)
    record = MoveRecord(source=data["source"],
                        destination=data["destination"],
                        kept=data["kept"],
                        size=int(data["size"]))
    for name in (record.source, record.destination):
        path = Path(name)
        if path.anchor or ".." in path.parts:
            raise ValueError(f"path leaves its folder: {name}")
    return record


def undo_moves(journal_path: str, dry_run: bool = False) -> int:
    """
    Put moved files back, newest first.

    Never overwrites anything. It can be repeated: files that are already
    back are left alone. Returns the number of files not restored.
    """
    path = Path(journal_path).resolve()
    root, records, failed = read_journal(path)
    print("[DRY RUN]" if dry_run else "Restoring moved files...")
    restored = 0
    for record in reversed(records):
        source = root / record.source
        moved = path.parent / record.destination
        try:
            if os.path.lexists(source) and _was_not_moved(moved, record.size):
                print(f"Already in place: {source}")
                continue
            _check_restorable(moved, source, record.size)
            if dry_run:
                print(f"[would restore] {moved} -> {source}")
            else:
                file_ops.reserve(source)
                file_ops.move_into(moved, source)
                _remove_empty_folders(moved.parent, path.parent)
                print(f"Restored: {source}")
            restored += 1
        except OSError as e:
            print(f"ERROR: Failed to restore {source}: {e}")
            failed += 1
    print(f"\nTotal {'possible restores' if dry_run else 'restored'}:"
          f" {restored}")
    if failed:
        print(f"Total failed: {failed}")
    return failed


def _was_not_moved(moved: Path, size: int) -> bool:
    if not os.path.lexists(moved):
        return True
    # An empty placeholder is left if the program was killed while moving
    return size > 0 and moved.lstat().st_size == 0


def _check_restorable(moved: Path, source: Path, size: int) -> None:
    if os.path.lexists(source):
        raise OSError(f"the path is taken; the moved file stays at {moved}")
    if not file_ops.is_regular_file(str(moved)):
        raise OSError(f"{moved} is not a regular file")
    if moved.stat().st_size != size:
        raise OSError(f"{moved} was changed after the move")


def _parents_below(folder: Path, base: Path) -> Iterator[Path]:
    while folder != base:
        yield folder
        folder = folder.parent


def _remove_empty_folders(folder: Path, base: Path) -> None:
    # rmdir refuses to remove a folder that still holds something
    with contextlib.suppress(OSError):
        for parent in _parents_below(folder, base):
            parent.rmdir()
