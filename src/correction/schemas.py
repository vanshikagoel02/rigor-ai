"""Typed contracts shared by the controller, studio and experiment."""

from dataclasses import asdict, dataclass, field
from enum import StrEnum
from math import isfinite

from ..retrieval.config import bound
from ..schemas import Audit


class FailureType(StrEnum):
    CONFLICT = "Contradictory evidence"
    AMBIGUOUS = "Query ambiguity"
    MISSING = "Missing query aspects"
    INSUFFICIENT = "Insufficient context"
    IRRELEVANT = "Irrelevant evidence"
    REDUNDANT = "Redundant evidence"
    CONCENTRATED = "Poor retrieval diversity"
    UNAVAILABLE = "Evidence unavailable within search limits"


class Strategy(StrEnum):
    INVESTIGATE = "Investigate conflicting sources"
    CLARIFY = "Request clarification"
    TARGET = "Retrieve missing aspects"
    EXPAND = "Search for complementary evidence"
    FILTER = "Filter by aspect support"
    DEDUP = "Select duplicate representatives"
    DIVERSIFY = "Select diverse evidence"
    ABSTAIN = "Withhold extracts"


class Stop(StrEnum):
    SUFFICIENT = "Central evidence gates passed"
    DISABLED = "Correction disabled"
    NO_GAIN = "No justified improvement"
    REPEATED = "Repeated evidence or exhausted subqueries"
    UNAVAILABLE = "No useful evidence found within search limits"
    CONFLICT = "Unresolved material contradiction"
    LIMIT = "Correction iteration limit"
    BUDGET = "Retrieval budget reached"
    EXTERNAL = "Additional documents require retrieval access"
    AMBIGUOUS = "Clarification required"
    UNCERTAIN = "Conflict assessment incomplete"
    ERROR = "Assessment or retrieval failed"


@dataclass(frozen=True)
class CorrectionConfig:
    enabled: bool = True
    iterations: int = 3
    subqueries: int = 5
    calls: int = 8
    candidates: int = 12
    chunks: int = 5
    tokens: int = 1200
    targeted: bool = True
    dedup: bool = True
    diversity: bool = True
    investigate: bool = True
    rollback: bool = True
    mmr_lambda: float = 0.7
    min_relevance: float = 0.28
    # Only operator-designated document IDs can retire another named document.
    trusted_revisions: tuple[str, ...] = ()

    def __post_init__(self):
        for key, lo, hi in [
            ("iterations", 1, 8),
            ("subqueries", 1, 10),
            ("calls", 1, 32),
            ("candidates", 1, 24),
            ("chunks", 1, 16),
            ("tokens", 1, 8192),
        ]:
            bound(getattr(self, key), lo, hi, key)
        for key in (
            "enabled",
            "targeted",
            "dedup",
            "diversity",
            "investigate",
            "rollback",
        ):
            if type(getattr(self, key)) is not bool:
                raise ValueError(f"{key} must be boolean.")
        for key in ("mmr_lambda", "min_relevance"):
            v = getattr(self, key)
            if not isfinite(v) or not 0 <= v <= 1:
                raise ValueError(f"{key} must lie between zero and one.")
        if not isinstance(self.trusted_revisions, tuple) or not all(
            isinstance(i, str) and i for i in self.trusted_revisions
        ):
            raise ValueError("Trusted revisions must be a tuple of document IDs.")


@dataclass
class Diagnosis:
    id: str
    category: FailureType
    severity: str
    aspects: list[str]
    chunks: list[str]
    signal: str
    observations: dict
    explanation: str
    repairability: str
    strategy: Strategy
    uncertainty: str = "Model assessment"


@dataclass
class Subquery:
    aspect: str
    text: str
    kept: list[str]
    reason: str


@dataclass
class Attempt:
    iteration: int
    failures: list[Diagnosis]
    strategies: list[dict]
    before: dict
    subqueries: list[Subquery] = field(default_factory=list)
    searches: list[dict] = field(default_factory=list)
    candidates: list[dict] = field(default_factory=list)
    conflicts: list[dict] = field(default_factory=list)
    proposed: dict = field(default_factory=dict)
    added: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    retained: list[str] = field(default_factory=list)
    accepted: bool = False
    reason: str = ""
    model_status: str = "complete"
    times: dict = field(default_factory=dict)


@dataclass
class Result:
    session_id: str
    query: str
    mode: str
    config: dict
    initial: Audit
    final: Audit
    decision: str
    stop: Stop
    initial_failures: list[Diagnosis]
    attempts: list[Attempt] = field(default_factory=list)
    conflicts: list[dict] = field(default_factory=list)
    suggestions: list[Subquery] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    times: dict = field(default_factory=dict)
    retrieval_calls: int = 0
    reranking_calls: int = 0
    candidates_reviewed: int = 0
    tokens: int = 0
    sources: dict = field(default_factory=dict)
    recovered: list[str] = field(default_factory=list)
    remaining: list[str] = field(default_factory=list)
    citations: dict = field(default_factory=dict)
    initial_search: dict = field(default_factory=dict)
    final_failures: list[Diagnosis] = field(default_factory=list)

    def data(self):
        return asdict(self)
