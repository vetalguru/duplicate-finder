# Copyright (c) 2025 Vitalii Shkibtan
# Licensed under the MIT License.
# See LICENSE file in the project root for full license text.

import os
from pathlib import Path

from duplicate_finder import file_ops, utils
from duplicate_finder.move_journal import MoveJournal, MoveRecord


class DuplicateRemover:
    """
    Deletes duplicates or moves them to another folder.

    Every file is compared with the file that stays right before it is
    touched. With dry_run nothing on the disk changes, except the report
    if one is requested.
    """

    def __init__(self,
                 scan_root: str,
                 move_to: str | None = None,
                 dry_run: bool = False) -> None:
        self._scan_root = Path(scan_root)
        self._move_to = Path(move_to) if move_to else None
        self._dry_run = dry_run
        self._journal: MoveJournal | None = None
        # How many names of each inode are already processed
        self._links_done: dict[tuple[int, int], int] = {}
        self.report_lines: list[str] = []
        self.done_count = 0
        self.failed_count = 0
        self.total_size = 0

    def remove(self, path: str, kept: str) -> None:
        """Delete or move the path, a duplicate of the kept file."""
        action = "delete" if self._move_to is None else "move"
        try:
            info = os.lstat(path)
            if os.path.samefile(path, kept):
                # The same file under two names takes no extra space
                self._log(f"Skipped: {path} (hard link to {kept})")
                return
            if self._dry_run:
                self._preview(path)
            else:
                if not file_ops.is_true_duplicate(path, kept):
                    raise OSError(f"no longer identical to {kept}")
                self._apply(path, kept, info.st_size)
        except OSError as e:
            print(f"ERROR: Failed to {action} {path}: {e}")
            self.report_lines.append(f"FAILED: {path} ({e})")
            self.failed_count += 1
            return
        self.done_count += 1
        self._count_size(info)

    def print_summary(self) -> None:
        if self._move_to is None:
            done, size = (("possible deletions", "possible freed")
                          if self._dry_run else ("deleted", "freed"))
        else:
            done, size = (("possible moves", "possible moved size")
                          if self._dry_run else ("moved", "moved size"))
        print(f"\nTotal {done}: {self.done_count}")
        print(f"Total {size}"
              f" ({utils.int_file_size_to_str(self.total_size)})")
        if self.failed_count:
            print(f"Total failed: {self.failed_count}")
        if self._journal:
            print(f"Journal: {self._journal.path}\n"
                  f"To put the files back, run duplicate-finder"
                  f" with --undo and this journal.")

    def save_report(self, report_path: str, title: str) -> None:
        try:
            # surrogateescape writes undecodable file names as they are
            with open(report_path, "w", encoding="utf-8",
                      errors="surrogateescape") as f:
                f.write(f"{title}\n" + "=" * 36 + "\n")
                f.writelines(line + "\n" for line in self.report_lines)
            print(f"Report saved to: {report_path}")
        except OSError as e:
            print(f"ERROR: Failed to save report: {e}")

    def _preview(self, path: str) -> None:
        if self._move_to is None:
            self._log(f"[would delete] {path}")
            return
        wanted = self._move_to / self._relative(path)
        target = next(name for name in file_ops.candidate_names(wanted)
                      if not os.path.lexists(name))
        self._log(f"[would move] {path} -> {target}")

    def _apply(self, path: str, kept: str, size: int) -> None:
        if self._move_to is None:
            os.unlink(path)
            self._log(f"Deleted: {path}")
            return
        if self._journal is None:
            self._journal = MoveJournal(self._move_to, self._scan_root)
        target = file_ops.reserve_free_name(
            self._move_to / self._relative(path))
        try:
            self._journal.add(MoveRecord(
                source=self._relative(path).as_posix(),
                destination=target.relative_to(self._move_to).as_posix(),
                kept=kept,
                size=size))
        except BaseException:
            # Nothing is moved yet, this is still the empty placeholder
            target.unlink(missing_ok=True)
            raise
        file_ops.move_into(Path(path), target)
        self._log(f"Moved: {path} -> {target}")

    def _relative(self, path: str) -> Path:
        return Path(path).relative_to(self._scan_root)

    def _count_size(self, info: os.stat_result) -> None:
        # Count a file with several names once: a deletion frees space
        # with the last name, a move takes the content with the first one
        inode = (info.st_dev, info.st_ino)
        done = self._links_done.get(inode, 0) + 1
        self._links_done[inode] = done
        # After each deletion the file has one name less
        names = info.st_nlink if self._dry_run else info.st_nlink + done - 1
        if done == (names if self._move_to is None else 1):
            self.total_size += info.st_size

    def _log(self, line: str) -> None:
        print(line)
        self.report_lines.append(line)
