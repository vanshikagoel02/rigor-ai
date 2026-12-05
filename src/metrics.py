"""Legacy lexical API retained for callers of the prototype."""

from .baseline.metrics import (
    compute_coverage,
    compute_jaccard_similarity,
    compute_redundancy,
    compute_relevance,
    tokenize,
)

__all__ = [
    "compute_coverage",
    "compute_jaccard_similarity",
    "compute_redundancy",
    "compute_relevance",
    "tokenize",
]
