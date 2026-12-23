import pytest

from app.models import Chunk, Document
from app.rag.embedder import get_embedder
from app.rag.retrieve import find_passages


async def add(session, title, *texts, status="ready"):
    document = Document(title=title, file_name=f"{title}.txt", file_format="txt", file_size=1, status=status)
    session.add(document)
    await session.flush()
    for n, body in enumerate(texts):
        vector = get_embedder().embed_documents([body])[0]
        session.add(Chunk(document_id=document.id, ordinal=n, text=body, embedding=vector, embedding_model="test"))
    await session.commit()
    return document


async def titles(session, question, **options):
    options.setdefault("min_similarity", 0.1)
    return [p.title for p in await find_passages(session, question=question, **options)]


async def test_the_relevant_passage_comes_first(session):
    await add(session, "hours", "The workshop is open from nine until six.")
    await add(session, "prices", "A puncture repair costs eight dollars.")
    assert (await titles(session, "when is the workshop open"))[0] == "hours"


@pytest.mark.parametrize("status", ["processing", "failed"])
async def test_only_ready_documents_are_searched(session, status):
    await add(session, "draft", "The workshop is open from nine until six.", status=status)
    assert await titles(session, "when is the workshop open") == []


async def test_passages_below_the_cutoff_are_dropped(session):
    await add(session, "hours", "The workshop is open from nine until six.")
    assert await titles(session, "capital city of France", min_similarity=0.6) == []


async def test_a_short_follow_up_is_searched_with_the_previous_question(session):
    await add(session, "tandem", "Tandem bicycle hire costs thirty dollars a day.")
    assert await titles(session, "and weekends?", min_similarity=0.3) == []
    assert await titles(session, "and weekends?", previous_question="tandem bicycle hire costs", min_similarity=0.3) == ["tandem"]


async def test_no_more_than_the_asked_number_of_passages(session):
    await add(session, "many", *[f"Workshop opening note number {n}" for n in range(8)])
    assert len(await titles(session, "workshop opening note", top_k=3)) == 3
