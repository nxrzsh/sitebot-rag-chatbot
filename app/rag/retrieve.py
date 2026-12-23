"""Finds the passages that may help answer a visitor's question.

Only passages of ready documents are searched. Ranking is hybrid: meaning search (cosine distance on
the vectors) and keyword search (full text, any of the words) each give a list, merged by reciprocal
rank fusion. Passages whose cosine similarity to the question is below the cutoff are then dropped:
"I do not have that information" is better than a poor passage. The search is an exact scan (no
approximate index), which is fast enough for the size of a small website.
"""
import asyncio
import re
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.rag.embedder import get_embedder

POOL = 20  # candidates taken from each of the two searches
FOLLOW_UP_MAX_WORDS = 5  # a question this short is searched together with the one before it
MAX_QUERY_CHARS = 1000
MAX_KEYWORDS = 30
RRF_K = 60

_WORD = re.compile(r"[^\W_]+", re.UNICODE)

_SQL = text(
    """
    WITH scoped AS MATERIALIZED (
        SELECT c.id, c.document_id, c.page, c.text, c.embedding, c.tsv, d.title
        FROM chunks c JOIN documents d ON d.id = c.document_id
        WHERE d.status = 'ready'
    ),
    by_meaning AS (
        SELECT id, row_number() OVER (ORDER BY embedding <=> CAST(:vector AS vector), id) AS rank
        FROM scoped WHERE :use_meaning ORDER BY embedding <=> CAST(:vector AS vector), id LIMIT :pool
    ),
    by_keyword AS (
        SELECT s.id, row_number() OVER (ORDER BY ts_rank_cd(s.tsv, k.query) DESC, s.id) AS rank
        FROM scoped s, (SELECT to_tsquery('english', :keywords) AS query) k
        WHERE :use_keyword AND s.tsv @@ k.query
        ORDER BY ts_rank_cd(s.tsv, k.query) DESC, s.id LIMIT :pool
    ),
    merged AS (
        SELECT COALESCE(m.id, k.id) AS id,
               COALESCE(1.0 / (:rrf + m.rank), 0) + COALESCE(1.0 / (:rrf + k.rank), 0) AS score
        FROM by_meaning m FULL OUTER JOIN by_keyword k ON k.id = m.id
    )
    SELECT s.id AS chunk_id, s.document_id, s.title, s.page, s.text,
           1 - (s.embedding <=> CAST(:vector AS vector)) AS similarity
    FROM merged JOIN scoped s ON s.id = merged.id
    ORDER BY merged.score DESC, s.id
    """
)


@dataclass(frozen=True)
class Passage:
    chunk_id: int
    document_id: int
    title: str
    page: int | None
    text: str
    similarity: float


async def find_passages(
    session: AsyncSession,
    *,
    question: str,
    previous_question: str | None = None,
    top_k: int | None = None,
    min_similarity: float | None = None,
    pool: int = POOL,
    mode: str = "hybrid",
) -> list[Passage]:
    """mode is "hybrid" (normal use), or "meaning" / "keyword" to use one search alone (for evaluation)."""
    if mode not in ("hybrid", "meaning", "keyword"):
        raise ValueError(f"Unknown search mode: {mode}")
    query = _query_text(question, previous_question)
    if not query:
        return []
    top_k = settings.RAG_TOP_PASSAGES if top_k is None else top_k
    min_similarity = settings.RAG_MIN_SIMILARITY if min_similarity is None else min_similarity

    vector = await asyncio.to_thread(get_embedder().embed_query, query)
    keywords = " | ".join(w[:40] for w in _WORD.findall(query.lower())[:MAX_KEYWORDS])
    rows = await session.execute(
        _SQL,
        {
            "vector": "[" + ",".join(repr(x) for x in vector) + "]",
            "keywords": keywords,
            "pool": pool,
            "rrf": RRF_K,
            "use_meaning": mode != "keyword",
            "use_keyword": mode != "meaning",
        },
    )
    passages = [Passage(**row._mapping) for row in rows]
    return [p for p in passages if p.similarity >= min_similarity][:top_k]


def _query_text(question: str, previous_question: str | None) -> str:
    question = " ".join(question.split())[:MAX_QUERY_CHARS]
    if not question:
        return ""
    if previous_question and len(question.split()) <= FOLLOW_UP_MAX_WORDS:
        return (" ".join(previous_question.split())[:MAX_QUERY_CHARS] + " " + question)[:MAX_QUERY_CHARS]
    return question
