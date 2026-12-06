from dataclasses import dataclass
from hashlib import sha256
from math import isfinite
import json

METHODS = ("BM25", "Dense", "Hybrid", "Hybrid + reranker")
PREPROCESS = "source-nfc-v1"


def digest(value):
    return sha256(value if isinstance(value, bytes) else value.encode()).hexdigest()


def bound(value, low, high, name):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{name} must be an integer from {low} to {high}.")


@dataclass(frozen=True)
class IndexConfig:
    strategy: str = "structure"
    tokens: int = 224
    overlap: int = 40
    max_mb: int = 8
    batch: int = 8

    def __post_init__(self):
        if self.strategy not in ("structure", "fixed"):
            raise ValueError("Unknown chunking strategy.")
        bound(self.tokens, 16, 254, "Chunk size")
        bound(self.overlap, 0, self.tokens - 1, "Overlap")
        bound(self.max_mb, 1, 25, "Upload limit")
        bound(self.batch, 1, 32, "Batch size")

    def model_key(self, m):
        return digest(json.dumps([PREPROCESS, m.manifest["encoder"]], sort_keys=True))

    def signature(self, m):
        return digest(
            f"{self.model_key(m)}/{self.strategy}/{self.tokens}/{self.overlap}"
        )


@dataclass(frozen=True)
class SearchConfig:
    strategy: str = "Hybrid + reranker"
    top_k: int = 5
    lexical_pool: int = 20
    dense_pool: int = 20
    rerank_pool: int = 20
    fusion_k: int = 60
    context_tokens: int = 1200
    k1: float = 1.2
    b: float = 0.75
    allow_fallback: bool = False

    def __post_init__(self):
        if self.strategy not in METHODS:
            raise ValueError("Unknown search strategy.")
        bound(self.top_k, 1, 32, "Top K")
        for n in ("lexical_pool", "dense_pool", "rerank_pool"):
            bound(getattr(self, n), 1, 100, n)
        bound(self.fusion_k, 1, 1000, "RRF constant")
        bound(self.context_tokens, 1, 8192, "Context budget")
        if not isfinite(self.k1) or not 0 < self.k1 <= 5 or not 0 <= self.b <= 1:
            raise ValueError("Invalid BM25 parameters.")
        if type(self.allow_fallback) is not bool:
            raise ValueError("Explicit fallback must be true or false.")
