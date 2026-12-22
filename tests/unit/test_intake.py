"""File-type checks and safe names (FR-03)."""

import pytest

from priorauth.documents.intake import IntakeRejected, check_file, display_name
from priorauth.domain.enums import DocumentErrorCode


def test_pdf_with_pdf_magic_is_accepted() -> None:
    assert check_file("note.PDF", b"%PDF-1.7 ...", max_bytes=100) == "application/pdf"


def test_utf8_text_is_accepted() -> None:
    assert check_file("note.txt", b"knee pain", max_bytes=100) == "text/plain"


@pytest.mark.parametrize(
    ("name", "data"),
    [
        ("report.docx", b"PK\x03\x04"),
        ("fake.pdf", b"just text"),
        ("binary.txt", b"abc\x00def"),
        ("latin1.txt", "caf\u00e9".encode("latin-1")),
        ("noext", b"%PDF-1.7"),
    ],
)
def test_unsupported_files_are_rejected(name: str, data: bytes) -> None:
    with pytest.raises(IntakeRejected) as info:
        check_file(name, data, max_bytes=100)
    assert info.value.code is DocumentErrorCode.FILE_UNSUPPORTED
    assert info.value.message


def test_oversized_file_is_rejected() -> None:
    with pytest.raises(IntakeRejected) as info:
        check_file("big.txt", b"x" * 101, max_bytes=100)
    assert info.value.code is DocumentErrorCode.LIMIT_EXCEEDED


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("../../etc/passwd.txt", "passwd.txt"),
        ("C:\\Users\\x\\note.pdf", "note.pdf"),
        ("bad\x00name\n.txt", "badname.txt"),
        ("", "unnamed"),
    ],
)
def test_display_name_is_safe(raw: str, expected: str) -> None:
    assert display_name(raw) == expected
