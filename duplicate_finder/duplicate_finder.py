# Copyright (c) 2025 Vitalii Shkibtan
# Licensed under the MIT License.
# See LICENSE file in the project root for full license text.

import contextlib
import fnmatch
import os
import stat
import sys
from collections import defaultdict
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from threading import Lock

from duplicate_finder import utils
from duplicate_finder.duplicate_finder_config import DuplicateFinderConfig
from duplicate_finder.duplicate_remover import DuplicateRemover
from duplicate_finder.move_journal import JOURNAL_PREFIX


class DuplicateFinder:
    def __init__(self) -> None:
        # Internal state for storing results
        self.duplicates: list[list[str]] = []
        # Number of files that could not be deleted or moved
        self.failed_count = 0

    def run(
        self,
        config: DuplicateFinderConfig
    ) -> list[list[str]]:
        # Clear internal state before running
        self._clear_results()

        self.cfg = config

        # Stage 1: Scan the folder and find duplicates
        print(f"Scanning folder: {self.cfg.scan_folder_path}")
        files_by_size = self._get_files_list(
            folder_path=self.cfg.scan_folder_path,
            include_patterns=self.cfg.include_patterns,
            exclude_patterns=self.cfg.exclude_patterns,
            min_size=self.cfg.min_file_size,
            max_size=self.cfg.max_file_size,
            skip_folder=self.cfg.move_to_folder)
        if not files_by_size:
            print("No files found or all files are excluded.")
            return self.duplicates

        # Remove single files from the list, as they cannot be duplicates
        grouped_files = self._remove_single_files_from_file_list(
            files_list=files_by_size)
        files_by_size.clear()
        if not grouped_files:
            print("No potential duplicates found after filtering by size.")
            return self.duplicates

        # Stage 2: Hash files that have the same size
        files_by_hash = self._group_files_by_hash(
            files_by_size=grouped_files,
            max_workers=self.cfg.threads_count)
        grouped_files.clear()
        if not files_by_hash:
            print("No potential duplicates found after hashing.")
            return self.duplicates

        # Stage 3: Sort duplicates and print them
        # Verify duplicates by comparing file contents
        if self.cfg.verify_content:
            files_by_hash = (
                self._verify_content(files_by_hash))

        # Group files into duplicate groups
        self.duplicates = (
            self._group_duplicates(
                files_by_hash,
                sort_by_group=self.cfg.sort_by_group_size,
                sort_by_size=self.cfg.sort_by_file_size))
        # Clear file groups to free memory
        files_by_hash.clear()  # Free space

        if not self.duplicates:
            return self.duplicates

        # Print found duplicates to console
        self._print_duplicates(self.duplicates)

        # Save duplicates to output report if requested
        if self.cfg.output_file_path:
            self._save_report_to_file(
                self.duplicates, self.cfg.output_file_path)

        # Stage 4: Delete or move duplicates if requested
        if self.cfg.interactive_mode:
            self._remove_duplicates(self._select_interactively)
        elif self.cfg.delete_duplicates or self.cfg.move_to_folder:
            if self.cfg.dry_run or self._confirm():
                self._remove_duplicates(self._select_all)
            elif self.cfg.move_to_folder:
                print("Move cancelled.")
            else:
                print("Deletion cancelled.")

        return self.duplicates

    def _clear_results(self) -> None:
        # Clear all previous results
        self.duplicates.clear()
        self.failed_count = 0

    @staticmethod
    def _get_files_list(
        folder_path: str,
        include_patterns: list[str] | None = None,
        exclude_patterns: list[str] | None = None,
        min_size: int | None = None,
        max_size: int | None = None,
        skip_folder: str | None = None
    ) -> dict[int, list[str]]:
        # Group all files by their size
        input_path = Path(folder_path).expanduser().resolve()
        if not input_path.is_dir():
            print(f"ERROR: Path '{input_path}'"
                  f" is not a folder or doesn't exist")
            return {}

        print("Filtering files...")
        files = defaultdict(list)
        processed = 0
        selected = 0

        def report_error(e: OSError) -> None:
            print(f"\nATTENTION: Skipping {e.filename} due to"
                  f" access error: {e}")

        # Links to folders are not followed
        for folder, subfolders, names in os.walk(input_path,
                                                 onerror=report_error):
            if Path(folder) != input_path and (
                folder == skip_folder
                or any(name.startswith(JOURNAL_PREFIX) for name in names)
            ):
                print(f"\nSkipping folder with moved duplicates: {folder}")
                subfolders.clear()
                continue

            for name in names:
                p = Path(folder, name)
                try:
                    info = p.lstat()
                except OSError as e:
                    report_error(e)
                    continue
                if not stat.S_ISREG(info.st_mode):
                    continue

                processed += 1
                print(f"\r[Size Scan] Progress [{processed}]", end="")

                size = info.st_size
                if min_size is not None and size < min_size:
                    continue
                if max_size is not None and size > max_size:
                    continue

                if include_patterns and not DuplicateFinder._matches(
                        p, input_path, include_patterns):
                    continue
                if exclude_patterns and DuplicateFinder._matches(
                        p, input_path, exclude_patterns):
                    continue

                files[size].append(str(p))
                selected += 1

        print(f"\nScanning finished. Selected {selected}"
              f" files from {processed}.")
        print(f"Found {len(files)} unique file sizes.")
        return files

    @staticmethod
    def _matches(path: Path, root: Path, patterns: list[str]) -> bool:
        # A pattern can match the full path. Besides, 'temp/*' and
        # 'notes.txt' match at any depth of the scanned folder, but not
        # in the path to the folder itself.
        full = path.as_posix()
        inner = f"/{path.relative_to(root).as_posix()}"
        return any(
            fnmatch.fnmatch(full, pattern)
            or fnmatch.fnmatch(inner, f"*/{pattern}")
            for pattern in patterns
        )

    @staticmethod
    def _remove_single_files_from_file_list(
        files_list: dict[int, list[str]],
    ) -> dict[int, list[str]]:
        # Filter files by size to find potential duplicates
        if not files_list:
            print("No files found, skipping duplicate search.")
            return {}

        result = {}
        print("Grouping files by size...")
        for i, (size, files) in enumerate(files_list.items(), 1):
            if len(files) > 1:
                result[size] = files
            print(f"\r[Grouping] Progress [{i}/{len(files_list)}]",
                  end="",
                  file=sys.stdout,
                  flush=True)
        print()
        print(f"Found {len(result)} potential duplicate groups ")
        return result

    @staticmethod
    def _group_files_by_hash(files_by_size: dict[int, list[str]],
                             max_workers: int = 8
                             ) -> dict[str, list[str]]:
        if not files_by_size:
            print("No files to hash, skipping hashing step.")
            return {}

        # Calculate hash for files that have the same size
        print("Hashing potential duplicates...")

        files_to_hash = [
            path for files in files_by_size.values() for path in files
        ]
        total = len(files_to_hash)

        files_by_hash = defaultdict(list)
        lock = Lock()

        def hash_worker(path: str) -> tuple[str, str]:
            return path, utils.calc_file_sha256(path)

        # Parallel hashing by using threads
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_to_path = {
                executor.submit(hash_worker,
                                path): path for path in files_to_hash
            }
            for i, future in enumerate(as_completed(future_to_path), 1):
                print(f"\r[Hashing] Progress [{i}/{total}]",
                      end="",
                      file=sys.stdout,
                      flush=True)
                try:
                    path, file_hash = future.result()
                    with lock:
                        files_by_hash[file_hash].append(path)
                except Exception as e:
                    print(f"\nERROR: Failed to hash"
                          f" {future_to_path[future]}: {e}")
        print()
        return files_by_hash

    @staticmethod
    def _group_duplicates(files: dict[str, list[str]],
                          sort_by_group: bool = False,
                          sort_by_size: bool = False
                          ) -> list[list[str]]:
        groups = [
            sorted(group) for group
            in files.values()
            if DuplicateFinder._has_different_files(group)
        ]
        # Hashing finishes in random order, the output should not
        groups.sort()
        if sort_by_group:
            groups.sort(key=len, reverse=True)
        elif sort_by_size:
            groups.sort(key=DuplicateFinder._group_file_size, reverse=True)
        return groups

    @staticmethod
    def _has_different_files(group: list[str]) -> bool:
        # Hard links are names of one file, removing them frees nothing
        inodes = set()
        for path in group:
            try:
                info = os.lstat(path)
            except OSError as e:
                print(f"ATTENTION: Skipping {path} due to access error: {e}")
                continue
            inodes.add((info.st_dev, info.st_ino))
        return len(inodes) > 1

    @staticmethod
    def _group_file_size(group: list[str]) -> int:
        # Any file can disappear after the scan, but the sizes are equal
        for path in group:
            with contextlib.suppress(OSError):
                return os.lstat(path).st_size
        return 0

    @staticmethod
    def _print_duplicates(duplicates: list[list[str]]) -> None:
        # Print found duplicates in grouped format
        if not duplicates:
            print("No duplicates found.")
            return

        total_groups = len(duplicates)

        print("\nDuplicate files:")
        for idx, group in enumerate(duplicates, start=1):
            size = DuplicateFinder._group_file_size(group)
            print(
                f"\nGroup {idx}/{total_groups} ({len(group)}"
                f" file(s), size: {utils.int_file_size_to_str(size)}):"
            )
            for path in group:
                print(f"  - {path}")

    @staticmethod
    def _save_report_to_file(duplicates: list[list[str]],
                             output_report_path: str
                             ) -> None:
        # Save duplicate report to a specified file
        total_groups = len(duplicates)
        try:
            # surrogateescape writes undecodable file names as they are
            with open(output_report_path, "w", encoding="utf-8",
                      errors="surrogateescape") as f:
                f.write("Duplicate files:\n")
                for idx, group in enumerate(duplicates, 1):
                    size = DuplicateFinder._group_file_size(group)
                    f.write(
                        f"\nGroup {idx}/{total_groups} ({len(group)}"
                        f" file(s), size: {size} bytes):\n"
                    )
                    for path in group:
                        f.write(f"  - {path}\n")
            print(f"\nSaved results to: {output_report_path}")
        except Exception as e:
            print(f"\nERROR: Failed to save to file {output_report_path}: {e}")

    def _confirm(self) -> bool:
        count = sum(len(group) - 1 for group in self.duplicates)
        action = "delete duplicate files"
        if self.cfg.move_to_folder:
            action = (f"move {count} duplicate file(s)"
                      f" to {self.cfg.move_to_folder}")
        return (self._ask(f"\nAre you sure you want to {action}? (y/[n]): ")
                .lower() == "y")

    @staticmethod
    def _ask(question: str) -> str:
        # Without an answer (closed or empty stdin) nothing is removed
        try:
            return input(question).strip()
        except EOFError:
            print()
            return ""

    def _remove_duplicates(
        self,
        select: Callable[[DuplicateRemover], Iterator[tuple[str, str]]]
    ) -> None:
        # Delete or move the selected files, always save the report
        remover = DuplicateRemover(
            scan_root=self.cfg.scan_folder_path,
            move_to=self.cfg.move_to_folder,
            dry_run=self.cfg.dry_run)
        moving = self.cfg.move_to_folder is not None
        if self.cfg.dry_run:
            print("\n[DRY RUN]")
        elif not self.cfg.interactive_mode:
            print(f"\n{'Moving' if moving else 'Deleting'}"
                  f" duplicate files...")

        try:
            for path, kept in select(remover):
                remover.remove(path, kept)
        finally:
            self.failed_count = remover.failed_count
            remover.print_summary()
            if self.cfg.delete_report_file_path:
                kind = ("Interactive" if self.cfg.interactive_mode
                        else "Duplicate File")
                remover.save_report(
                    self.cfg.delete_report_file_path,
                    f"{kind} {'Move' if moving else 'Deletion'} Report")

    def _select_all(
        self, _: DuplicateRemover
    ) -> Iterator[tuple[str, str]]:
        # Keep just the first file in each group
        for group in self.duplicates:
            for path in group[1:]:
                yield path, group[0]

    def _select_interactively(
        self, remover: DuplicateRemover
    ) -> Iterator[tuple[str, str]]:
        # Prompt user to choose which file to keep in each group
        print("\nInteractive duplicate cleanup started.")
        total_groups = len(self.duplicates)
        for idx, group in enumerate(self.duplicates, start=1):
            print(f"\nGroup {idx}/{total_groups} ({len(group)} files):")
            for i, path in enumerate(group, start=1):
                print(f"  [{i}] {path}")
            kept = self._ask_file_to_keep(group)
            if kept is None:
                print("Skipped.")
                remover.report_lines.append(f"Group {idx} skipped: {group}")
                continue
            for path in group:
                if path != kept:
                    yield path, kept

    @staticmethod
    def _ask_file_to_keep(group: list[str]) -> str | None:
        while True:
            choice = DuplicateFinder._ask(
                f"Select the file to KEEP [1-{len(group)}],"
                f" or press Enter to skip this group: ")
            if not choice:
                return None
            if choice.isdecimal() and 1 <= int(choice) <= len(group):
                return group[int(choice) - 1]
            print("Invalid input. Please enter a number from the list.")

    @staticmethod
    def _verify_content(file_groups: dict[str, list[str]]
                        ) -> dict[str, list[str]]:
        verified: dict[str, list[str]] = {}
        total_comparisons = sum(
            len(group) * (len(group) - 1) // 2
            for group in file_groups.values()
            if len(group) > 1
        )

        print("Verifying content of potential duplicates...")

        completed = 0
        for file_hash, group in file_groups.items():
            if len(group) < 2:
                continue
            # Files with different content must not share a group, even if
            # their hashes are equal, so each subgroup gets its own key
            while group:
                ref, *group = group
                same = [ref]
                remaining = []
                for other in group:
                    try:
                        if utils.files_are_identical(ref, other):
                            same.append(other)
                        else:
                            remaining.append(other)
                    except Exception as e:
                        print(f"\nERROR: Failed to compare {ref}"
                              f" and {other}: {e}")
                        remaining.append(other)
                    completed += 1
                    print(f"\r[Verification]"
                          f" Progress [{completed}/{total_comparisons}]",
                          end="")
                verified[f"{file_hash}:{len(verified)}"] = same
                group = remaining
        print()
        return verified
