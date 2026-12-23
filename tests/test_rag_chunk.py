from app.rag.chunk import chunk_pages
from app.rag.extract import Page

SENTENCES = [f"Sentence number {i} explains rule {i} of the institute in some detail." for i in range(60)]


def long_text(sep=" "):
    return sep.join(SENTENCES)


def test_a_short_page_is_one_chunk_with_its_page_number():
    chunks = chunk_pages([Page(3, "The library opens at nine.")])
    assert [(c.ordinal, c.page, c.text) for c in chunks] == [(0, 3, "The library opens at nine.")]


def test_a_long_page_is_split_into_chunks_of_bounded_size():
    chunks = chunk_pages([Page(1, long_text())], target=500, overlap=100)
    assert len(chunks) > 3
    assert all(len(c.text) <= 500 + 100 for c in chunks)
    assert [c.ordinal for c in chunks] == list(range(len(chunks)))


def test_every_sentence_is_in_some_chunk_and_neighbours_overlap():
    chunks = chunk_pages([Page(1, long_text())], target=500, overlap=120)
    joined = "\n".join(c.text for c in chunks)
    assert all(sentence in joined for sentence in SENTENCES)
    for before, after in zip(chunks, chunks[1:]):
        last_sentence = before.text.split(". ")[-1]
        assert last_sentence in after.text, "the end of one chunk should reappear at the start of the next"


def test_chunks_never_cross_a_page_and_numbering_continues():
    chunks = chunk_pages([Page(1, long_text()), Page(2, long_text()), Page(5, "Last page text here.")], target=500, overlap=100)
    pages = [c.page for c in chunks]
    assert pages == sorted(pages) and set(pages) == {1, 2, 5}
    assert [c.ordinal for c in chunks] == list(range(len(chunks)))
    assert chunks[-1].text == "Last page text here."


def test_text_without_any_punctuation_is_still_cut_at_word_boundaries():
    words = [f"word{i}" for i in range(2000)]
    chunks = chunk_pages([Page(None, " ".join(words))], target=400, overlap=60)
    assert len(chunks) > 5
    assert all(len(c.text) <= 400 + 60 for c in chunks)
    original = set(words)
    assert all(token in original for c in chunks for token in c.text.split())


def test_paragraphs_stay_together_when_they_fit():
    text = "First paragraph about fees.\n\nSecond paragraph about timings."
    chunks = chunk_pages([Page(None, text)], target=500)
    assert [c.text for c in chunks] == [text]


def test_lines_of_a_list_keep_their_line_breaks():
    chunks = chunk_pages([Page(None, "- one\n- two\n- three")])
    assert chunks[0].text == "- one\n- two\n- three"


def test_sentences_ending_in_a_devanagari_danda_are_split_there():
    text = " ".join(f"यह वाक्य संख्या {i} है।" for i in range(80))
    chunks = chunk_pages([Page(None, text)], target=300, overlap=50)
    assert len(chunks) > 3
    assert all(c.text.rstrip().endswith("।") for c in chunks)


def test_the_same_input_always_gives_the_same_chunks():
    pages = [Page(1, long_text()), Page(2, long_text("\n\n"))]
    assert chunk_pages(pages) == chunk_pages(pages)


def test_page_numbers_and_other_scraps_are_not_chunks():
    assert chunk_pages([Page(1, "12"), Page(2, "  "), Page(3, "")]) == []
    assert [c.page for c in chunk_pages([Page(1, "12"), Page(2, "The hostel warden is Mr Iyer.")])] == [2]
