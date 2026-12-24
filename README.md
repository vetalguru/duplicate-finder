<p align="center">
  <img src="assets/duplicate-finder_t.png" alt="Duplicate Finder Logo" width="200">
</p>

# Duplicate Finder

A **command-line tool** to efficiently find duplicate files in a given folder and delete them or move them to another one.
Supports **interactive selection**, **undo** of moves, exclusion patterns, and multi-threaded hashing for fast processing.

## 🚀 Features

- **Fast duplicate detection** using file size and SHA256 hashing
- **Safe move** of duplicates to another folder, with a journal to put them back
- **Check before removal**: a file is compared byte by byte with the kept one right before it is deleted or moved
- **Interactive mode** for manual file selection
- **Dry-run mode** to preview deletions and moves without modifying files
- **Exclusion patterns** to ignore specific files or folders
- **Multi-threaded hashing** for improved performance

## 🔧 Installation

Clone the repository:

```bash
git clone https://github.com/vetalguru/duplicate-finder.git
cd duplicate-finder
```

Run without installation:

```bash
python -m duplicate_finder --help
```

Or install as a package:

```bash
pip install .
```

This gives the `find-dupes` command, the same as `python -m duplicate_finder`.
Python 3.10 or newer is required, there are no other dependencies.

## 📌 Usage

### Basic duplicate search:

```bash
python -m duplicate_finder "C:/Users/John/Documents"
```

### Move duplicates to another folder (with confirmation):

```bash
python -m duplicate_finder "C:/Users/John/Documents" --move-to "D:/Duplicates" --dry-run
python -m duplicate_finder "C:/Users/John/Documents" --move-to "D:/Duplicates"
```

The first command only shows what would be moved. See [Moving duplicates](#-moving-duplicates) for details.

### Put moved files back:

```bash
python -m duplicate_finder --undo "D:/Duplicates/duplicate-finder-moves-20261224-120000.jsonl"
```

### Interactive deletion:

```bash
python -m duplicate_finder "C:/Users/John/Documents" --interactive
```

Add `--move-to` to move the files that you don't keep instead of deleting them.

### Automatic deletion (with confirmation):

```bash
python -m duplicate_finder "C:/Users/John/Documents" --delete
```

### Save deleted file paths to a report:

```bash
python -m duplicate_finder "C:/Users/John/Documents" --delete --delete-report deleted.txt
```

### Dry-run mode (preview deletions):

```bash
python -m duplicate_finder "C:/Users/John/Documents" --delete --dry-run
```

### Save results to a file:

```bash
python -m duplicate_finder "C:/Users/John/Documents" --output duplicates.txt
```

### Include only specific file types:

```bash
python -m duplicate_finder "C:/Users/John/Documents" --include "*.txt" "*.md"
```
### Exclude specific files or folders:

```bash
python -m duplicate_finder "C:/Users/John/Documents" --exclude "*.log" "temp/*"
```

### Skip small files (e.g., less than 100KB) and large ones (e.g., more than 100MB):

```bash
python -m duplicate_finder "C:/Users/John/Documents" --min-size 100K --max-size 100M
```

`K`, `M`, `G` and `T` are powers of 1000, `Ki`, `Mi`, `Gi` and `Ti` are powers of 1024.
All empty files are duplicates of each other, `--min-size 1` leaves them out.

## 📦 Moving duplicates

`--move-to` keeps the first file of each group (by path) and moves the others:

```
Documents/2020/trip/photo.jpg  ->  Duplicates/2020/trip/photo.jpg
```

- **Nothing is overwritten.** If the name is taken, the file becomes `photo (1).jpg`.
- **Moving to another disk is safe.** The file is copied, the copy is compared with the original, and only then the original is removed. If the disk is full or the copy differs, the original stays.
- **The journal** `duplicate-finder-moves-<date>-<time>.jsonl` is saved in the destination folder. Each move is written there before it happens, so `--undo` works even after an interrupted run. The journal and the files must stay in the same folder, but the folder itself can be moved.
- **Undo** never overwrites files either. If a path is taken or a moved file was changed, that file stays where it is, and you see a message.
- **The destination folder** can be inside the scanned one. Folders with a journal are skipped by later scans, unless you scan them directly.

Permissions and modification times are preserved. Hard links to the kept file are left alone, because removing them frees no space.


## ⚙️ CLI Options

| Option                 | Description                                             |
|------------------------|---------------------------------------------------------|
| `folder_path`          | Path to the folder to scan (required without `--undo`)  |
| `--sort-by-group-size` | Sort duplicate groups by number of files                |
| `--sort-by-file-size`  | Sort duplicate groups by file size                      |
| `--output`             | Save duplicate list to a file                           |
| `--include`            | Include files/folders using glob patterns               |
| `--exclude`            | Exclude files/folders using glob patterns               |
| `--delete`             | Delete duplicate files (keeps first file in each group) |
| `--move-to`            | Move duplicate files to a folder instead of deleting    |
| `--undo`               | Put moved files back using the journal of the move      |
| `--delete-report`      | Save deleted or moved file paths to a report            |
| `--dry-run`            | Show what would be done without touching any files      |
| `--interactive`        | Interactive mode: choose the file to keep in each group |
| `--threads`            | Number of threads for hashing (calculated by default)   |
| `--max-size`           | Maximum file size to analyze                            |
| `--min-size`           | Minimum file size to analyze                            |
| `--verify-content`     | Compare files byte by byte in addition to SHA-256       |

Exit codes: `0` success, `1` some files could not be deleted, moved or restored, `2` wrong arguments, `130` interrupted.

## 🛠 Development

Install the development tools:

```bash
pip install -r requirements-dev.txt
```

Run the tests, with coverage if needed:

```bash
pytest
pytest --cov
```

Run the linters:

```bash
flake8 duplicate_finder tests
mypy duplicate_finder tests
isort --check-only .
```

CI runs all of this on Linux, macOS and Windows and requires full line and branch coverage.
See [CHANGELOG](CHANGELOG.md) for the history of changes.

## 📜 License

Licensed under the **MIT License**. See [LICENSE](LICENSE) for details.
