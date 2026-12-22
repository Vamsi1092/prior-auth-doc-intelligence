"""Build the configured `FactExtractor` from settings (plan D1, D5).

- `EXECUTION_MODE=demo`: the fixture-backed `DemoExtractor`; no credentials, no network.
- `EXECUTION_MODE=llm`: `AnthropicExtractor` behind the record/replay cache. In cache mode
  `read` no client is built at all, so a replay can never reach the provider. In the other
  modes, missing credentials fail fast here instead of on the first call.
"""

import anthropic

from priorauth.config import Settings
from priorauth.llm.anthropic import AnthropicExtractor
from priorauth.llm.base import FactExtractor
from priorauth.llm.cache import CacheMode, ResponseCache
from priorauth.llm.demo import DemoExtractor

_NO_CREDENTIALS = (
    "EXECUTION_MODE=llm needs Anthropic credentials: run `ant auth login` or set "
    "ANTHROPIC_API_KEY. To replay recorded responses only, set LLM_CACHE_MODE=read."
)


class LLMConfigurationError(RuntimeError):
    """The settings cannot produce a working extractor (for example, no credentials)."""


def make_client(settings: Settings) -> anthropic.Anthropic:
    """An Anthropic client with the configured retries and timeout; never logs the key.

    The API key comes from `ANTHROPIC_API_KEY`; without one the SDK's default credential
    chain applies (`ant auth login` profile, auth token, workload identity).
    """
    key = settings.anthropic_api_key.get_secret_value() if settings.anthropic_api_key else None
    try:
        client = anthropic.Anthropic(
            api_key=key or None,
            max_retries=settings.llm_max_retries,
            timeout=settings.llm_timeout_s,
        )
    except anthropic.CredentialsError:
        raise LLMConfigurationError(_NO_CREDENTIALS) from None
    except anthropic.AnthropicError as exc:
        raise LLMConfigurationError(
            f"Could not configure the Anthropic client ({type(exc).__name__})."
        ) from None
    if client.api_key is None and client.auth_token is None and client.credentials is None:
        raise LLMConfigurationError(_NO_CREDENTIALS)
    return client


def make_extractor(settings: Settings) -> FactExtractor:
    if settings.execution_mode == "demo":
        return DemoExtractor(settings.fixtures_dir)
    if settings.llm_provider != "anthropic":  # pragma: no cover - Literal guards this today
        raise LLMConfigurationError(f"Unsupported LLM provider {settings.llm_provider!r}.")

    mode = CacheMode(settings.llm_cache_mode)
    cache = None if mode is CacheMode.OFF else ResponseCache(settings.llm_cache_dir, mode)
    client = None if mode is CacheMode.READ else make_client(settings)
    return AnthropicExtractor(
        client,
        model=settings.llm_model,
        effort=settings.llm_effort,
        max_tokens=settings.llm_max_tokens,
        cache=cache,
        max_chars_per_call=settings.llm_max_chars_per_call,
        max_calls=settings.llm_max_calls_per_run,
        refusal_fallback=settings.llm_refusal_fallback,
    )
