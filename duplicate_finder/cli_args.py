# Copyright (c) 2025 Vitalii Shkibtan
# Licensed under the MIT License.
# See LICENSE file in the project root for full license text.

import argparse


class ArgumentParserAdapter:
    def __init__(self) -> None:
        # Initialize the argument parser with a description
        self.parser = argparse.ArgumentParser(
            prog="duplicate-finder",
            description="Find duplicate files, then delete them or move them"
                        " to another folder",
            formatter_class=argparse.RawTextHelpFormatter,
        )
        self._add_arguments()

    def _add_arguments(self) -> None:
        self.parser.add_argument(
            "folder_path",
            type=str,
            nargs="?",
            help="Path to folder for searching duplicates."
                 " Mandatory unless --undo is used.",
        )

        # Optional mutually exclusive flags for sorting strategy
        sort_group = self.parser.add_mutually_exclusive_group()
        sort_group.add_argument(
            "--sort-by-group-size", "-g",
            action="store_true",
            help="Optional: Sort duplicate groups by number"
            " of files in group (descending)",
        )
        sort_group.add_argument(
            "--sort-by-file-size", "-s",
            action="store_true",
            help="Optional: Sort duplicate groups by file size (descending)",
        )

        self.parser.add_argument(
            "--output", "-o",
            type=str,
            help="Optional: path to output file (e.g., duplicates.txt)",
        )
        self.parser.add_argument(
            "--exclude", "-e",
            type=str,
            nargs="*",
            default=[],
            help=(
                "Optional: list of exclude patterns (supports wildcards).\n"
                "Use Unix-style glob syntax:\n"
                "  *.log          - exclude all .log files\n"
                "  temp/*         - exclude everything inside any 'temp'"
                " folder\n"
                "  **/.git/**     - exclude everything inside .git folders"
                " (recursive)\n"
                "Patterns are matched against full POSIX-style paths\n"
                "and at any depth inside the scanned folder."
            ),
        )
        self.parser.add_argument(
            "--include", "-i",
            type=str,
            nargs="*",
            default=[],
            help=(
                "Optional: list of include patterns (supports wildcards).\n"
                "Use Unix-style glob syntax:\n"
                "  *.log          - include just .log files\n"
                "  temp/*         - include everything inside any 'temp'"
                " folder\n"
                "  **/.git/**     - include everything inside .git folders"
                " (recursive)\n"
                "Patterns are matched against full POSIX-style paths\n"
                "and at any depth inside the scanned folder."
            ),
        )
        # Optional mutually exclusive ways to handle duplicates
        action_group = self.parser.add_mutually_exclusive_group()
        action_group.add_argument(
            "--delete", "-d",
            action="store_true",
            help="Optional: delete duplicate files (keep first file in group)",
        )
        # No short option: -M would be too easy to confuse with -m
        action_group.add_argument(
            "--move-to",
            type=str,
            metavar="FOLDER",
            help="Optional: move duplicate files to this folder instead of"
            " deleting them\n(keep first file in group). Relative paths are"
            " preserved, existing files\nare never overwritten, and a journal"
            " for --undo is saved in the folder",
        )
        action_group.add_argument(
            "--undo",
            type=str,
            metavar="JOURNAL",
            help="Put the files moved by --move-to back, using the journal"
            " from that folder.\nCan be combined only with --dry-run",
        )
        self.parser.add_argument(
            "--delete-report", "-r",
            type=str,
            help="Optional: path to report file where deleted or moved"
            " file paths will be saved",
        )
        self.parser.add_argument(
            "--dry-run", "-n",
            action="store_true",
            help="Optional: No action. Show a list of files to be deleted,"
            " moved or restored\nwithout touching them",
        )
        self.parser.add_argument(
            "--interactive", "-t",
            action="store_true",
            help=(
                "Optional: interactive mode (talk),"
                " choose the file to keep group by group.\n"
                "The others are deleted, or moved if --move-to is given"
            ),
        )

        self.parser.add_argument(
            "--threads", "-j",
            type=int,
            default=None,
            help="Optional: Number of threads. Dynamically adjusted by default",
        )

        self.parser.add_argument(
            "--min-size", "-m",
            type=str,
            default=None,
            help="Optional: Minimum file size to consider for"
            " duplicate detection (e.g. 100K, 5M, 1G)",
        )

        self.parser.add_argument(
            "--max-size", "-x",
            type=str,
            default=None,
            help="Optional: Maximum file size to consider for"
            " duplicate detection (e.g. 100K, 5M, 1G)",
        )

        self.parser.add_argument(
            "--verify-content", "-v",
            action="store_true",
            help="Optional: Compare files byte by byte in addition to"
            " their sizes and SHA-256\nhashes. Files are always compared"
            " this way right before deleting or moving",
        )

    def parse(self) -> argparse.Namespace:
        # Parse and return the command-line arguments
        args = self.parser.parse_args()
        if args.undo is None and args.folder_path is None:
            self.parser.error("folder_path is required")
        if args.undo is not None and (args.folder_path is not None
                                      or args.interactive):
            self.parser.error("--undo can be combined only with --dry-run")
        return args
