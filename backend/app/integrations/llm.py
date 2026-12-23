"""Builds the AI layer's LLM gateway from settings. Keys go from settings straight into the
gateway; nothing here logs or returns them."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, replace
from uuid import UUID

from cloudpilot_ai.llm import CallRecord, GatewayConfig, MultiProviderGateway, ProviderStatus
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core import metrics
from app.core.config import settings
from app.core.switches import is_on
from app.db.session import SessionLocal
from app.models import AiCall
from app.modules.billing import runs

logger = logging.getLogger("cloudpilot.llm")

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
    return MultiProviderGateway(gateway_config())


def gateway_for(
    db: Session,
    team_id: UUID | None,
    *,
    analysis_id: UUID | None = None,
    sessions: Callable[[], Session] = SessionLocal,
) -> MultiProviderGateway:
    """A fresh gateway for one job of a team, so budgets and usage are per job. Every call is
    noted (AiCall). While staff have models turned off, or for an analysis when the team has made
    all the runs of its plan, it has no keys and calls nobody."""
    config = gateway_config()
    out_of_runs = analysis_id is not None and not runs.may_use_ai(db, team_id)
    if out_of_runs or not is_on(db, "ai", team_id):
        config = replace(config, keys={})

    def note(call: CallRecord) -> None:
        failed = int(call.outcome != "ok")
        metrics.emit({"Calls": (1, "Count"), "Failed": (failed, "Count")}, Provider=call.provider)
        # a session of its own: what was spent stays noted when the job is rolled back
        try:
            with sessions() as own:
                own.add(AiCall(team_id=team_id, analysis_id=analysis_id, **asdict(call)))
                own.commit()
        except SQLAlchemyError:  # accounting must not break the work
            logger.warning("ai_call_not_noted", exc_info=True)

    return MultiProviderGateway(config, on_call=note)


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
