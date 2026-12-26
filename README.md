# ScreenshotFinder 0.2.0
[Русский README](README.ru.md)

Native Rust local screenshot search, only explicitly selected root folder; filename search does not open image contents. Opt-in trusted installed Tesseract local OCR and opt-in recursion. Volatile in-memory index, aggregate progress counts only; cancel discards partial index. Explicit case-insensitive Unicode-folded query, all terms across name/text, quoted phrases, max 200 results. GUI query shows matching local snippets; select result and explicitly preview thumbnail. Hide results, clear index, close. No automatic discovery, network, persistent index, text/image logs, shell or external viewer.

```sh
cargo run --release -- --gui
cargo run --release -- examples/screenshots --query capture-002 --json
cargo run --release -- examples/screenshots --ocr --query '"gateway diagnostics"' --show-excerpts
cargo test --no-default-features --locked
```

CLI only `--no-default-features`. Explicit query required. Default CLI results show matching filename/source and counts, **no OCR excerpt**; `--show-excerpts` opts into bounded local text, including JSON stdout. Filenames/excerpts/query can reveal sensitive information; CLI history may retain queries. No full text dump. Example OCR expected capture-001.png, one match.

Safety: 20,000 visited entries, depth 32, 1–1,000 candidate files, optional OCR 1–32MiB/file (default 16), 16MP/12,000 px side, timeout 1–60s (default 20), 32,000 characters/file and 2,000,000 total. OCR engine receives clean local RGB PNG via stdin, stdout capped at 8MiB, stderr suppressed, direct executable (no shell), timeout/cancel kill/reap child. Static JPEG/PNG/GIF/WebP/BMP/TIFF decoder; filename-only includes AVIF filenames without decoding. Symlinks/reparse paths skipped; indexed observed file signature and root/path checks before/after preview; Unix nofollow/nonblocking and Windows reparse-point open. Not atomic against malicious concurrent directory mutation; use stable trusted folder. OCR is incomplete, fallback names searchable; limits can truncate index. No secure memory erasure, sandbox or access-control bypass. MIT. Linux tests include real optional English OCR on synthetic files, timeout mock and GUI compile; interactive desktop/Windows/macOS not verified.

**Native 0.2.0 migration**: the prior Python 0.1.0 implementation remains available for rollback. The new build does not use Python at runtime. Windows runtime and visual GUI testing remain unverified.

[Native 0.2.0 source archive](ScreenshotFinder-0.2.0-native-source.zip)
