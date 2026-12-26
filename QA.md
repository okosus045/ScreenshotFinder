# QA — v0.1.0

Verified on Linux, Python 3.12.16, Pillow 13.0.0, installed Tesseract 5.5.0 (eng):

- 16/16 unittest checks passed, including filename-only without decoding, aggregate stats without names/text, quoted Unicode search, bounded excerpts and scan limits, recursion opt-in, symlink skipping, cancellation (including mocked local subprocess kill/reap), no persistent index or source mutation, OCR missing, OCR text caps/fallback, explicit preview safety, CLI requiring a query, and real optional local OCR.
- Real Tesseract on the three artificial screenshots indexed all three, then explicit quoted `"gateway diagnostics"` matched `capture-001.png`; second query `"mountain trail"` matched `capture-003.png`. Checked originals' SHA-256 before/after. Filename-only CLI `capture-002` returned only the matching filename and no text excerpt.
- Pure-Python wheel built and installed in an isolated temporary target; installed CLI ran actual local OCR and returned the expected match.
- Native Tk GUI includes explicit folder/OCR/subfolder controls, scan/cancel, in-memory index, query-only results, explicit preview, hide results, and clear index. Source compile check passed. Headless cloud display unavailable: **live GUI interaction and actual Windows runtime not yet tested**. No standalone EXE claim; `.pyw` opens via an installed Python.
- No real personal screenshots or network services used. No persistent index created during tests.

Manual desktop QA:

1. Choose `examples/screenshots` and confirm no automatic index or file names before clicking Build index.
2. Filename-only search `capture-002` should return one result and no OCR excerpt. Explicit preview should display only selected file. Hide results clears visible names/text/query.
3. Enable optional OCR and rebuild. Search quoted `"gateway diagnostics"`. Inspect selected excerpt, then clear index and ensure no results remain.
4. Begin OCR on a larger disposable folder, cancel and confirm partial index is discarded. Close during OCR and confirm the worker terminates. No source files should be altered.
