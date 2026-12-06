"""Gateway failure modes: every way a model call can go wrong must end in a typed, bounded,
non-corrupting outcome. Offline: providers are fakes."""

from __future__ import annotations

from dataclasses import dataclass
from typing import get_args

import pytest
from cloudpilot_ai.contracts import ErrorCode
from cloudpilot_ai.errors import AgentError
from cloudpilot_ai.llm.providers import Completion, ErrorKind, ProviderError
from pydantic import BaseModel

from tests.test_llm import Answer, FakeProvider, gateway


@dataclass
class NoneTextProvider(FakeProvider):
    """A provider whose reply carries neither text nor a parsed object."""

    def complete(
        self, model: str, *, system: str, user: str, schema: type[BaseModel]
    ) -> Completion:
        self.prompts.append(user)
        return Completion(text=None, parsed=None, input_tokens=4, output_tokens=0, latency_ms=1)


def ask(gw):
    return gw.complete_json(task="t", system="s", user="u", schema=Answer)


@pytest.mark.parametrize("kind", [k for k in get_args(ErrorKind) if k != "invalid_output"])
def test_every_provider_error_kind_falls_through_to_the_next_provider(kind) -> None:
    first = FakeProvider("anthropic", [ProviderError(kind, "boom")])
    second = FakeProvider("openai", ['{"value": 2}'])
    response = ask(gateway(first, second))
    assert response.data == Answer(value=2)
    assert response.usage.provider == "openai"
    assert response.usage.calls == 1  # the failed attempt cost nothing and was not counted


def test_timeout_everywhere_is_retryable_unavailable_with_each_attempt_listed() -> None:
    gw = gateway(
        FakeProvider("anthropic", [ProviderError("timeout", "t")]),
        FakeProvider("openai", [ProviderError("timeout", "t")]),
    )
    with pytest.raises(AgentError) as exc:
        ask(gw)
    assert exc.value.info.code is ErrorCode.LLM_UNAVAILABLE
    assert exc.value.info.retryable is True
    assert exc.value.info.details["attempts"] == "anthropic:timeout;openai:timeout"
    assert gw.usage().calls == 0


@pytest.mark.parametrize("reply", ["", "   "])
def test_empty_text_is_invalid_output_after_exactly_one_repair(reply: str) -> None:
    provider = FakeProvider("openai", [reply, reply])
    with pytest.raises(AgentError) as exc:
        ask(gateway(provider))
    assert exc.value.info.code is ErrorCode.LLM_INVALID_OUTPUT
    assert len(provider.prompts) == 2


def test_reply_without_text_or_parsed_object_is_invalid_output() -> None:
    provider = NoneTextProvider("openai")
    with pytest.raises(AgentError) as exc:
        ask(gateway(provider))
    assert exc.value.info.code is ErrorCode.LLM_INVALID_OUTPUT
    assert len(provider.prompts) == 2


def test_empty_then_valid_is_repaired_and_both_calls_are_accounted() -> None:
    provider = FakeProvider("openai", ["", '{"value": 5}'])
    gw = gateway(provider, prices={"openai": (1.0, 2.0)})
    response = ask(gw)
    assert response.data == Answer(value=5)
    assert response.usage.calls == 2
    assert response.usage.input_tokens == 20  # both attempts' tokens are billed and counted
    assert response.usage.cost_usd is not None


def test_invalid_output_after_repair_does_not_fall_through_to_another_provider() -> None:
    """Pinned current behavior: a model that answers but cannot satisfy the schema ends the
    call; the next provider is NOT tried (only transport/auth/limit errors fall through)."""
    first = FakeProvider("anthropic", ["nope", "nope"])
    second = FakeProvider("openai", ['{"value": 1}'])
    with pytest.raises(AgentError) as exc:
        ask(gateway(first, second))
    assert exc.value.info.code is ErrorCode.LLM_INVALID_OUTPUT
    assert second.prompts == []


@pytest.mark.parametrize(
    "bad",
    ['{"value": 70000, "extra": 1}', '["value"]', "null", '{"val": 1}', "```json\n{nope}\n```"],
)
def test_malformed_shapes_never_reach_the_caller_as_data(bad: str) -> None:
    provider = FakeProvider("openai", [bad, bad])
    with pytest.raises(AgentError) as exc:
        ask(gateway(provider))
    assert exc.value.info.code is ErrorCode.LLM_INVALID_OUTPUT


def test_fenced_json_is_accepted() -> None:
    provider = FakeProvider("openai", ['```json\n{"value": 4}\n```'])
    assert ask(gateway(provider)).data == Answer(value=4)


def test_call_budget_exhaustion_stops_before_any_provider_is_contacted() -> None:
    provider = FakeProvider("openai")
    gw = gateway(provider, max_calls_per_job=0)
    with pytest.raises(AgentError) as exc:
        ask(gw)
    assert exc.value.info.code is ErrorCode.LLM_UNAVAILABLE
    assert "budget" in exc.value.info.message
    assert provider.prompts == []


def test_token_budget_exhaustion_blocks_the_second_call_only() -> None:
    provider = FakeProvider("openai", ['{"value": 1}', '{"value": 2}'])
    gw = gateway(provider, max_tokens_per_job=15)  # one call = 10 in + 5 out = 15
    assert ask(gw).data == Answer(value=1)
    with pytest.raises(AgentError) as exc:
        ask(gw)
    assert "budget" in exc.value.info.message
    assert exc.value.info.details["tokens"] == 15
    assert len(provider.prompts) == 1


def test_no_configured_key_is_unavailable_and_never_calls_a_provider() -> None:
    provider = FakeProvider("openai")
    gw = gateway(provider, keys={"openai": None})
    assert gw.available is False
    with pytest.raises(AgentError) as exc:
        ask(gw)
    assert exc.value.info.code is ErrorCode.LLM_UNAVAILABLE
    assert provider.prompts == []


def test_unusable_model_listing_is_skipped_and_the_next_provider_answers() -> None:
    empty = FakeProvider("anthropic", models=[])
    good = FakeProvider("openai", ['{"value": 8}'])
    response = ask(gateway(empty, good))
    assert response.data == Answer(value=8)
    assert empty.prompts == []

def test_http_413_preserves_status_and_request_bytes_in_gateway_diagnostics() -> None:
    provider = FakeProvider(
        "groq",
        [
            ProviderError(
                "invalid_request",
                "request too large",
                status_code=413,
                request_bytes=123456,
            )
        ],
    )
    gw = gateway(provider)

    with pytest.raises(AgentError) as exc:
        ask(gw)

    assert exc.value.info.code is ErrorCode.LLM_UNAVAILABLE
    assert exc.value.info.retryable is False
    assert exc.value.info.details["attempts"] == (
        "groq:invalid_request:http=413:bytes=123456"
    )