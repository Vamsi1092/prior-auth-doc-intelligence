"""`make_extractor`: demo needs nothing; llm fails fast without credentials unless replay-only."""

import os
from pathlib import Path
from typing import Any

import pytest

from priorauth.config import Settings
from priorauth.llm.anthropic import AnthropicExtractor
from priorauth.llm.cache import CacheMode
from priorauth.llm.demo import DemoExtractor
from priorauth.llm.factory import LLMConfigurationError, make_extractor


@pytest.fixture
def no_credentials(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Hide every credential source the SDK could find on this machine."""
    for name in list(os.environ):
        if name.startswith("ANTHROPIC_"):
            monkeypatch.delenv(name)
    empty = tmp_path / "home"
    empty.mkdir()
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", str(empty / "anthropic"))
    for name in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME"):
        monkeypatch.setenv(name, str(empty))


def _settings(tmp_path: Path, **overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "execution_mode": "llm",
        "llm_cache_dir": tmp_path / "cache",
        "anthropic_api_key": None,
        **overrides,
    }
    return Settings(_env_file=None, **values)


def test_demo_mode_builds_the_demo_extractor(tmp_path: Path) -> None:
    extractor = make_extractor(_settings(tmp_path, execution_mode="demo"))
    assert isinstance(extractor, DemoExtractor)


@pytest.mark.usefixtures("no_credentials")
def test_replay_only_mode_needs_no_credentials_and_builds_no_client(tmp_path: Path) -> None:
    extractor = make_extractor(_settings(tmp_path, llm_cache_mode="read"))
    assert isinstance(extractor, AnthropicExtractor)
    assert extractor._client is None
    assert extractor.cache is not None
    assert extractor.cache.mode is CacheMode.READ


@pytest.mark.usefixtures("no_credentials")
@pytest.mark.parametrize("mode", ["read_write", "off"])
def test_live_modes_fail_fast_without_credentials(tmp_path: Path, mode: str) -> None:
    with pytest.raises(LLMConfigurationError, match="ant auth login"):
        make_extractor(_settings(tmp_path, llm_cache_mode=mode))


@pytest.mark.usefixtures("no_credentials")
def test_settings_flow_into_the_extractor(tmp_path: Path) -> None:
    extractor = make_extractor(
        _settings(
            tmp_path,
            llm_cache_mode="read_write",
            anthropic_api_key="test-key-not-real",
            llm_effort="low",
            llm_max_tokens=8000,
            llm_max_retries=1,
            llm_max_calls_per_run=3,
            llm_refusal_fallback=False,
        )
    )
    assert isinstance(extractor, AnthropicExtractor)
    assert extractor.effort == "low"
    assert extractor.max_tokens == 8000
    assert extractor.max_calls == 3
    assert extractor.refusal_fallback is False
    assert extractor._client is not None
    assert extractor._client.max_retries == 1
    assert extractor.cache is not None
    assert extractor.cache.mode is CacheMode.READ_WRITE


@pytest.mark.usefixtures("no_credentials")
def test_off_mode_has_no_cache(tmp_path: Path) -> None:
    extractor = make_extractor(
        _settings(tmp_path, llm_cache_mode="off", anthropic_api_key="test-key-not-real")
    )
    assert isinstance(extractor, AnthropicExtractor)
    assert extractor.cache is None
