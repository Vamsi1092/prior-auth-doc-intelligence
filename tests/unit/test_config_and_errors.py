import pytest

from priorauth.config import Settings
from priorauth.errors import AppError, ErrorCode


def test_database_urls_are_hidden_in_repr(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:topsecret@localhost:5433/db")

    settings = Settings()

    assert "topsecret" not in repr(settings)
    assert "topsecret" in settings.database_url.get_secret_value()


def test_empty_api_key_means_none(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")

    assert Settings().anthropic_api_key is None


def test_defaults_are_safe(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("EXECUTION_MODE", "LOG_DOCUMENT_TEXT"):
        monkeypatch.delenv(name, raising=False)

    settings = Settings(_env_file=None)

    assert settings.execution_mode == "demo"
    assert settings.log_document_text is False


def test_app_error_maps_code_to_status_and_body() -> None:
    error = AppError(ErrorCode.NOT_FOUND, "Case not found", details={"case_id": "c-1"})

    assert error.status_code == 404
    assert error.to_dict() == {
        "code": "not_found",
        "message": "Case not found",
        "details": {"case_id": "c-1"},
    }
