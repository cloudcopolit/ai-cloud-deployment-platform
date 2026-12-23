"""The guide is complete and true to the code, and search finds what people ask for."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import httpx
import pytest
from cloudpilot_ai.contracts import ErrorCode
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.knowledge import embeddings, store
from app.knowledge.evaluate import evaluate
from app.knowledge.pages import FOLDER, ORDER, guide, parse
from app.models import KnowledgePassage
from tests.factories import headers_for, make_user

BACKEND = Path(__file__).resolve().parents[1]
QUESTIONS = json.loads((BACKEND / "tests/data/guide_questions.json").read_text(encoding="utf-8"))


# ───────────────────────── the guide ─────────────────────────
def codes_customers_meet() -> set[str]:
    """Every error code that this code writes into an analysis, a deployment or a step."""
    found = {str(code) for code in ErrorCode}
    inside = [*(BACKEND / "app").glob("deploy/*.py"), *(BACKEND / "app").glob("jobs/*.py")]
    inside += (BACKEND / "app").glob("servers/*.py")
    for file in inside:
        source = file.read_text(encoding="utf-8")
        found |= set(re.findall(r"fail\(\s*\"[A-Z_]+\",\s*\"([A-Z_]+)\"", source))
        found |= set(re.findall(r"error=\(\s*\"([A-Z_]+)\"", source))
        found |= set(re.findall(r"error_code\s*=\s*\"([A-Z_]+)\"", source))
        found |= set(re.findall(r"code=\"([A-Z_]+)\"", source))
        found |= set(re.findall(r"outcome\.code or \"([A-Z_]+)\"", source))
    for file in (BACKEND.parent / "go/internal/agent").glob("*_linux.go"):
        source = file.read_text(encoding="utf-8")
        for pattern in (r"step\(\"[A-Z_]+\", \"([A-Z_]+)\"", r"Code: \"([A-Z_]+)\""):
            found |= set(re.findall(pattern, source))
    return found


def test_every_error_a_customer_can_meet_is_explained() -> None:
    explained = {code for page in guide() for section in page.sections for code in section.codes}
    assert codes_customers_meet() - explained == set()


def test_the_guide_is_whole_and_its_links_lead_somewhere() -> None:
    assert {file.stem for file in FOLDER.glob("*.md")} == set(ORDER)
    anchors = {f"{p.slug}#{s.anchor}" for p in guide() for s in p.sections} | set(ORDER)
    everything = [(p.slug, s) for p in guide() for s in p.sections]
    assert len({(slug, s.anchor) for slug, s in everything}) == len(everything)
    for slug, section in everything:
        assert section.text, f"{slug}#{section.anchor} is empty"
        for target in re.findall(r"\]\(([^)]+)\)", section.text):
            if target == "/status":  # a page beside the guide
                continue
            to = target.replace(".md", "")
            assert to in anchors, f"{slug}#{section.anchor} links to {target}"


def test_codes_in_a_heading_are_taken_out_of_it() -> None:
    sections = "## A_B, C_D: it broke\n\nWhy.\n\n## Plain\n\nText.\n"
    page = parse("x", f"---\ntitle: T\nsummary: S: more\n---\n\n{sections}")
    assert page.summary == "S: more"
    first, second = page.sections
    assert (first.codes, first.heading, first.anchor) == (("A_B", "C_D"), "It broke", "it-broke")
    assert (second.codes, second.text) == ((), "Text.")


def test_pages_are_for_everybody_and_search_is_not(client: TestClient, db_session: Session) -> None:
    pages = client.get("/guide").json()
    assert [page["slug"] for page in pages] == list(ORDER)
    problems = client.get("/guide/problems").json()
    assert any("BUILD_FAILED" in section["codes"] for section in problems["sections"])
    assert client.get("/guide/nothing").status_code == 404
    assert client.get("/knowledge/search?q=backup").status_code == 401
    store.sync(db_session)
    h = headers_for(make_user(db_session))
    [first, *_] = client.get("/knowledge/search?q=what does RUNNER_LOST mean", headers=h).json()
    assert (first["page"], first["by_words"], first["by_meaning"]) == ("problems", True, False)


# ───────────────────────── the store ─────────────────────────
def test_only_what_changed_is_written(db_session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    pages = guide()
    total = sum(len(page.sections) for page in pages)
    db_session.execute(delete(KnowledgePassage))
    assert store.sync(db_session) == (total, 0)
    assert store.sync(db_session) == (0, 0)

    raw = (FOLDER / "cli.md").read_text(encoding="utf-8")
    changed = raw.replace("## Everyday commands", "## Every day").replace(
        "one step after", "a step after"
    )
    monkeypatch.setattr(store, "guide", lambda: (*pages[:-2], parse("cli", changed), pages[-1]))
    assert store.sync(db_session) == (2, 1)
    assert store.sync(db_session) == (0, 0)


def test_the_right_passage_is_among_the_first(db_session: Session) -> None:
    """Without a model for meanings. Questions in Arabic need one: the guide is in English."""
    store.sync(db_session)
    in_words = [q for q in QUESTIONS if not q.get("by_meaning_only")]
    result = evaluate(db_session, in_words)
    assert result.among / result.asked >= 0.95, result.missed
    assert result.first / result.asked >= 0.72
    # what the guide does not cover gets no answer rather than a wrong one
    assert result.invented == []


# ───────────────────────── meaning ─────────────────────────
CONCEPTS = {
    "backup": ("backup", "restore", "نسخة احتياطية"),
    "domain": ("domain", "dns", "دومين"),
    "money": ("cost", "price", "budget"),
}


@pytest.fixture
def meanings(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """A service that knows three things. Real models are compared with app.knowledge.evaluate."""
    asked: list[dict[str, Any]] = []

    def answer(url: str, *, json: dict[str, Any], headers: dict[str, str], **_: Any) -> Any:
        asked.append({"url": url, "headers": headers, **json})
        data = []
        for index, text in enumerate(json["input"]):
            vector = [
                float(sum(text.lower().count(word) for word in words))
                for words in CONCEPTS.values()
            ]
            data.append({"index": index, "embedding": [*vector, 0.1]})
        # an answer may come in any order
        return httpx.Response(200, json={"data": data[::-1]}, request=httpx.Request("POST", url))

    monkeypatch.setattr(embeddings.httpx, "post", answer)
    monkeypatch.setattr(settings, "embeddings_url", "http://models:80/v1/")
    monkeypatch.setattr(settings, "embeddings_model", "bge-m3")
    monkeypatch.setattr(settings, "embeddings_api_key", "key")
    return asked


def test_a_question_in_other_words_is_found_by_its_meaning(
    db_session: Session, meanings: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    store.sync(db_session)
    while store.embed_missing(db_session):
        pass
    assert db_session.scalars(select(KnowledgePassage.embedding_model).distinct()).all() == [
        "bge-m3"
    ]
    assert meanings[0]["url"] == "http://models:80/v1/embeddings"
    assert meanings[0]["headers"] == {"Authorization": "Bearer key"}
    assert max(len(call["input"]) for call in meanings) <= embeddings.AT_ONCE

    [first, *_] = store.search(db_session, "عايز أرجع نسخة احتياطية")
    assert (first.by_words, first.by_meaning) == (False, True)
    # several are equally close for this model
    assert "backup" in f"{first.passage.heading} {first.passage.text}".lower()
    # found both ways comes before found one way
    [first, *_] = store.search(db_session, "restore a backup")
    assert first.by_words
    assert first.by_meaning
    assert "backup" in f"{first.passage.heading} {first.passage.text}".lower()
    # passages of another model are not compared, and get new vectors
    monkeypatch.setattr(settings, "embeddings_model", "another")
    assert not any(f.by_meaning for f in store.search(db_session, "restore a backup"))
    assert store.embed_missing(db_session) == embeddings.AT_ONCE


def test_secrets_in_a_question_stay_here(meanings: list[dict[str, Any]]) -> None:
    embeddings.embed(["why is AKIAIOSFODNN7EXAMPLE refused"])
    assert "AKIAIOSFODNN7EXAMPLE" not in str(meanings)


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(500),
        httpx.Response(200, json={"data": []}),
        httpx.Response(200, json={"error": "no such model"}),
        httpx.Response(200, text="<html>"),
    ],
)
def test_search_goes_on_by_words_when_the_model_does_not_answer(
    db_session: Session,
    meanings: list[dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
    answer: httpx.Response,
) -> None:
    store.sync(db_session)
    answer.request = httpx.Request("POST", "http://models")
    monkeypatch.setattr(embeddings.httpx, "post", lambda *_, **__: answer)
    assert store.search(db_session, "restore a backup")[0].passage.anchor == "restore-a-backup"
