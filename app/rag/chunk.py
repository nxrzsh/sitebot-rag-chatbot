"""Cuts page text into passages for search.

Each passage is about `target` characters, built from whole paragraphs and sentences where it can
(whole words always), and starts with the last sentences of the one before it (`overlap` characters)
so an answer that straddles a boundary is still found. A passage never crosses a page, so the page
number in a citation is exact. The same input always gives the same passages in the same order,
which is what makes their positions usable as stable identifiers.
"""
import re
from dataclasses import dataclass

from app.rag.extract import Page

TARGET_CHARS = 900
OVERLAP_CHARS = 150
MIN_CHUNK_CHARS = 10  # a lone page number or stray line is not worth searching

_PARAGRAPH = re.compile(r"\n\s*\n")
_SENTENCE_END = re.compile(r"(?<=[.!?।])\s+|\n")


@dataclass(frozen=True)
class _Unit:
    text: str
    new_paragraph: bool  # starts a paragraph (joined with a blank line) or continues one (a space)


@dataclass(frozen=True)
class ChunkDraft:
    ordinal: int
    page: int | None
    text: str


def chunk_pages(pages: list[Page], target: int = TARGET_CHARS, overlap: int = OVERLAP_CHARS) -> list[ChunkDraft]:
    drafts: list[ChunkDraft] = []
    for page in pages:
        for text in _chunk_text(page.text, target, overlap):
            if len(text.strip()) >= MIN_CHUNK_CHARS:
                drafts.append(ChunkDraft(len(drafts), page.number, text))
    return drafts


def _chunk_text(text: str, target: int, overlap: int) -> list[str]:
    chunks: list[str] = []
    current: list[_Unit] = []
    size = 0
    fresh = 0  # units in `current` that are new, not carried over for overlap
    for unit in _units(text, target):
        if current and size + len(unit.text) + 1 > target:
            chunks.append(_join(current))
            current, size = _tail(current, overlap)
            fresh = 0
        current.append(unit)
        size += len(unit.text) + 1
        fresh += 1
    if fresh:
        chunks.append(_join(current))
    return chunks


def _join(units: list[_Unit]) -> str:
    text = units[0].text
    for unit in units[1:]:
        text += ("\n\n" if unit.new_paragraph else " ") + unit.text
    return text


def _tail(units: list[_Unit], overlap: int) -> tuple[list[_Unit], int]:
    """The last units that fit in `overlap` characters, to start the next chunk with."""
    carried: list[_Unit] = []
    size = 0
    for unit in reversed(units):
        if size + len(unit.text) + 1 > overlap:
            break
        carried.insert(0, unit)
        size += len(unit.text) + 1
    return carried, size


def _units(text: str, target: int) -> list[_Unit]:
    """Paragraphs; a paragraph that is too long becomes sentences, and a sentence that is too long, words."""
    units: list[_Unit] = []
    for paragraph in _PARAGRAPH.split(text):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        if len(paragraph) <= target:
            units.append(_Unit(paragraph, True))
            continue
        first = True
        for sentence in _SENTENCE_END.split(paragraph):
            sentence = sentence.strip()
            if not sentence:
                continue
            for piece in _wrap(sentence, target) if len(sentence) > target else [sentence]:
                units.append(_Unit(piece, first))
                first = False
    return units


def _wrap(sentence: str, target: int) -> list[str]:
    lines: list[str] = []
    line = ""
    for word in sentence.split():
        while len(word) > target:  # a "word" longer than a whole chunk: cut it
            if line:
                lines.append(line)
                line = ""
            lines.append(word[:target])
            word = word[target:]
        if line and len(line) + 1 + len(word) > target:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    if line:
        lines.append(line)
    return lines
