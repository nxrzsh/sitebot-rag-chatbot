from evaluation.run import first_rank, run, scores


def test_scores():
    assert first_rank("a", ["b", "a"]) == 2 and first_rank("a", ["b"]) is None
    assert scores([1, 2, None, 1]) == {"hit1": 0.5, "hit3": 0.75, "mrr": 0.625}


async def test_the_whole_run_on_the_stand_in_embedder(session):
    report = await run()
    assert report["answerable"] == 22 and report["unanswerable"] == 12
    assert report["leaks"] == 0
    assert 0 < report["modes"]["hybrid"]["hit3"] <= 1
