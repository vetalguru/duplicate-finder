# Changelog

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and the project follows [Semantic Versioning](https://semver.org/).

## [1.8.0] - 2026-12-24

### Added

- `--move-to FOLDER` moves duplicates to another folder instead of deleting
  them. Relative paths are preserved and existing files are never overwritten.
  Between file systems a file is copied, the copy is compared with the
  original, and only then the original is removed.
- `--undo JOURNAL` puts the moved files back. The journal is written to the
  destination folder before each move, so an interrupted run can be undone too.
- Folders with moved duplicates are skipped by later scans.
- Right before a file is deleted or moved, it is compared byte by byte with
  the file that stays. If either has changed or is gone, nothing is removed.

### Fixed

- **`--interactive --dry-run` deleted files.** Now it only shows what would be
  deleted.
- `--verify-content` put files that it found different back into one group of
  duplicates.
- Hard links to the kept file were deleted, although that frees no space.
- `--exclude "temp/*"` and similar patterns from the documentation matched
  nothing, so the files were not excluded.
- Sizes like `100K` or `5M` from the documentation were rejected.
- `--max-size 0` was ignored.
- Files that could not be deleted were counted as deleted.
- File names that can't be shown in the terminal or are not valid UTF-8
  stopped the program.
- Unreadable folders were skipped without a message.
- `requirements-dev.txt` referred to a missing file.

### Changed

- The exit code is 1 if some files could not be deleted, moved or restored,
  2 for wrong arguments and 130 after Ctrl+C.
- Wrong arguments give a short message instead of a traceback.
- Groups are listed in a stable order.
- Without an answer to a question, for example with a closed input, nothing
  is deleted or moved.

## [1.7.0] - 2025-08-12

- Short options for the command line arguments.

[1.8.0]: https://github.com/vetalguru/duplicate-finder/compare/v1.7.0-release...v1.8.0-release
[1.7.0]: https://github.com/vetalguru/duplicate-finder/releases/tag/v1.7.0-release
