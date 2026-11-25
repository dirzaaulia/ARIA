"""Zero-cost Hybrid Memory store combining pgvector cosine search (FastEmbed) + Postgres FTS."""

import asyncio
import logging
import uuid
from datetime import UTC, datetime

from fastembed import TextEmbedding
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from aria.domain.entities import MemoryEntry
from aria.infrastructure.persistence.models import MemoryEntryModel

logger = logging.getLogger("aria.memory")


class PgVectorMemoryRepo:
    """Implements MemoryStorePort using local FastEmbed ONNX embeddings ($0) + pgvector + tsvector."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        model_name: str = "BAAI/bge-small-en-v1.5",
    ) -> None:
        self._sf = session_factory
        self._model_name = model_name
        self._embedder: TextEmbedding | None = None

    def _get_embedder(self) -> TextEmbedding:
        if self._embedder is None:
            self._embedder = TextEmbedding(model_name=self._model_name)
        return self._embedder

    async def _embed(self, text_value: str) -> list[float] | None:
        def _run() -> list[float]:
            emb = self._get_embedder()
            return list(emb.embed([text_value]))[0].tolist()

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

    async def hybrid_search(self, workspace_id: str, query: str, limit: int = 5) -> list[MemoryEntry]:
        q_vec = await self._embed(query)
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
