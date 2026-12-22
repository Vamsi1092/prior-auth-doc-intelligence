"""Go-live check for the extraction settings, free of side effects.

    uv run python -m priorauth.llm.check            # configuration only, no network
    uv run python -m priorauth.llm.check --ping     # also verify the key and model access

Prints the execution mode, model, effort and cache settings (never the key). In demo mode no
key is needed. In LLM mode it builds the client exactly as the worker does
(`llm.factory.make_client`), so a missing credential fails here, not on the first run.

`--ping` calls the Messages **count_tokens** endpoint on a tiny synthetic prompt: it verifies
the key and access to the configured model without generating anything. Token counting is
free of charge (it is rate limited separately from generation).

Exit code 0 when everything checked is fine, 1 otherwise.
"""

import argparse
import sys
from collections.abc import Callable, Sequence
from typing import Final, TextIO

import anthropic

from priorauth.config import Settings, get_settings
from priorauth.llm.factory import LLMConfigurationError, make_client

PING_PROMPT: Final = "Connectivity check for synthetic test data (SYN-0000). No reply needed."
PING_TIMEOUT_S: Final = 30.0

ClientFactory = Callable[[Settings], anthropic.Anthropic]


def credential_source(settings: Settings) -> str:
    """Where the key comes from, without revealing it."""
    if settings.anthropic_api_key is not None and settings.anthropic_api_key.get_secret_value():
        return "ANTHROPIC_API_KEY (set)"
    return "SDK default credential chain (`ant auth login` profile, auth token, ...)"


def llm_configured(settings: Settings, client_factory: ClientFactory = make_client) -> bool:
    """True when LLM mode could start now: credentials resolve, or the cache is replay-only.

    Builds (and closes) a client without any network call. Never raises.
    """
    if settings.llm_cache_mode == "read":
        return True
    try:
        client = client_factory(settings)
    except LLMConfigurationError:
        return False
    client.close()
    return True


def describe(settings: Settings) -> list[str]:
    """The settings worth knowing before going live; no secrets."""
    return [
        f"execution mode : {settings.execution_mode}",
        f"provider       : {settings.llm_provider}",
        f"model          : {settings.llm_model}",
        f"effort         : {settings.llm_effort}",
        f"cache mode     : {settings.llm_cache_mode}",
        f"cache dir      : {settings.llm_cache_dir}",
        f"max calls/run  : {settings.llm_max_calls_per_run}",
        f"max tokens     : {settings.llm_max_tokens}",
    ]


def _ping_error(exc: Exception, model: str) -> str:
    if isinstance(exc, anthropic.AuthenticationError):
        return "The API key was rejected (401). Check ANTHROPIC_API_KEY for typos or revocation."
    if isinstance(exc, anthropic.PermissionDeniedError):
        return (
            f"The key is valid but not allowed to use {model!r} (403). Check the key's "
            "workspace and model access in the Claude Console."
        )
    if isinstance(exc, anthropic.NotFoundError):
        return f"Model {model!r} was not found (404). Check LLM_MODEL."
    if isinstance(exc, anthropic.RateLimitError):
        return "Rate limited (429). The key works, but wait a moment, or check usage limits."
    if isinstance(exc, anthropic.APIConnectionError):
        return "Could not reach the Anthropic API (network, proxy or timeout)."
    if isinstance(exc, anthropic.APIStatusError):
        return f"The API answered with HTTP {exc.status_code} ({type(exc).__name__})."
    return f"Unexpected {type(exc).__name__} while contacting the API."


def ping(client: anthropic.Anthropic, model: str) -> int:
    """Count tokens of a tiny synthetic prompt; no generation. Returns the input token count."""
    result = client.with_options(max_retries=0, timeout=PING_TIMEOUT_S).messages.count_tokens(
        model=model, messages=[{"role": "user", "content": PING_PROMPT}]
    )
    return int(result.input_tokens)


def run_check(
    settings: Settings,
    *,
    do_ping: bool = False,
    client_factory: ClientFactory = make_client,
    out: TextIO | None = None,
) -> int:
    stream = out if out is not None else sys.stdout

    def say(line: str = "") -> None:
        stream.write(line + "\n")

    for line in describe(settings):
        say(line)
    say()

    if settings.execution_mode == "demo":
        say("Demo mode: no API key is needed and the provider is never called.")
        say("Demo mode supports only the bundled sample documents (fixtures/cases).")
        say("To go live: set ANTHROPIC_API_KEY and EXECUTION_MODE=llm, then run this with --ping.")
        if do_ping:
            say("--ping skipped: demo mode never calls the provider.")
        return 0

    if settings.llm_cache_mode == "read" and not do_ping:
        say("LLM mode, cache mode `read`: replay only; the provider is never called and no key")
        say("is needed. A request that was not recorded fails the run with PROVIDER_UNAVAILABLE.")
        return 0

    say(f"credentials    : {credential_source(settings)}")
    try:
        client = client_factory(settings)
    except LLMConfigurationError as exc:
        say(f"FAIL: {exc}")
        return 1
    try:
        say("OK: the Anthropic client is configured (no network call made).")
        if not do_ping:
            say("Run with --ping to verify the key and model access (count_tokens; free).")
            return 0
        try:
            tokens = ping(client, settings.llm_model)
        except Exception as exc:
            say(f"FAIL: {_ping_error(exc, settings.llm_model)}")
            return 1
        say(
            f"OK: key accepted and {settings.llm_model!r} is reachable "
            f"(count_tokens: {tokens} input tokens; nothing was generated)."
        )
        say("Restart the API and the worker to pick up the settings.")
        return 0
    finally:
        client.close()


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m priorauth.llm.check",
        description="Check the extraction settings before going live. Never prints the key.",
    )
    parser.add_argument(
        "--ping",
        action="store_true",
        help="verify the key and model access with a free count_tokens call (no generation)",
    )
    args = parser.parse_args(argv)
    return run_check(get_settings(), do_ping=args.ping)


if __name__ == "__main__":
    raise SystemExit(main())
