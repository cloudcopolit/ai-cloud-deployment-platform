"""`python -m app.knowledge.evaluate <questions.json>`: how often the right passage is among the
first ones. Run it before another embedding model is used, or the guide is rewritten."""

from __future__ import annotations

import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.knowledge.store import search


@dataclass
class Result:
    asked: int = 0
    first: int = 0  # the first passage answers the question
    among: int = 0  # one of the first three does
    missed: list[str] = field(default_factory=list)
    invented: list[str] = field(default_factory=list)  # answers to what the guide does not cover


def evaluate(db: Session, questions: Sequence[dict[str, Any]]) -> Result:
    result = Result()
    for question in questions:
        found = [
            f"{f.passage.source.removeprefix('guide/')}#{f.passage.anchor}"
            for f in search(db, question["ask"], limit=3)
        ]
        wanted = set(question["answer"])
        if not wanted:
            if found:
                result.invented.append(f"{question['ask']} -> {found[0]}")
            continue
        result.asked += 1
        result.first += bool(found) and found[0] in wanted
        if wanted & set(found):
            result.among += 1
        else:
            result.missed.append(f"{question['ask']} -> {', '.join(found) or 'nothing'}")
    return result


if __name__ == "__main__":  # pragma: no cover
    with SessionLocal() as db:
        found = evaluate(db, json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")))
    print(f"first {found.first}/{found.asked}, among three {found.among}/{found.asked}")
    for line in [*found.missed, *(f"invented: {x}" for x in found.invented)]:
        print(" ", line)
