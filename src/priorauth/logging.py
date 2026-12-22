"""structlog setup with redaction.

Hard rule: logs carry IDs, hashes and codes, never secrets or document text. The redactor is a
safety net for that rule, not a licence to pass sensitive values to the logger.
"""

import logging
import sys
from collections.abc import Callable
from typing import Literal

import structlog
from structlog.typing import EventDict, FilteringBoundLogger, Processor, WrappedLogger

REDACTED = "[REDACTED]"

# Any key containing one of these fragments is treated as a secret.
_SECRET_FRAGMENTS = (
    "password",
    "passwd",
    "secret",
    "token",
    "api_key",
    "apikey",
    "authorization",
    "cookie",
    "database_url",
    "db_url",
    "dsn",
)

# Keys that usually hold document text; redacted unless LOG_DOCUMENT_TEXT=true.
_TEXT_KEYS = frozenset(
    {"text", "quote", "content", "document_text", "segment_text", "prompt", "completion"}
)


Redactor = Callable[[WrappedLogger, str, EventDict], EventDict]


def _is_token_count(key: str, value: object) -> bool:
    """LLM usage counts (`input_tokens`, `output_tokens`, ...) are integers, never secrets."""
    return key.endswith("_tokens") and isinstance(value, int) and not isinstance(value, bool)


def make_redactor(*, log_document_text: bool) -> Redactor:
    def redact(_logger: WrappedLogger, _method: str, event_dict: EventDict) -> EventDict:
        for key in list(event_dict):
            lowered = key.lower()
            if _is_token_count(lowered, event_dict[key]):
                continue  # e.g. input_tokens=1234: a usage count, not a credential
            if any(fragment in lowered for fragment in _SECRET_FRAGMENTS) or (
                not log_document_text and lowered in _TEXT_KEYS
            ):
                event_dict[key] = REDACTED
        return event_dict

    return redact


def configure_logging(
    level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO",
    *,
    json_output: bool = False,
    log_document_text: bool = False,
) -> None:
    """Configure structlog once per process. JSON for CI and containers, console locally."""
    numeric_level = logging.getLevelNamesMapping()[level]
    logging.basicConfig(format="%(message)s", stream=sys.stdout, level=numeric_level, force=True)

    processors: list[Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        make_redactor(log_document_text=log_document_text),
    ]
    if json_output:
        processors += [structlog.processors.dict_tracebacks, structlog.processors.JSONRenderer()]
    else:
        processors.append(structlog.dev.ConsoleRenderer())

    structlog.configure(
        processors=processors,
        wrapper_class=structlog.make_filtering_bound_logger(numeric_level),
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str | None = None) -> FilteringBoundLogger:
    logger: FilteringBoundLogger = structlog.get_logger(name)
    return logger
