from collections.abc import Callable
from datetime import datetime
from typing import Any

from sqlalchemy import Computed, DateTime, Float, Index, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import ARRAY, TSVECTOR
from sqlalchemy.dialects.postgresql.base import ischema_names
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import UserDefinedType

from app.db.base import Base
from app.models.type import UUIDPrimaryKeyMixin


class Vector(UserDefinedType[list[float]]):
    """pgvector's type, as much of it as is used here. Without a fixed length: another model may
    have another one, and only vectors of the same model are ever compared."""

    cache_ok = True

    def get_col_spec(self, **_: Any) -> str:
        return "vector"

    def bind_processor(self, dialect: Any) -> Callable[[list[float] | None], str | None]:
        return lambda value: None if value is None else str([float(x) for x in value])

    def result_processor(
        self, dialect: Any, coltype: Any
    ) -> Callable[[str | None], list[float] | None]:
        return lambda value: None if value is None else [float(x) for x in value[1:-1].split(",")]

    class comparator_factory(UserDefinedType.Comparator[list[float]]):
        def distance(self, other: list[float]) -> Any:
            return self.op("<=>", return_type=Float())(other)


ischema_names["vector"] = Vector  # what a migration check finds in the database


class KnowledgePassage(UUIDPrimaryKeyMixin, Base):
    """A section of a page that can be found by its words and, when an embedding model is
    configured, by its meaning."""

    __tablename__ = "knowledge_passages"
    __table_args__ = (
        UniqueConstraint("source", "anchor", name="uq_knowledge_passages_source_anchor"),
        Index("ix_knowledge_passages_words", "words", postgresql_using="gin"),
    )

    source: Mapped[str] = mapped_column(String(100))  # guide/<page>
    anchor: Mapped[str] = mapped_column(String(200))
    position: Mapped[int]
    title: Mapped[str] = mapped_column(String(200))  # of the page
    heading: Mapped[str] = mapped_column(String(200))
    text: Mapped[str] = mapped_column(Text)
    codes: Mapped[list[str]] = mapped_column(ARRAY(String(64)), default=list, server_default="{}")
    content_hash: Mapped[str] = mapped_column(String(64))
    # English word forms; words of other languages and names stay as they are
    words: Mapped[Any] = mapped_column(
        TSVECTOR,
        Computed(
            "setweight(to_tsvector('english'::regconfig, heading), 'A') || "
            "setweight(to_tsvector('english'::regconfig, title), 'B') || "
            "setweight(to_tsvector('english'::regconfig, text), 'D')",
            persisted=True,
        ),
    )
    embedding: Mapped[list[float] | None] = mapped_column(Vector())
    embedding_model: Mapped[str | None] = mapped_column(String(128))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
