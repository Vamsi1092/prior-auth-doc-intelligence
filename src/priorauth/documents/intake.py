"""Upload checks (FR-03): accepted types by extension AND content, size limits, safe names.

Files that fail these checks are rejected outright and never stored. Files that pass are
stored and then extracted; extraction problems (encrypted, corrupt, image-only) are recorded on
the document row instead, so the run's coverage map can disclose them (FR-12, FR-19).
"""

import re
import unicodedata
from pathlib import PureWindowsPath

from priorauth.domain.enums import DocumentErrorCode

MEDIA_TYPES = {".pdf": "application/pdf", ".txt": "text/plain"}
_UNSAFE = re.compile(r"[\x00-\x1f\x7f]")


class IntakeRejected(Exception):  # noqa: N818 - a rejection outcome, not a program error
    def __init__(self, code: DocumentErrorCode, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def display_name(raw: str) -> str:
    """The original name for display only: no directories, no control characters."""
    name = PureWindowsPath(raw.replace("/", "\\")).name  # handles both separators
    name = unicodedata.normalize("NFC", _UNSAFE.sub("", name)).strip()
    return name[:255] or "unnamed"


def check_file(filename: str, data: bytes, *, max_bytes: int) -> str:
    """Return the media type, or raise `IntakeRejected` with an actionable message."""
    if len(data) > max_bytes:
        raise IntakeRejected(
            DocumentErrorCode.LIMIT_EXCEEDED,
            f"The file is larger than the {max_bytes // (1024 * 1024) or 1} MB limit. "
            "Split it or reduce its size.",
        )
    suffix = PureWindowsPath(filename.replace("/", "\\")).suffix.lower()
    media_type = MEDIA_TYPES.get(suffix)
    if media_type is None:
        raise IntakeRejected(
            DocumentErrorCode.FILE_UNSUPPORTED, "Only PDF and plain-text (.txt) files are accepted."
        )
    if media_type == "application/pdf" and not data.startswith(b"%PDF-"):
        raise IntakeRejected(
            DocumentErrorCode.FILE_UNSUPPORTED,
            "The file is named .pdf but its content is not a PDF.",
        )
    if media_type == "text/plain":
        if b"\x00" in data:
            raise IntakeRejected(
                DocumentErrorCode.FILE_UNSUPPORTED,
                "The file is named .txt but contains binary data.",
            )
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            raise IntakeRejected(
                DocumentErrorCode.FILE_UNSUPPORTED,
                "Text files must be UTF-8 encoded. Re-save the file as UTF-8.",
            ) from None
    return media_type
