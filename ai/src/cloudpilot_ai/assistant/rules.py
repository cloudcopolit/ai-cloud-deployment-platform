"""What can be said without a language model: what is wrong, and the pages that fit."""

from __future__ import annotations

import json
from typing import Any

from cloudpilot_ai.assistant.contracts import Answer, Look, Note, Question, Step

_SAY_WHAT_IS_WRONG = {"alerts", "deployments", "overview"}


def _found(notes: list[Note], kind: str) -> dict[str, Any]:
    for note in reversed(notes):
        if note.look.kind == kind and not note.failed:
            data = json.loads(note.found)
            return data if isinstance(data, dict) else {}
    return {}


def without_a_model(question: Question, notes: list[Note]) -> Step:
    pages = next((note.pages for note in reversed(notes) if note.look.kind == "guide"), None)
    failed = _found(notes, "deployments").get("deployments", [])
    wrong = failed[0] if failed and failed[0].get("error_code") else None
    if pages is None:
        code = f"{wrong['error_code']} " if wrong else ""
        return Step(looks=(Look(kind="guide", text=f"{code}{question.text}"[:200]),))
    known = [str(alert["text"]) for alert in _found(notes, "alerts").get("open", [])]
    known += [
        f"{one['project']}, {one['environment']}: {one['text']}"
        for one in _found(notes, "overview").get("needs_a_look", [])
    ]
    if wrong:
        known.append(f"The last deployment did not work: {wrong.get('error')}")
    lines = ["No language model answers at the moment, so this is what is known without one."]
    lines += [f"- {text}" for text in known] or ["- Nothing is reported as wrong."]
    if pages:
        lines.append("The pages of the guide below fit your question.")
    return Step(
        answer=Answer(
            text="\n".join(lines),
            certainty="shown" if known else "unknown",
            because=[
                n.number for n in notes if n.look.kind in {"alerts", "deployments", "overview"}
            ],
            pages=list(pages),
            by_rules=True,
        )
    )
