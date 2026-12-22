# 0003. PyMuPDF, with the repository licensed AGPL-3.0

- **Status:** Accepted (2026-12-17, plan decision D3)

## Context

The system must open PDFs, detect encryption and image-only files, extract page text and render pages, and the synthetic fixture packets must be generated as real PDFs. PyMuPDF does all of this in one library but is AGPL-3.0. The alternative is pypdfium2 (BSD/Apache) plus a separate PDF writer, under MIT or Apache-2.0.

## Decision

Use PyMuPDF (always `import pymupdf`, never `fitz`) for both reading and fixture generation, and license the repository AGPL-3.0 (official text in `LICENSE`).

## Consequences

- One library covers reading, rendering and writing; fixture generation is byte-identical and deterministic.
- Anyone distributing or hosting a modified version must publish its source. That is irrelevant for a public portfolio repository, though some readers prefer MIT. (Not legal advice.)
- PyMuPDF's type hints are partial, so mypy treats it as untyped and its use is confined to `documents/extract.py` and the synthetic generator.
