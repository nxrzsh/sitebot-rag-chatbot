"""Measures document search on an invented bicycle shop and an invented question set.

    DATABASE_URL=postgresql+asyncpg://.../sitebot_eval python -m evaluation.run --real

Without --real it uses the model-free stand-in (what the tests run); quote only the --real numbers.
The database must be migrated, empty, and named *_test or *_eval: the run adds documents and
removes them again.

hit@1, hit@3, MRR  answerable questions: how high the right document's passage comes
kept               answerable questions that still get a passage from the right document at the cutoff
abstained          unanswerable questions that get no passage at all, so no model call is made
leaks              passages from a replaced or deleted version of a document; must be 0
"""
import argparse
import asyncio
import json
import sys
from pathlib import Path

from sqlalchemy import delete, func, select

import evaluation._env  # noqa: F401  (must come before the app imports)
from app.config import settings
from app.db import SessionLocal, engine
from app.models import Document
from app.rag.embedder import FastEmbedEmbedder, set_embedder
from app.rag.ingest import ingest_document
from app.rag.retrieve import find_passages

DATA = Path(__file__).resolve().parent
CUTOFFS = (0.45, 0.5, 0.55, 0.6, 0.65, 0.7)
# Old versions that must never surface: one is replaced by the real file, one is deleted.
REPLACED = ("repairs.md", b"# Repairs\n\nOUTDATED-MARKER A basic tune-up costs 9 dollars.")
DELETED = ("old-hire.md", b"# Bicycle hire\n\nOUTDATED-MARKER Tandems cost 1 dollar a day.")


def first_rank(expected: str, ranked: list[str]) -> int | None:
    return next((place for place, key in enumerate(ranked, start=1) if key == expected), None)


def scores(ranks: list[int | None]) -> dict:
    n = len(ranks) or 1
    return {
        "hit1": sum(r == 1 for r in ranks) / n,
        "hit3": sum(r is not None and r <= 3 for r in ranks) / n,
        "mrr": sum(1 / r for r in ranks if r) / n,
    }


async def _add(file_name: str, data: bytes) -> int:
    async with SessionLocal() as session:
        document = Document(
            title=file_name.rsplit(".", 1)[0], file_name=file_name, file_format="md", file_size=len(data), content=data
        )
        session.add(document)
        await session.commit()
    await ingest_document(document.id)
    return document.id


async def run() -> dict:
    questions = json.loads((DATA / "questions.json").read_text())
    async with SessionLocal() as session:
        if (await session.execute(select(func.count()).select_from(Document))).scalar_one():
            raise RuntimeError("The evaluation database already holds documents; use an empty one.")
    try:
        await _add(*REPLACED)
        doomed = await _add(*DELETED)
        for path in sorted((DATA / "corpus").glob("*.md")):
            await _add(path.name, path.read_bytes())
        async with SessionLocal() as session:
            await session.delete(await session.get(Document, doomed))
            await session.commit()
        return await _measure(questions)
    finally:
        async with SessionLocal() as session:
            await session.execute(delete(Document))
            await session.commit()


async def _measure(questions: dict) -> dict:
    answerable, unanswerable = questions["answerable"], questions["unanswerable"]
    leaks = 0
    async with SessionLocal() as session:

        async def search(question: str, mode: str = "hybrid"):
            nonlocal leaks
            found = await find_passages(session, question=question, mode=mode, min_similarity=-1, top_k=20)
            leaks += sum("OUTDATED-MARKER" in p.text for p in found)
            return found

        modes = {}
        for mode in ("hybrid", "meaning", "keyword"):
            ranks = [first_rank(key, [p.title for p in await search(q, mode)]) for q, key in answerable]
            modes[mode] = scores(ranks)

        with_answer = [(key, await search(q)) for q, key in answerable]
        without = [await search(q) for q in unanswerable]

    cutoffs = {}
    for cutoff in sorted({*CUTOFFS, settings.RAG_MIN_SIMILARITY}):
        def passing(found):
            return [p for p in found if p.similarity >= cutoff][: settings.RAG_TOP_PASSAGES]

        cutoffs[cutoff] = {
            "kept": sum(key in [p.title for p in passing(found)] for key, found in with_answer),
            "abstained": sum(not passing(found) for found in without),
        }
    return {
        "answerable": len(answerable), "unanswerable": len(unanswerable),
        "modes": modes, "cutoffs": cutoffs, "leaks": leaks,
    }


async def _main(real: bool) -> int:
    if not engine.url.database.endswith(("_test", "_eval")):
        print("DATABASE_URL must point at a database named *_test or *_eval.", file=sys.stderr)
        return 2
    if real:
        set_embedder(FastEmbedEmbedder(settings.EMBED_CACHE_DIR or None))
    else:
        from app.rag.embedder import HashingEmbedder

        set_embedder(HashingEmbedder())
    report = await run()
    await engine.dispose()
    print(f"{report['answerable']} answerable, {report['unanswerable']} unanswerable questions")
    for mode, s in report["modes"].items():
        print(f"{mode:8} hit@1 {s['hit1']:.2f}  hit@3 {s['hit3']:.2f}  MRR {s['mrr']:.2f}")
    for cutoff, c in report["cutoffs"].items():
        print(f"cutoff {cutoff:.2f}  kept {c['kept']}/{report['answerable']}  abstained {c['abstained']}/{report['unanswerable']}")
    print(f"leaks: {report['leaks']}")
    return 1 if report["leaks"] else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--real", action="store_true", help="use the real embedding model")
    sys.exit(asyncio.run(_main(parser.parse_args().real)))
