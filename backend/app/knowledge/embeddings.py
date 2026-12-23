"""Meaning as numbers, from any service that speaks OpenAI's embeddings format: a hosted one, or a
model of our own behind Text Embeddings Inference or Ollama. Only passages of the guide and
questions are sent, with secrets removed from the questions."""

from __future__ import annotations

import httpx
from cloudpilot_ai.analysis.secrets import redact

from app.core.config import settings
from app.core.errors import UpstreamError

AT_ONCE = 32


def model() -> str | None:
    """The configured model; None: search goes by words only."""
    return settings.embeddings_model if settings.embeddings_url else None


def embed(texts: list[str], *, timeout_s: float = 30) -> list[list[float]]:
    key = settings.embeddings_api_key
    try:
        answer = httpx.post(
            f"{str(settings.embeddings_url).rstrip('/')}/embeddings",
            json={"model": settings.embeddings_model, "input": [redact(text) for text in texts]},
            headers={"Authorization": f"Bearer {key}"} if key else {},
            timeout=timeout_s,
        ).raise_for_status()
        rows = sorted(answer.json()["data"], key=lambda row: row["index"])
        vectors = [[float(x) for x in row["embedding"]] for row in rows]
    except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
        # the message of an HTTP error can hold the address, never the key
        raise UpstreamError(f"The embedding model did not answer ({type(exc).__name__}).") from None
    if len(vectors) != len(texts) or len({len(vector) for vector in vectors}) != 1:
        raise UpstreamError("The embedding model gave another number of answers than questions.")
    return vectors
