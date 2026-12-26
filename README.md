# ScreenshotFinder

**Preview 0.1.0** — [Download the complete source tree (ZIP)](ScreenshotFinder-0.1.0-source.zip). Extract the archive before running the instructions below. The package includes tests and all nested files.


[Русский README](README.ru.md)

Find screenshots you saved months ago by filename or text visible in them. A local desktop application and CLI that index **only a folder you explicitly select**. Filename search is available without OCR. Optional Tesseract runs locally when explicitly enabled. The index is held in memory only, and filenames and text excerpts are shown only for an explicit query. No background scraping, cloud API, telemetry, account or image upload.

## Run

Python 3.10+ and Pillow. Desktop mode uses native Tkinter (typically included with Windows Python; Linux may need Tk separately).

```powershell
python -m pip install -r requirements.txt
python screenshotfinder_gui.py
```

Windows users with working Python file associations can also double-click `ScreenshotFinder.pyw` after installing the requirements. Or `python -m pip install .` exposes `screenshotfinder` and `screenshotfinder-gui`. On Linux/macOS, substitute `python3` if needed.

OCR is optional and not bundled. To search text inside screenshots, install a trusted copy of Tesseract and the desired language data, make it available on PATH, then enable **Local OCR (Tesseract)** and choose a language such as `eng` or `eng+rus`. Filename-only search requires no Tesseract and does not decode image contents. Package installation may require access to a package source; indexing and searches use no network.

## Find a screenshot

1. Choose a real folder. Subfolders are excluded by default; enable **Include subfolders** if wanted. The default 200-image cap can be changed to 1–1,000. Only supported image file extensions are considered; no background discovery.
2. Optionally select OCR. Click **Build index**. Progress shows **counts only**, never file names or OCR text. Cancel stops further work and discards the partial index. An active OCR child is terminated/reaped; a current bounded file operation may finish first.
3. Enter a query and click **Find matches** or press Enter. Search is case-insensitive; all terms must be present somewhere in filename/recognized text. Quote phrases with double quotes, e.g. `"gateway diagnostics"`. No regex or automatic full-index listing. Result limit is 200 in desktop mode; only bounded excerpts from matching OCR text are shown.
4. Select a result for its excerpt; click **Preview selected image** to explicitly open a thumbnail in the app. No external viewer is launched. The original files stay untouched.
5. **Hide results** clears the visible results and preview; **Clear index** drops app references to the index and query. Closing discards the index. The app does not create any persistent plaintext search index. This is not guaranteed secure memory erasure (OS swap, crash dumps, shell history, screenshots and Tesseract behavior are outside the app's control).

## CLI

```powershell
python screenshotfinder.py "C:\Screenshots" --query "invoice"
python screenshotfinder.py "C:\Screenshots" --ocr --language eng+rus --query '"error message"'
python screenshotfinder.py "C:\Screenshots" --recursive --max-files 300 --query "router" --json
```

CLI requires an explicit query unless opening GUI, and only outputs the aggregate stats and matching filenames/excerpts. `--json` writes results to stdout, not to an index file; shell redirection is your choice. Queries on a command line may be retained by terminal/shell history and visible to system diagnostics, so use the GUI for private queries. No full OCR dump or export option.

## Privacy and safety boundaries

- Root directory is explicitly selected; symlinks/junctions/reparse paths are skipped. Recursion is opt-in. Safety limits: 20,000 visited entries, depth 32, at most 1,000 candidate images. OCR caps at 16 MiB per file by default (1–32 configurable), 16 megapixels and 20-second timeout (1–60 configurable). OCR text retained at most 32,000 characters per file / 2,000,000 total.
- Names-only records are not opened for OCR or validated as actual images. OCR can miss text or fail for corrupt files, tiny fonts, language data, photos, interface layout or unusual formats. Such files remain searchable by name if indexed. Animated/multipage and oversized images are skipped for OCR. Aggregate counts indicate skipped tasks, not automatically their identity. A limited index can be incomplete.
- Local Tesseract receives flattened pixels through stdin and returns text through stdout. ScreenshotFinder does not write intermediate images, OCR text, index files or logs, nor invoke a shell. Use a trusted installed OCR engine; update it and Pillow. This is not a malicious-image sandbox.
- Search excerpts may contain nearby sensitive text; do not share results or preview images without review. File names can themselves be sensitive. This app neither redacts screenshots nor solves access-control issues; searches encompass only directories your OS permits you to read. Avoid folders being changed while indexing.
- Explicit file preview checks the indexed path stays in the root and rejects linked/replaced/special/oversized files. Images are never modified. Closing/cancel does not erase original screenshots or copies.

## Synthetic demo and tests

`examples/screenshots` has three generated synthetic screenshots with neutral filenames and fictional example text. No private data. Generate another set with `python examples/generate_demo.py` in a disposable copy.

```sh
python screenshotfinder.py examples/screenshots --query capture-002
python screenshotfinder.py examples/screenshots --ocr --query '"gateway diagnostics"'
python -m unittest discover -s tests -v
```

Expected second query: `capture-001.png`, one OCR result. The real OCR integration test is skipped if optional engine/language data is unavailable. GUI source is compile-checked, but live Tk and Windows runtime still require independent display verification. MIT license; Pillow and optional Tesseract are separately licensed.
