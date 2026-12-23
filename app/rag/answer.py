"""Decides whether the model's reply may be shown to a visitor.

The model is asked to cite the passages it used as [1], [2] and to reply [NO_ANSWER] when they do
not cover the question. It is not trusted to do either. A reply that carries the marker, or cites no
real passage, is thrown away entirely, so whatever the model added from its own knowledge is never
shown. Citations that point at no passage are removed.
"""
import re
from collections.abc import Sequence

from pydantic import BaseModel

from app.rag.retrieve import Passage

NO_ANSWER = "[NO_ANSWER]"

_CITATION = re.compile(r"\[(\d{1,3}(?:\s*,\s*\d{1,3})*)\]")


class Source(BaseModel):
    n: int
    title: str
    page: int | None


def check_reply(reply: str, passages: Sequence[Passage]) -> tuple[str, list[Source]] | None:
    """The text to show and its sources, or None when the reply must not be shown."""
    if NO_ANSWER in reply:
        return None
    cited: set[int] = set()

    def keep(match: re.Match) -> str:
        numbers = [int(n) for n in match.group(1).split(",")]
        real = [n for n in numbers if 1 <= n <= len(passages)]
        cited.update(real)
        return "".join(f"[{n}]" for n in real)

    text = _CITATION.sub(keep, reply)
    if not cited:
        return None
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r" +([.,;:!?])", r"\1", text).strip()
    return text, [Source(n=n, title=passages[n - 1].title, page=passages[n - 1].page) for n in sorted(cited)]
