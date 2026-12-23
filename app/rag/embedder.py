"""Turns text into vectors for search.

Two implementations behind one small interface. FastEmbedEmbedder runs a real model inside the
container (no key, no outside call). HashingEmbedder is a model-free stand-in: words are hashed
into a fixed-size vector, so texts that share words end up close together. It is what the tests
and the evaluation's lexical baseline use, so they need no download and give the same numbers
on every machine.

The calls are blocking and CPU-bound; async code runs them with asyncio.to_thread.
"""
import hashlib
import re
import threading
from typing import Protocol

from app.config import settings
from app.models import EMBEDDING_DIM


class Embedder(Protocol):
    model_name: str
    dim: int

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


_STOPWORDS = frozenset(
    "a an and are at be by do does for from how in is it of on or that the this to was what when where who will with".split()
)
_WORD = re.compile(r"\w+", re.UNICODE)


class HashingEmbedder:
    model_name = "hashing-bow-384"
    dim = EMBEDDING_DIM

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed(text)

    def _embed(self, text: str) -> list[float]:
        vector = [0.0] * self.dim
        for token in self._tokens(text) or ["<empty>"]:
            digest = hashlib.blake2b(token.encode(), digest_size=8).digest()
            number = int.from_bytes(digest, "big")
            vector[number % self.dim] += 1.0 if (number >> 40) & 1 else -1.0
        norm = sum(x * x for x in vector) ** 0.5 or 1.0
        return [x / norm for x in vector]

    @staticmethod
    def _tokens(text: str) -> list[str]:
        words = (w.lower() for w in _WORD.findall(text))
        return [w[:-1] if len(w) > 3 and w.endswith("s") else w for w in words if w not in _STOPWORDS]


class FastEmbedEmbedder:
    model_name = "BAAI/bge-small-en-v1.5"
    dim = EMBEDDING_DIM

    def __init__(self, cache_dir: str | None = None) -> None:
        self._cache_dir = cache_dir or None
        self._model = None
        self._lock = threading.Lock()

    def _load(self):
        with self._lock:
            if self._model is None:
                from fastembed import TextEmbedding  # imported late: it is slow and not needed by most tests

                self._model = TextEmbedding(self.model_name, cache_dir=self._cache_dir)
            return self._model

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [[float(x) for x in vector] for vector in self._load().embed(texts)]

    def embed_query(self, text: str) -> list[float]:
        return [float(x) for x in next(iter(self._load().query_embed([text])))]


_current: Embedder | None = None


def get_embedder() -> Embedder:
    global _current
    if _current is None:
        _current = FastEmbedEmbedder(settings.EMBED_CACHE_DIR or None)
    return _current


def set_embedder(embedder: Embedder | None) -> None:
    """Replaces the embedder in use (tests); None means "build the real one on next use"."""
    global _current
    _current = embedder
