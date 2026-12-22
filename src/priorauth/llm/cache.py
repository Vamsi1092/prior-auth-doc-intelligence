"""Record/replay cache for provider responses (plan §5.5).

- The key is a SHA-256 of the provider, model, effort, prompt version, schema version and the
  canonical request JSON, so any change to the prompt, schema or input is a different entry.
- Modes: `off` (never read or write), `read` (replay only: a missing entry is an error and the
  provider is never called), `read_write` (replay when present, otherwise call and record).
- An entry stores the raw response JSON, its usage and a timestamp, never the request (the
  request holds document text; its hash is the key).

Committed test cassettes are the same files under `tests/cassettes/`.
"""

import hashlib
import json
import os
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any, Final

from priorauth.domain.enums import RunErrorCode
from priorauth.llm.base import ExtractionError

CACHE_FORMAT_VERSION: Final = 1


class CacheMode(StrEnum):
    OFF = "off"
    READ = "read"
    READ_WRITE = "read_write"


class CacheMissError(ExtractionError):
    """`read` mode found no recorded response; the provider is never called in this mode."""

    def __init__(self, key: str, cache_dir: Path) -> None:
        super().__init__(
            RunErrorCode.PROVIDER_UNAVAILABLE,
            f"No recorded LLM response for call key {key[:16]}... in {cache_dir} "
            "(LLM_CACHE_MODE=read never calls the provider). Record it first with an approved "
            "live run in read_write mode; see docs/evaluation.md.",
        )
        self.key = key


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def cache_key(
    *,
    provider: str,
    model: str,
    effort: str,
    prompt_version: str,
    schema_version: str,
    request: dict[str, Any],
) -> str:
    payload = {
        "provider": provider,
        "model": model,
        "effort": effort,
        "prompt_version": prompt_version,
        "schema_version": schema_version,
        "request": request,
    }
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class CacheEntry:
    key: str
    response: dict[str, Any]  # the raw provider response JSON
    usage: dict[str, Any]
    created_at: str
    duration_ms: int
    meta: dict[str, Any]  # provider, model, effort, prompt and schema versions


class ResponseCache:
    """One JSON file per key: `<cache_dir>/<key>.json`."""

    def __init__(self, cache_dir: Path, mode: CacheMode | str) -> None:
        self.cache_dir = Path(cache_dir)
        self.mode = CacheMode(mode)

    @property
    def reads(self) -> bool:
        return self.mode in (CacheMode.READ, CacheMode.READ_WRITE)

    @property
    def writes(self) -> bool:
        return self.mode is CacheMode.READ_WRITE

    def path_for(self, key: str) -> Path:
        if len(key) != 64 or not all(c in "0123456789abcdef" for c in key):
            raise ValueError("A cache key is a lowercase SHA-256 hex digest.")
        return self.cache_dir / f"{key}.json"

    def get(self, key: str) -> CacheEntry | None:
        if not self.reads:
            return None
        path = self.path_for(key)
        if not path.is_file():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("format") != CACHE_FORMAT_VERSION or data.get("key") != key:
            return None
        return CacheEntry(
            key=key,
            response=data["response"],
            usage=data.get("usage", {}),
            created_at=data.get("created_at", ""),
            duration_ms=int(data.get("duration_ms", 0)),
            meta=data.get("meta", {}),
        )

    def put(
        self,
        key: str,
        *,
        response: dict[str, Any],
        usage: dict[str, Any],
        duration_ms: int,
        meta: dict[str, Any],
    ) -> CacheEntry:
        created_at = datetime.now(UTC).isoformat(timespec="seconds")
        entry = CacheEntry(key, response, usage, created_at, duration_ms, meta)
        if not self.writes:
            return entry
        path = self.path_for(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        body = {
            "format": CACHE_FORMAT_VERSION,
            "key": key,
            "created_at": created_at,
            "duration_ms": duration_ms,
            "meta": meta,
            "usage": usage,
            "response": response,
        }
        # Write then rename, so a crash never leaves a half-written entry behind.
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=".json")
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                json.dump(body, handle, indent=2, sort_keys=True, ensure_ascii=False)
                handle.write("\n")
            os.replace(tmp, path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
        return entry
