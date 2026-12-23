"""Multi-provider LLM gateway (implements ports.LLMGateway).

- Providers are tried in LLM_PROVIDER_PRIORITY order; a provider error (auth, rate limit,
  timeout, outage, refusal) falls through to the next one.
- Every prompt is redacted here, at the boundary, before it leaves the process.
- Output must validate against the caller's schema; one repair attempt, then LLM_INVALID_OUTPUT.
- A per-job budget caps calls and tokens. Usage (never prompts) is accounted for the trace.
- A provider without an API key is never called; health reports it as MOCKED-ONLY.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from pydantic import BaseModel, ValidationError

from cloudpilot_ai.analysis.secrets import redact
from cloudpilot_ai.contracts import ErrorCode, Stage, Usage
from cloudpilot_ai.errors import AgentError
from cloudpilot_ai.llm.providers import (
    AnthropicProvider,
    Completion,
    GeminiProvider,
    Provider,
    ProviderError,
    groq_provider,
    ollama_provider,
    openai_provider,
    openrouter_provider,
    parse_json,
    xai_provider,
)
from cloudpilot_ai.ports import LLMResponse

KNOWN_PROVIDERS = ("groq", "anthropic", "openai", "gemini", "xai", "openrouter", "ollama")
DEFAULT_PROVIDER_PRIORITY = ("anthropic", "groq", "openai", "gemini", "xai")
MAX_PROMPT_CHARS = 24_000
MODEL_CACHE_S = 600

FACTORIES: dict[str, Callable[[str], Provider]] = {
    "groq": lambda key: groq_provider(key),
    "anthropic": lambda key: AnthropicProvider(key),
    "openai": lambda key: openai_provider(key),
    "gemini": lambda key: GeminiProvider(key),
    "xai": lambda key: xai_provider(key),
    "openrouter": lambda key: openrouter_provider(key),
    "ollama": lambda key: ollama_provider(
        key if key.startswith("http") else "http://localhost:11434/v1"
    ),
}


@dataclass(frozen=True)
class GatewayConfig:
    priority: list[str]
    keys: Mapping[str, str | None]  # provider -> API key (values never logged or returned)
    model_overrides: Mapping[str, str | None] = field(default_factory=dict)
    prices: Mapping[str, tuple[float, float]] = field(default_factory=dict)  # $ per 1M in/out
    max_calls_per_job: int = 6
    max_tokens_per_job: int = 60_000
    fallback_on_invalid_output: bool = False

    @staticmethod
    def parse_priority(value: str | None) -> list[str]:
        names = [p.strip().lower() for p in (value or "").split(",") if p.strip()]
        ordered = [p for p in names if p in KNOWN_PROVIDERS]
        return ordered or list(DEFAULT_PROVIDER_PRIORITY)


@dataclass(frozen=True)
class CallRecord:
    """One call to one provider, for accounting. No prompt and no answer."""

    task: str
    provider: str
    model: str | None  # None: the provider did not even list its models
    outcome: str  # ok, or the kind of error
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float | None = None  # None: no price is configured
    latency_ms: int = 0


@dataclass
class ProviderStatus:
    """One row of the provider table. Safe to show: no keys, no prompts."""

    provider: str
    mode: str  # REAL | MOCKED-ONLY
    configured: bool
    reachable: bool | None = None
    models_listed: int | None = None
    chosen_model: str | None = None
    latency_ms: int | None = None
    error: str | None = None


class MultiProviderGateway:
    def __init__(
        self,
        config: GatewayConfig,
        *,
        factories: Mapping[str, Callable[[str], Provider]] | None = None,
        clock: Callable[[], float] = time.monotonic,
        on_call: Callable[[CallRecord], None] | None = None,
    ) -> None:
        self._config = config
        self._on_call = on_call
        self._factories = factories or FACTORIES
        self._clock = clock
        self._providers: dict[str, Provider] = {}
        self._models: dict[str, tuple[str | None, float]] = {}
        self._lock = threading.Lock()
        self._usage = Usage()
        self.last_provider: str | None = None

    # ───────────────────────── configuration ─────────────────────────
    @property
    def configured(self) -> list[str]:
        return [p for p in self._config.priority if self._config.keys.get(p)]

    @property
    def available(self) -> bool:
        return bool(self.configured)

    def _provider(self, name: str) -> Provider:
        with self._lock:
            if name not in self._providers:
                key = self._config.keys.get(name)
                if not key:
                    raise ProviderError("auth", f"{name} has no API key.")
                self._providers[name] = self._factories[name](key)
            return self._providers[name]

    def _model(self, name: str) -> str:
        with self._lock:
            cached = self._models.get(name)
            if cached and cached[1] > self._clock():
                if cached[0] is None:
                    raise ProviderError("invalid_request", f"{name} lists no usable model.")
                return cached[0]
        provider = self._provider(name)
        chosen = provider.choose_model(
            provider.list_models(), self._config.model_overrides.get(name)
        )
        with self._lock:
            self._models[name] = (chosen, self._clock() + MODEL_CACHE_S)
        if chosen is None:
            raise ProviderError("invalid_request", f"{name} lists no usable model.")
        return chosen

    # ───────────────────────── budget + usage ─────────────────────────
    def usage(self) -> Usage:
        with self._lock:
            return self._usage.model_copy()

    def _check_budget(self) -> None:
        with self._lock:
            u = self._usage
            if u.calls >= self._config.max_calls_per_job or (
                u.input_tokens + u.output_tokens >= self._config.max_tokens_per_job
            ):
                raise AgentError.of(
                    ErrorCode.LLM_UNAVAILABLE,
                    "The language-model budget for this job is used up.",
                    stage=Stage.ANALYZE,
                    calls=u.calls,
                    tokens=u.input_tokens + u.output_tokens,
                )

    def _cost(self, provider: str, input_tokens: int, output_tokens: int) -> float | None:
        price = self._config.prices.get(provider)
        if price is None:
            return None
        return input_tokens / 1e6 * price[0] + output_tokens / 1e6 * price[1]

    def _tell(
        self,
        task: str,
        provider: str,
        model: str | None,
        outcome: str,
        completion: Completion | None = None,
    ) -> None:
        if self._on_call is None:
            return
        tokens = (completion.input_tokens, completion.output_tokens) if completion else (0, 0)
        cost = self._cost(provider, *tokens) if completion else None
        latency = completion.latency_ms if completion else 0
        self._on_call(CallRecord(task, provider, model, outcome, *tokens, cost, latency))

    def _record(
        self, provider: str, model: str, input_tokens: int, output_tokens: int, latency_ms: int
    ) -> None:
        added = self._cost(provider, input_tokens, output_tokens)
        with self._lock:
            u = self._usage
            cost = u.cost_usd if added is None else (u.cost_usd or 0.0) + added
            self._usage = Usage(
                provider=provider,
                model=model,
                calls=u.calls + 1,
                input_tokens=u.input_tokens + input_tokens,
                output_tokens=u.output_tokens + output_tokens,
                cost_usd=round(cost, 6) if cost is not None else None,
                latency_ms=u.latency_ms + latency_ms,
            )

    # ───────────────────────── completion ─────────────────────────

    def complete_json(
        self, *, task: str, system: str, user: str, schema: type[BaseModel]
    ) -> LLMResponse:
        if not self.available:
            raise AgentError.of(
                ErrorCode.LLM_UNAVAILABLE, "No language-model provider is configured."
            )

        system_text = redact(system)
        user_text = redact(user)[:MAX_PROMPT_CHARS]
        failures: list[str] = []
        retryable_failures: list[bool] = []
        last_invalid_error: AgentError | None = None

        def record_failure(name: str, exc: ProviderError) -> None:
            detail = f"{name}:{exc.kind}"
            if exc.status_code is not None:
                detail += f":http={exc.status_code}"
            if exc.request_bytes is not None:
                detail += f":bytes={exc.request_bytes}"
            failures.append(detail)
            retryable_failures.append(exc.kind in {"timeout", "unavailable", "rate_limit"})

        for name in self.configured:
            try:
                model = self._model(name)
            except ProviderError as exc:
                record_failure(name, exc)
                self._tell(task, name, None, exc.kind)
                continue

            prompt = user_text

            for attempt in (1, 2):  # second attempt = one error-informed repair
                self._check_budget()

                try:
                    completion = self._provider(name).complete(
                        model, system=system_text, user=prompt, schema=schema
                    )
                except ProviderError as exc:
                    record_failure(name, exc)
                    self._tell(task, name, model, exc.kind)

                    if exc.kind == "invalid_output" and attempt == 1:
                        prompt = user_text + REPAIR_NOTE
                        continue

                    if exc.kind == "invalid_output":
                        last_invalid_error = AgentError.of(
                            ErrorCode.LLM_INVALID_OUTPUT,
                            f"{name} output failed validation after one repair attempt: {exc}",
                            stage=Stage.VALIDATE_REPORT,
                        )
                        break

                    break  # try the next provider

                self._record(
                    name,
                    model,
                    completion.input_tokens,
                    completion.output_tokens,
                    completion.latency_ms,
                )

                try:
                    data = completion.parsed or parse_json(completion.text, schema)
                    data = schema.model_validate(data.model_dump())

                except ProviderError as exc:
                    failures.append(f"{name}:invalid_output")
                    self._tell(task, name, model, "invalid_output", completion)

                    if attempt == 1:
                        prompt = user_text + REPAIR_NOTE + f" Validation hint: {str(exc)[:180]}"
                        continue

                    last_invalid_error = AgentError.of(
                        ErrorCode.LLM_INVALID_OUTPUT,
                        f"{name} output failed validation after one repair attempt: {exc}",
                        stage=Stage.VALIDATE_REPORT,
                    )
                    if not self._config.fallback_on_invalid_output:
                        raise last_invalid_error from None
                    break

                except ValidationError as exc:
                    failures.append(f"{name}:schema_validation")
                    self._tell(task, name, model, "invalid_output", completion)
                    error_summary = "; ".join(
                        f"location={'.'.join(str(part) for part in error['loc'])}, "
                        f"type={error['type']}"
                        for error in exc.errors(include_input=False)
                    )

                    if attempt == 1:
                        prompt = user_text + REPAIR_NOTE + f" Schema errors: {error_summary[:180]}"
                        continue

                    last_invalid_error = AgentError.of(
                        ErrorCode.LLM_INVALID_OUTPUT,
                        f"{name} output failed schema validation after one repair "
                        f"attempt: {error_summary[:300]}",
                        stage=Stage.VALIDATE_REPORT,
                    )
                    if not self._config.fallback_on_invalid_output:
                        raise last_invalid_error from None
                    break

                self._tell(task, name, model, "ok", completion)
                with self._lock:
                    self.last_provider = name
                return LLMResponse(data=data, usage=self.usage())

        if last_invalid_error is not None and not retryable_failures:
            raise last_invalid_error

        raise AgentError.of(
            ErrorCode.LLM_UNAVAILABLE,
            "Every configured language-model provider failed.",
            stage=Stage.ANALYZE,
            retryable=any(retryable_failures),
            attempts=";".join(failures)[:255],
        )

    # ───────────────────────── health ─────────────────────────
    def health(self) -> list[ProviderStatus]:
        rows = []
        for name in self._config.priority:
            if not self._config.keys.get(name):
                rows.append(
                    ProviderStatus(
                        name, "MOCKED-ONLY", configured=False, error="no API key configured"
                    )
                )
                continue
            started = self._clock()
            try:
                provider = self._provider(name)
                models = provider.list_models()
                chosen = provider.choose_model(models, self._config.model_overrides.get(name))
                rows.append(
                    ProviderStatus(
                        name,
                        "REAL",
                        configured=True,
                        reachable=True,
                        models_listed=len(models),
                        chosen_model=chosen,
                        latency_ms=int((self._clock() - started) * 1000),
                        error=None if chosen else "no usable model listed",
                    )
                )
            except ProviderError as exc:
                rows.append(
                    ProviderStatus(
                        name, "REAL", configured=True, reachable=False, error=f"{exc.kind}: {exc}"
                    )
                )
        return rows


REPAIR_NOTE = (
    "\n\nYour previous answer was not valid JSON for the required schema. Return only one JSON "
    "object with exactly the required fields."
)
