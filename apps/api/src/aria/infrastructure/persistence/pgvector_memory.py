"""Zero-cost Hybrid Memory store supporting pgvector+FTS and Embedded SQLite vector+lexical."""

import asyncio
import logging
import math
import uuid
from datetime import UTC, datetime

from fastembed import TextEmbedding
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from aria.domain.entities import MemoryEntry
from aria.infrastructure.persistence.models import MemoryEntryModel

logger = logging.getLogger("aria.memory")


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na <= 0.0 or nb <= 0.0:
        return 0.0
    return max(0.0, dot / (na * nb))


def _lexical_overlap(query: str, title: str, content: str) -> float:
    q_terms = {t for t in query.lower().split() if t}
    if not q_terms:
        return 0.0
    hay = f"{title} {content}".lower()
    hits = sum(1 for t in q_terms if t in hay)
    return hits / len(q_terms)


class PgVectorMemoryRepo:
    """Implements MemoryStorePort using local FastEmbed ONNX ($0) on PostgreSQL or SQLite."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        model_name: str = "BAAI/bge-small-en-v1.5",
        *,
        is_sqlite: bool = False,
    ) -> None:
        self._sf = session_factory
        self._model_name = model_name
        self._is_sqlite = is_sqlite
        self._embedder: TextEmbedding | None = None

    def _get_embedder(self) -> TextEmbedding:
        if self._embedder is None:
            self._embedder = TextEmbedding(model_name=self._model_name)
        return self._embedder

    async def _embed(self, text_value: str) -> list[float] | None:
        def _run() -> list[float]:
            emb = self._get_embedder()
            return next(iter(emb.embed([text_value]))).tolist()

        try:
            return await asyncio.to_thread(_run)
        except Exception as exc:
            logger.warning("FastEmbed unavailable, falling back to lexical FTS: %s", exc)
            return None

    async def save_finding(
        self, workspace_id: str, title: str, content: str, tags: tuple[str, ...]
    ) -> MemoryEntry:
        entry_id = uuid.uuid4().hex[:16]
        vec = await self._embed(f"{title}\n{content}")
        now = datetime.now(UTC)
        async with self._sf() as s:
            s.add(
                MemoryEntryModel(
                    id=entry_id,
                    workspace_id=workspace_id,
                    title=title,
                    content=content,
                    tags=list(tags),
                    verified=True,
                    embedding=vec,
                    created_at=now,
                )
            )
            await s.commit()
        return MemoryEntry(
            id=entry_id,
            workspace_id=workspace_id,
            title=title,
            content=content,
            tags=tags,
            verified=True,
            score=1.0,
            created_at=now,
        )

    async def _hybrid_search_sqlite(
        self, workspace_id: str, query: str, q_vec: list[float] | None, limit: int
    ) -> list[MemoryEntry]:
        stmt = (
            select(MemoryEntryModel)
            .where(MemoryEntryModel.workspace_id == workspace_id, MemoryEntryModel.verified.is_(True))
            .order_by(desc(MemoryEntryModel.created_at))
            .limit(400)
        )
        async with self._sf() as s:
            rows = (await s.execute(stmt)).scalars().all()
        scored: list[tuple[float, MemoryEntryModel]] = []
        for m in rows:
            lex = _lexical_overlap(query, m.title, m.content)
            emb = m.embedding if isinstance(m.embedding, list) else []
            vec_score = _cosine_similarity(q_vec, [float(v) for v in emb]) if q_vec and emb else 0.0
            total = vec_score * 0.7 + lex * 0.3 if q_vec else lex
            scored.append((round(total, 4), m))
        scored.sort(key=lambda item: (item[0], item[1].created_at), reverse=True)
        return [
            MemoryEntry(
                id=m.id,
                workspace_id=m.workspace_id,
                title=m.title,
                content=m.content,
                tags=tuple(m.tags or []),
                verified=bool(m.verified),
                score=sc,
                created_at=m.created_at,
            )
            for sc, m in scored[:limit]
        ]

    async def hybrid_search(self, workspace_id: str, query: str, limit: int = 5) -> list[MemoryEntry]:
        q_vec = await self._embed(query)
        if self._is_sqlite:
            return await self._hybrid_search_sqlite(workspace_id, query, q_vec, limit)

        fts_vec = func.to_tsvector("english", MemoryEntryModel.title + " " + MemoryEntryModel.content)
        fts_rank = func.coalesce(func.ts_rank(fts_vec, func.plainto_tsquery("english", query)), 0.0)
        if q_vec is not None:
            vec_sim = func.coalesce(1.0 - MemoryEntryModel.embedding.cosine_distance(q_vec), 0.0)
            score_expr = (vec_sim * 0.7 + fts_rank * 0.3).label("hybrid_score")
        else:
            score_expr = fts_rank.label("hybrid_score")

        stmt = (
            select(MemoryEntryModel, score_expr)
            .where(MemoryEntryModel.workspace_id == workspace_id, MemoryEntryModel.verified.is_(True))
            .order_by(desc(score_expr), desc(MemoryEntryModel.created_at))
            .limit(limit)
        )
        async with self._sf() as s:
            rows = (await s.execute(stmt)).all()

        return [
            MemoryEntry(
                id=m.id,
                workspace_id=m.workspace_id,
                title=m.title,
                content=m.content,
                tags=tuple(m.tags or []),
                verified=bool(m.verified),
                score=round(float(score or 0.0), 4),
                created_at=m.created_at,
            )
            for m, score in rows
        ]
