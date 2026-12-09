"""Provider capability declarations, prompt versioning, and data-handling policies (Phase 6)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ProviderCapabilities:
    name: str
    structured_mode: str  # "native_schema" | "json_object"
    max_context_tokens: int
    recommended_prompt_chars: int
    supports_local_airgap: bool = False
    default_avoid: tuple[str, ...] = ()


CAPABILITIES: dict[str, ProviderCapabilities] = {
    "groq": ProviderCapabilities(
        name="groq",
        structured_mode="json_object",
        max_context_tokens=32_768,
        recommended_prompt_chars=12_000,
        default_avoid=("audio", "whisper", "vision", "embedding", "guard", "speech"),
    ),
    "gemini": ProviderCapabilities(
        name="gemini",
        structured_mode="native_schema",
        max_context_tokens=1_000_000,
        recommended_prompt_chars=24_000,
        default_avoid=("embedding", "tts", "image", "live", "audio", "lite", "vision"),
    ),
    "openrouter": ProviderCapabilities(
        name="openrouter",
        structured_mode="json_object",
        max_context_tokens=128_000,
        recommended_prompt_chars=20_000,
    ),
    "anthropic": ProviderCapabilities(
        name="anthropic",
        structured_mode="native_schema",
        max_context_tokens=200_000,
        recommended_prompt_chars=24_000,
    ),
    "openai": ProviderCapabilities(
        name="openai",
        structured_mode="json_object",
        max_context_tokens=128_000,
        recommended_prompt_chars=24_000,
    ),
    "xai": ProviderCapabilities(
        name="xai",
        structured_mode="json_object",
        max_context_tokens=128_000,
        recommended_prompt_chars=24_000,
    ),
    "ollama": ProviderCapabilities(
        name="ollama",
        structured_mode="json_object",
        max_context_tokens=32_768,
        recommended_prompt_chars=12_000,
        supports_local_airgap=True,
    ),
}


def prompt_char_limit_for(provider: str | None, fallback: int = 24_000) -> int:
    if not provider:
        return fallback
    cap = CAPABILITIES.get(provider)
    return cap.recommended_prompt_chars if cap else fallback
