"""`python -m priorauth.llm.check` with fakes: no network, no key, no cost."""

import io
import json
from collections.abc import Callable
from typing import Any

import anthropic
import httpx2
import pytest
from pydantic import SecretStr

from priorauth.config import Settings
from priorauth.llm import check
from priorauth.llm.factory import LLMConfigurationError

FAKE_KEY = "sk-ant-test-key-not-real-0123456789"
Handler = Callable[[httpx2.Request], httpx2.Response]


def settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "execution_mode": "llm",
        "llm_model": "claude-opus-5-5",
        "llm_cache_mode": "read_write",
        "anthropic_api_key": SecretStr(FAKE_KEY),
        **overrides,
    }
    return Settings(_env_file=None, **values)


class FakeAPI:
    def __init__(self, handler: Handler) -> None:
        self.handler = handler
        self.requests: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        return self.handler(request)


def factory_for(api: FakeAPI) -> check.ClientFactory:
    def build(s: Settings) -> anthropic.Anthropic:
        return anthropic.Anthropic(
            api_key=FAKE_KEY,
            max_retries=2,
            http_client=httpx2.Client(transport=httpx2.MockTransport(api)),
        )

    return build


def no_network(s: Settings) -> anthropic.Anthropic:
    return factory_for(FakeAPI(lambda r: pytest.fail("no network call expected")))(s)


def failing_factory(s: Settings) -> anthropic.Anthropic:
    raise LLMConfigurationError("EXECUTION_MODE=llm needs Anthropic credentials (simulated).")


def error(status: int) -> Handler:
    body = {"type": "error", "error": {"type": "error", "message": "simulated"}}
    return lambda r: httpx2.Response(status, json=body)


def run(s: Settings, **kwargs: Any) -> tuple[int, str]:
    out = io.StringIO()
    code = check.run_check(s, out=out, **kwargs)
    return code, out.getvalue()


def test_demo_mode_needs_no_key_and_makes_no_call() -> None:
    code, text = run(
        settings(execution_mode="demo", anthropic_api_key=None),
        do_ping=True,
        client_factory=failing_factory,
    )
    assert code == 0
    assert "execution mode : demo" in text
    assert "no API key is needed" in text
    assert "bundled sample documents" in text


def test_llm_mode_reports_settings_and_never_prints_the_key() -> None:
    code, text = run(settings(llm_effort="low"), client_factory=no_network)
    assert code == 0
    assert "execution mode : llm" in text
    assert "model          : claude-opus-5-5" in text
    assert "effort         : low" in text
    assert "cache mode     : read_write" in text
    assert "ANTHROPIC_API_KEY (set)" in text
    assert "--ping" in text
    assert FAKE_KEY not in text
    assert FAKE_KEY[:12] not in text


def test_llm_mode_without_credentials_fails_with_exit_code_1() -> None:
    code, text = run(settings(anthropic_api_key=None), client_factory=failing_factory)
    assert code == 1
    assert "FAIL" in text
    assert "credentials" in text


def test_replay_only_cache_needs_no_key() -> None:
    code, text = run(
        settings(llm_cache_mode="read", anthropic_api_key=None), client_factory=failing_factory
    )
    assert code == 0
    assert "replay only" in text


def test_ping_counts_tokens_on_a_synthetic_prompt_without_generating() -> None:
    api = FakeAPI(lambda r: httpx2.Response(200, json={"input_tokens": 17}))
    code, text = run(settings(), do_ping=True, client_factory=factory_for(api))

    assert code == 0
    assert len(api.requests) == 1
    request = api.requests[0]
    assert request.url.path == "/v1/messages/count_tokens"
    body = json.loads(request.content)
    assert body["model"] == "claude-opus-5-5"
    assert "SYN-" in body["messages"][0]["content"]
    assert "max_tokens" not in body  # nothing is generated
    assert "17 input tokens" in text
    assert FAKE_KEY not in text


@pytest.mark.parametrize(
    ("status", "message"),
    [
        (401, "key was rejected"),
        (403, "not allowed to use"),
        (404, "was not found"),
        (429, "Rate limited"),
        (500, "HTTP 500"),
    ],
)
def test_ping_maps_provider_errors_to_clear_messages(status: int, message: str) -> None:
    api = FakeAPI(error(status))
    code, text = run(settings(), do_ping=True, client_factory=factory_for(api))
    assert code == 1
    assert message in text
    assert len(api.requests) == 1  # the ping never retries
    assert FAKE_KEY not in text


def test_ping_reports_network_failures() -> None:
    def down(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("simulated", request=request)

    code, text = run(settings(), do_ping=True, client_factory=factory_for(FakeAPI(down)))
    assert code == 1
    assert "Could not reach" in text


def test_llm_configured_helper() -> None:
    assert check.llm_configured(settings(), client_factory=no_network) is True
    assert check.llm_configured(settings(), client_factory=failing_factory) is False
    assert check.llm_configured(settings(llm_cache_mode="read"), failing_factory) is True


def test_main_parses_ping_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    def fake_run(s: Settings, *, do_ping: bool = False, **kwargs: Any) -> int:
        seen["ping"] = do_ping
        return 0

    monkeypatch.setattr(check, "run_check", fake_run)
    monkeypatch.setattr(check, "get_settings", lambda: settings(execution_mode="demo"))
    assert check.main(["--ping"]) == 0
    assert seen["ping"] is True


# ------------------------------------------------------------------ GET /health shows the mode


def _health(s: Settings) -> dict[str, Any]:
    from fastapi.testclient import TestClient

    from priorauth.api.deps import engine_dep, settings_dep
    from priorauth.api.main import create_app
    from priorauth.db.session import make_engine

    engine = make_engine("postgresql+psycopg://u:p@127.0.0.1:1/nodb", connect_timeout_s=1)
    app = create_app(s)
    app.dependency_overrides[engine_dep] = lambda: engine
    app.dependency_overrides[settings_dep] = lambda: s
    try:
        response = TestClient(app).get("/health")
        assert FAKE_KEY not in response.text
        body: dict[str, Any] = response.json()
        return body
    finally:
        engine.dispose()


def test_health_reports_demo_mode_as_not_llm_configured() -> None:
    body = _health(settings(execution_mode="demo"))
    assert body["execution_mode"] == "demo"
    assert body["llm_configured"] is False


def test_health_reports_llm_mode_and_whether_it_is_configured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import priorauth.api.routes.health as health_route

    monkeypatch.setattr(
        health_route, "llm_configured", lambda s: check.llm_configured(s, no_network)
    )
    body = _health(settings())
    assert body["execution_mode"] == "llm"
    assert body["llm_configured"] is True

    monkeypatch.setattr(
        health_route, "llm_configured", lambda s: check.llm_configured(s, failing_factory)
    )
    assert _health(settings())["llm_configured"] is False
