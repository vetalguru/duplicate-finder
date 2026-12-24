# Copyright (c) 2025 Vitalii Shkibtan
# Licensed under the MIT License.
# See LICENSE file in the project root for full license text.

import argparse
import io
import sys

from duplicate_finder.cli_args import ArgumentParserAdapter
from duplicate_finder.duplicate_finder import DuplicateFinder
from duplicate_finder.duplicate_finder_config import DuplicateFinderConfig
from duplicate_finder.move_journal import JournalError, undo_moves


def main() -> int:
    """
    Run the command line tool.

    Returns 0 on success, 1 if some files could not be deleted, moved or
    restored, 2 for wrong arguments and 130 if interrupted.
    """
    # File names can hold characters that the terminal can't show
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(errors="backslashreplace")

    # Parse command-line arguments (folder path, flags, etc.)
    args = ArgumentParserAdapter().parse()
    try:
        return 1 if _run(args) else 0
    except ValueError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    except JournalError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        return 130


def _run(args: argparse.Namespace) -> int:
    # Returns the number of files that could not be processed
    if args.undo is not None:
        return undo_moves(args.undo, dry_run=args.dry_run)

    config = DuplicateFinderConfig(
        scan_folder_path=args.folder_path,
        exclude_patterns=args.exclude,
        include_patterns=args.include,
        max_file_size_str=args.max_size,
        min_file_size_str=args.min_size,
        output_file_path=args.output,
        sort_by_group_size=args.sort_by_group_size,
        sort_by_file_size=args.sort_by_file_size,
        threads_count=args.threads,
        verify_content=args.verify_content,
        delete_duplicates=args.delete,
        move_to_folder=args.move_to,
        delete_report_file_path=args.delete_report,
        interactive_mode=args.interactive,
        dry_run=args.dry_run,
    )

    finder = DuplicateFinder()
    finder.run(config=config)
    return finder.failed_count


# Allow running the script directly
if __name__ == "__main__":
    sys.exit(main())
