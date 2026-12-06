from dataclasses import asdict, dataclass, field


@dataclass
class Span:
    chunk: str
    start: int
    end: int
    text: str


@dataclass(frozen=True)
class SourcedText:
    id: str
    text: str
    source: dict


@dataclass
class Chunk:
    id: str
    rank: int
    text: str
    cosine: float | None = None
    cross_logit: float | None = None
    relevance: float = 0
    explanation: str = ""
    evidence: list[Span] = field(default_factory=list)
    source: dict = field(default_factory=dict)


@dataclass
class Cell:
    chunk: str
    similarity: float
    status: str = "unsupported"
    sentence: Span | None = None
    answer: Span | None = None
    qa_margin: float | None = None


@dataclass
class Aspect:
    id: str
    text: str
    status: str
    evidence: list[Span]
    reason: str
    matrix: list[Cell]


@dataclass
class DuplicateGroup:
    representative: str
    members: list[str]


@dataclass
class Conflict:
    first: Span
    second: Span
    classification: str
    score: float


@dataclass
class Audit:
    query: str
    mode: str
    decision: str = "Insufficient"
    score: float | None = None
    metrics: dict = field(default_factory=lambda: dict.fromkeys("RCSDX"))
    sufficiency: str = "Insufficient"
    chunks: list[Chunk] = field(default_factory=list)
    aspects: list[Aspect] = field(default_factory=list)
    duplicates: list[DuplicateGroup] = field(default_factory=list)
    similarity_matrix: list = field(default_factory=list)
    conflicts: list[Conflict] = field(default_factory=list)
    irrelevant: list[str] = field(default_factory=list)
    actions: list[str] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)
    models: dict = field(default_factory=dict)
    policy: dict = field(default_factory=dict)
    seconds: float = 0
    load_seconds: float = 0

    def data(self):
        return asdict(self)
