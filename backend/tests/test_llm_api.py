"""Providers of language models, for operators: without keys every one is MOCKED-ONLY. Customers do
not see this; which providers we use is in the privacy policy."""

import pytest

from app import llm_health
from app.core.config import settings
from app.integrations import llm


def test_providers_without_keys_are_mocked_only(monkeypatch: pytest.MonkeyPatch) -> None:
    for provider in llm.PROVIDERS:
        monkeypatch.setattr(settings, f"{provider}_api_key", None)
    rows = llm.provider_status(refresh=True)
    assert [(row.provider, row.mode, row.configured) for row in rows] == [
        (name, "MOCKED-ONLY", False) for name in ("anthropic", "groq", "openai", "gemini", "xai")
    ]


def test_priority_prices_and_overrides_come_from_settings(monkeypatch) -> None:
    monkeypatch.setattr(settings, "llm_provider_priority", "xai,openai")
    monkeypatch.setattr(settings, "llm_price_openai", "1.5,6")
    monkeypatch.setattr(settings, "llm_price_xai", "not-a-price")
    monkeypatch.setattr(settings, "llm_model_openai", "some-model")
    monkeypatch.setattr(settings, "llm_max_calls_per_job", 9)
    monkeypatch.setattr(settings, "llm_max_tokens_per_job", 42_000)
    config = llm.gateway_config()
    assert config.priority == ["xai", "openai"]
    assert config.prices == {"openai": (1.5, 6.0)}
    assert config.model_overrides["openai"] == "some-model"
    assert config.max_calls_per_job == 9
    assert config.max_tokens_per_job == 42_000


def test_health_cli_without_keys_exits_nonzero(monkeypatch, capsys) -> None:
    for provider in llm.PROVIDERS:
        monkeypatch.setattr(settings, f"{provider}_api_key", None)
    assert llm_health.main(["--json"]) == 1
    out = capsys.readouterr().out
    assert '"mode": "MOCKED-ONLY"' in out


def test_the_gateway_falls_back_on_invalid_output_by_default() -> None:
    """One provider's schema failure tries the next configured provider (seen live with Groq)."""
    from app.integrations.llm import gateway_config

    assert gateway_config().fallback_on_invalid_output is True
