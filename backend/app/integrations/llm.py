"""Builds the AI layer's LLM gateway from settings. Keys go from settings straight into the
gateway; nothing here logs or returns them."""

from __future__ import annotations

import threading
import time

from cloudpilot_ai.llm import GatewayConfig, MultiProviderGateway, ProviderStatus

from app.core.config import settings

# Keep this list synchronized with the provider settings in config.py.
PROVIDERS = ("groq", "anthropic", "openai", "gemini", "xai")

STATUS_TTL_S = 600


def _price(value: str | None) -> tuple[float, float] | None:
    """Parse input,output USD prices per 1M tokens."""
    if not value:
        return None

    try:
        input_price, output_price = value.split(",", maxsplit=1)
        return float(input_price.strip()), float(output_price.strip())
    except (ValueError, TypeError):
        return None


def gateway_config() -> GatewayConfig:
    prices = {
        provider: price
        for provider in PROVIDERS
        if (price := _price(getattr(settings, f"llm_price_{provider}"))) is not None
    }

    return GatewayConfig(
        priority=GatewayConfig.parse_priority(settings.llm_provider_priority),
        keys={provider: getattr(settings, f"{provider}_api_key") or None for provider in PROVIDERS},
        model_overrides={
            provider: getattr(settings, f"llm_model_{provider}") or None for provider in PROVIDERS
        },
        prices=prices,
        max_calls_per_job=settings.llm_max_calls_per_job,
        max_tokens_per_job=settings.llm_max_tokens_per_job,
        fallback_on_invalid_output=settings.llm_fallback_on_invalid_output,
    )


def build_gateway() -> MultiProviderGateway:
    """A fresh gateway per job, so budgets and usage are per job."""
    return MultiProviderGateway(gateway_config())


_status: tuple[float, list[ProviderStatus]] | None = None
_status_lock = threading.Lock()


def provider_status(*, refresh: bool = False) -> list[ProviderStatus]:
    """Provider table (cached): configured or MOCKED-ONLY, reachable, models listed, choice."""
    global _status
    with _status_lock:
        if not refresh and _status and _status[0] > time.monotonic():
            return _status[1]
        rows = build_gateway().health()
        _status = (time.monotonic() + STATUS_TTL_S, rows)
        return rows
