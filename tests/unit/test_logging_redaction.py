from typing import Any

import pytest

from priorauth.logging import REDACTED, make_redactor


def _run(event: dict[str, Any], *, log_document_text: bool = False) -> dict[str, Any]:
    redact = make_redactor(log_document_text=log_document_text)
    return dict(redact(None, "info", dict(event)))


@pytest.mark.parametrize(
    "key",
    ["password", "DB_PASSWORD", "api_key", "anthropic_api_key", "token", "database_url", "dsn"],
)
def test_secret_keys_are_redacted(key: str) -> None:
    assert _run({"event": "x", key: "s3cret"})[key] == REDACTED


@pytest.mark.parametrize("key", ["text", "quote", "content", "prompt"])
def test_document_text_is_redacted_by_default(key: str) -> None:
    assert _run({"event": "x", key: "SYN-0001 knee pain"})[key] == REDACTED


def test_document_text_can_be_enabled_explicitly() -> None:
    event = _run({"event": "x", "quote": "knee pain"}, log_document_text=True)
    assert event["quote"] == "knee pain"


def test_ids_codes_and_event_name_are_kept() -> None:
    event = {"event": "run.started", "run_id": "r-1", "code": "ok", "sha256": "ab12"}
    assert _run(event) == event


def test_secrets_stay_redacted_even_when_text_logging_is_on() -> None:
    assert _run({"event": "x", "api_key": "k"}, log_document_text=True)["api_key"] == REDACTED


def test_token_counts_are_kept_but_token_strings_are_redacted() -> None:
    from priorauth.logging import REDACTED, make_redactor

    redact = make_redactor(log_document_text=False)
    out = redact(
        None,
        "info",
        {"input_tokens": 1200, "output_tokens": 300, "refresh_tokens": "abc", "auth_token": "x"},
    )
    assert out["input_tokens"] == 1200
    assert out["output_tokens"] == 300
    assert out["refresh_tokens"] == REDACTED
    assert out["auth_token"] == REDACTED
