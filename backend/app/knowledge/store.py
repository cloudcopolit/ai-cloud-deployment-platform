"""The passages in PostgreSQL: kept in step with the guide, found by words and by meaning.

Both searches rank for themselves, and what is high in either comes first (reciprocal rank
fusion): words find names and error codes, meaning finds a question that uses other words or
another language."""

from __future__ import annotations

import hashlib
import logging
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from app.core.errors import UpstreamError
from app.knowledge import embeddings
from app.knowledge.pages import guide
from app.models import KnowledgePassage as Passage

logger = logging.getLogger("cloudpilot.knowledge")

CANDIDATES = 20
RRF = 60  # the usual constant: how much the very first places count more
FAR = 0.65  # cosine distance from which a passage is about something else


# ───────────────────────── keeping it in step ─────────────────────────
@dataclass(frozen=True)
class _Wanted:
    source: str
    anchor: str
    position: int
    title: str
    heading: str
    text: str
    codes: tuple[str, ...]

    @property
    def content_hash(self) -> str:
        parts = (self.title, self.heading, self.text, ",".join(self.codes))
        return hashlib.sha256("\0".join(parts).encode()).hexdigest()


def _wanted() -> Iterator[_Wanted]:
    for page in guide():
        for position, section in enumerate(page.sections):
            yield _Wanted(
                source=f"guide/{page.slug}",
                anchor=section.anchor,
                position=position,
                title=page.title,
                heading=section.heading,
                text=section.text,
                codes=section.codes,
            )


def sync(db: Session) -> tuple[int, int]:
    """Bring the passages in step with the guide of this version. Returns how many were written
    and how many went away. Safe to run at any time and by several processes."""
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext('knowledge'))"))
    there = {(p.source, p.anchor): p for p in db.scalars(select(Passage))}
    written = 0
    for wanted in _wanted():
        passage = there.pop((wanted.source, wanted.anchor), None)
        if passage is not None and passage.content_hash == wanted.content_hash:
            passage.position = wanted.position
            continue
        if passage is None:
            passage = Passage(source=wanted.source, anchor=wanted.anchor)
            db.add(passage)
        passage.position, passage.title = wanted.position, wanted.title
        passage.heading, passage.text = wanted.heading, wanted.text
        passage.codes, passage.content_hash = list(wanted.codes), wanted.content_hash
        passage.embedding = passage.embedding_model = None
        passage.updated_at = datetime.now(UTC)
        written += 1
    gone = [passage.id for passage in there.values()]
    if gone:
        db.execute(delete(Passage).where(Passage.id.in_(gone)))
    db.commit()
    return written, len(gone)


def embed_missing(db: Session) -> int:
    """Give passages without a vector of the configured model one. Returns how many got it."""
    model = embeddings.model()
    if model is None:
        return 0
    passages = db.scalars(
        select(Passage)
        .where(Passage.embedding_model.is_distinct_from(model))
        .order_by(Passage.id)
        .limit(embeddings.AT_ONCE)
        .with_for_update(skip_locked=True)
    ).all()
    if passages:
        vectors = embeddings.embed([f"{p.title}. {p.heading}\n{p.text}" for p in passages])
        for passage, vector in zip(passages, vectors, strict=True):
            passage.embedding, passage.embedding_model = vector, model
    db.commit()
    return len(passages)


# ───────────────────────── finding ─────────────────────────
@dataclass(frozen=True)
class Found:
    passage: Passage
    by_words: bool
    by_meaning: bool


# BM25 over the lexemes PostgreSQL keeps: a word that few passages have says more than one that
# many have, which ts_rank does not know. A word in the heading counts as five in the text.
_BM25 = text(
    """
    WITH asked AS (
        SELECT DISTINCT unnest(tsvector_to_array(to_tsvector('english', :question))) AS word
    ), every AS (
        SELECT id, words, length(words)::float AS size FROM knowledge_passages
    ), whole AS (
        SELECT count(*)::float AS passages, avg(size) AS usual FROM every
    ), hits AS (
        SELECT every.id, every.size, found.lexeme AS word,
            (SELECT sum(CASE weight WHEN 'A' THEN 5.0 WHEN 'B' THEN 2.0 ELSE 1.0 END)
             FROM unnest(found.weights) AS weight) AS times
        FROM every
        CROSS JOIN LATERAL unnest(every.words) AS found
        JOIN asked ON asked.word = found.lexeme
    ), rare AS (
        SELECT word, ln(1 + (passages - count(*) + 0.5) / (count(*) + 0.5)) AS says
        FROM hits CROSS JOIN whole GROUP BY word, passages
    )
    SELECT hits.id
    FROM hits JOIN rare USING (word) CROSS JOIN whole
    GROUP BY hits.id
    HAVING sum(rare.says) >= :least
    ORDER BY sum(rare.says * hits.times * 2.2 / (hits.times + 1.2 * (0.25 + 0.75 * size / usual)))
        DESC, hits.id
    LIMIT :most
    """
)
LEAST = 2.0  # what the shared words have to say together before a passage counts as an answer


def _by_words(db: Session, question: str) -> list[Passage]:
    ids = db.scalars(_BM25, {"question": question, "least": LEAST, "most": CANDIDATES}).all()
    passages = {p.id: p for p in db.scalars(select(Passage).where(Passage.id.in_(ids)))}
    return [passages[id_] for id_ in ids]


def _by_meaning(db: Session, question: str) -> list[Passage]:
    model = embeddings.model()
    if model is None:
        return []
    try:
        [vector] = embeddings.embed([question], timeout_s=3)
    except UpstreamError as exc:
        logger.warning("search goes on by words only: %s", exc.message)
        return []
    # exact: with a few thousand passages an index would only cost accuracy
    distance = Passage.embedding.distance(vector)
    return list(
        db.scalars(
            select(Passage)
            .where(Passage.embedding_model == model, distance < FAR)
            .order_by(distance, Passage.source, Passage.anchor)
            .limit(CANDIDATES)
        )
    )


def search(db: Session, question: str, *, limit: int = 5) -> list[Found]:
    """The passages that answer a question best; none when nothing fits."""
    asked = question.strip()[:500]
    codes = re.findall(r"[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+|^[A-Z]{6,}$", asked)
    exact = db.scalars(select(Passage).where(Passage.codes.overlap(codes))).all() if codes else []
    words, meaning = _by_words(db, asked), _by_meaning(db, asked)
    points: dict[object, float] = {passage.id: 1.0 for passage in exact}
    for ranked in (words, meaning):
        for place, passage in enumerate(ranked):
            points[passage.id] = points.get(passage.id, 0) + 1 / (RRF + place)
    passages = {p.id: p for p in (*exact, *words, *meaning)}
    in_words, in_meaning = {p.id for p in (*exact, *words)}, {p.id for p in meaning}
    best = sorted(passages, key=lambda id_: -points[id_])[:limit]
    return [Found(passages[id_], id_ in in_words, id_ in in_meaning) for id_ in best]
