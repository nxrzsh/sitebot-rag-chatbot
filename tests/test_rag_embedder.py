import math
import os

import pytest

from app.rag.embedder import EMBEDDING_DIM, HashingEmbedder, get_embedder, set_embedder


def cosine(a, b):
    return sum(x * y for x, y in zip(a, b)) / (math.hypot(*a) * math.hypot(*b))


def test_vectors_have_the_size_the_database_expects_and_unit_length():
    vector = HashingEmbedder().embed_query("When does the library open?")
    assert len(vector) == EMBEDDING_DIM == 384
    assert math.isclose(math.hypot(*vector), 1.0, rel_tol=1e-9)


def test_the_same_text_always_gives_the_same_vector():
    a, b = HashingEmbedder(), HashingEmbedder()
    assert a.embed_query("exam fees") == b.embed_query("exam fees") == a.embed_documents(["exam fees"])[0]


def test_texts_sharing_words_are_closer_than_unrelated_ones():
    e = HashingEmbedder()
    query = e.embed_query("when is the library open")
    near = e.embed_documents(["The library is open from nine to six."])[0]
    far = e.embed_documents(["Hostel rooms are allotted in July."])[0]
    assert cosine(query, near) > cosine(query, far) + 0.2


def test_documents_come_back_in_the_order_they_were_given():
    e = HashingEmbedder()
    texts = ["alpha beta", "gamma delta", "alpha beta"]
    vectors = e.embed_documents(texts)
    assert len(vectors) == 3 and vectors[0] == vectors[2] != vectors[1]


@pytest.mark.parametrize("text", ["", "   ", "!!!", "\n"])
def test_text_with_no_words_still_gives_a_usable_vector(text):
    vector = HashingEmbedder().embed_query(text)
    assert not any(math.isnan(x) for x in vector) and math.isclose(math.hypot(*vector), 1.0, rel_tol=1e-9)


def test_the_embedder_in_use_can_be_swapped_and_restored():
    mine = HashingEmbedder()
    set_embedder(mine)
    assert get_embedder() is mine
    set_embedder(None)
    assert get_embedder() is not mine


@pytest.mark.skipif(not os.environ.get("SITEBOT_REAL_EMBEDDINGS"), reason="downloads a 64 MB model; set SITEBOT_REAL_EMBEDDINGS=1")
def test_the_real_model_ranks_the_relevant_passage_first():
    from app.rag.embedder import FastEmbedEmbedder

    e = FastEmbedEmbedder(cache_dir=os.environ.get("EMBED_CACHE_DIR") or None)
    assert (e.model_name, e.dim) == ("BAAI/bge-small-en-v1.5", 384)
    passages = [
        "The workshop is open Monday to Saturday, 9 in the morning to 6 in the evening.",
        "Deposits for bicycle hire are paid at the front counter.",
        "A full service includes new brake pads and a chain check.",
    ]
    vectors = e.embed_documents(passages)
    query = e.embed_query("When is the workshop open?")
    scores = [cosine(query, v) for v in vectors]
    assert scores.index(max(scores)) == 0 and len(vectors[0]) == 384
