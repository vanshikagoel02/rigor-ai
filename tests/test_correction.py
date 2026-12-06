import json
from dataclasses import replace
from io import BytesIO

import pytest
from pypdf import PdfReader
from streamlit.testing.v1 import AppTest

from evaluation.correction_benchmark import evidence, scores
from src.correction.controller import correct, external_passages
from src.correction.demos import cases, load_case
from src.correction.diagnosis import diagnose, strategies, subqueries
from src.correction.report import history, report_pdf
from src.correction.schemas import CorrectionConfig, FailureType, Stop
from src.correction.selection import acceptance, investigate, reconstruct
from src.models import Models, ModelUnavailable
from src.retrieval.storage import KnowledgeBase
from src.schemas import Aspect, Audit, Cell, Chunk, Conflict, DuplicateGroup, Span


def audit(ids=("a", "b"), supported=("fee",), gaps=("deadline",)):
    r = Audit(
        "What are the fee and deadline?",
        "semantic",
        score=66,
        metrics=dict(R=0.6, C=0.5, S=0.5, D=0.0, X=0.0),
    )
    r.chunks = [
        Chunk(
            k,
            i + 1,
            "source " + k,
            relevance=0.7,
            source={"filename": k + ".txt", "document_id": k},
        )
        for i, k in enumerate(ids)
    ]
    r.aspects = [
        Aspect(
            k,
            k,
            status,
            [],
            "",
            [
                Cell(
                    i,
                    0.6,
                    "supported" if status == "supported" and i == ids[0] else "partial",
                )
                for i in ids
            ],
        )
        for status, labels in (("supported", supported), ("partial", gaps))
        for k in labels
    ]
    return r


@pytest.mark.parametrize(
    "args",
    [
        {"iterations": 0},
        {"calls": 100},
        {"tokens": 0},
        {"chunks": 32},
        {"mmr_lambda": -1},
        {"min_relevance": float("nan")},
        {"targeted": 1},
        {"trusted_revisions": ["x"]},
    ],
)
def test_invalid_config(args):
    with pytest.raises(ValueError):
        CorrectionConfig(**args)


def test_multiple_failures_and_strategy_reasons():
    r = audit()
    r.irrelevant = ["b"]
    r.duplicates = [DuplicateGroup("a", ["a", "b"])]
    ds = diagnose(r, True)
    types = {x.category for x in ds}
    assert {
        FailureType.MISSING,
        FailureType.INSUFFICIENT,
        FailureType.IRRELEVANT,
        FailureType.REDUNDANT,
        FailureType.CONCENTRATED,
        FailureType.UNAVAILABLE,
    } <= types
    assert all(x["reason"] for x in strategies(ds, CorrectionConfig()))
    assert not any(
        "duplicate" in x["strategy"].lower()
        for x in strategies(ds, CorrectionConfig(dedup=False))
    )


@pytest.mark.models
def test_focus_preserves_identifiers_negation_and_period():
    r = audit()
    r.query = "What are the fee and deadline for AX-17 in 2026 without a permit?"
    r.aspects.extend(r.aspects[-1:])
    qs = subqueries(r, Models(), CorrectionConfig())
    assert len(qs) == 1 and all(
        s in qs[0].text for s in ("deadline", "AX-17", "2026", "without a permit")
    )
    assert "2027" not in qs[0].text


def test_protect_supported_aspects_and_budget():
    r = audit()
    r.chunks[0].relevance = 0.02
    r.chunks[1].relevance = 0.95
    selected, trace = reconstruct(
        r, {"a"}, {"a": 4, "b": 3}, CorrectionConfig(chunks=1, tokens=4), []
    )
    assert selected == ["a"] and all(x["reason"] for x in trace)
    assert not acceptance(r, audit(supported=(), gaps=("fee", "deadline")), [])[0]
    assert acceptance(r, audit(supported=("fee", "deadline"), gaps=()), [])[0]


def test_duplicate_representative_and_mmr_switch():
    r = audit(("a", "b", "c"), supported=(), gaps=("fee",))
    r.duplicates = [DuplicateGroup("a", ["a", "b"])]
    r.chunks[0].relevance = 1
    r.chunks[1].relevance = 0.98
    r.chunks[2].relevance = 0.92
    r.similarity_matrix = [[1, 0.99, 0.05], [0.99, 1, 0.04], [0.05, 0.04, 1]]
    sizes = dict.fromkeys("abc", 1)
    cfg = CorrectionConfig(chunks=2)
    selected, tr = reconstruct(r, set(sizes), sizes, cfg, [])
    assert selected == ["a", "c"] and "represented by" in tr[1]["reason"]
    assert reconstruct(r, set(sizes), sizes, replace(cfg, dedup=False), [])[0] == [
        "a",
        "c",
    ]
    assert reconstruct(
        r, set(sizes), sizes, replace(cfg, dedup=False, diversity=False), []
    )[0] == ["a", "b"]


def test_revision_requires_operator_trust_and_named_source():
    r = audit(("a", "b"), supported=("fee",), gaps=())
    r.chunks[0].text = "The fee is 20 euros. This replaces b.txt."
    r.chunks[1].text = "The fee is 15 euros."
    r.conflicts = [
        Conflict(
            Span("a", 0, 19, "The fee is 20 euros."),
            Span("b", 0, 19, r.chunks[1].text),
            "potential",
            0.9,
        )
    ]
    assert (
        investigate(r, CorrectionConfig())[0]["status"]
        == "Unresolved material contradiction"
    )
    rec = investigate(r, CorrectionConfig(trusted_revisions=("a",)))[0]
    assert rec["retired"] == "b" and rec["witness"] == "a"
    r.chunks[0].text = "Newest notice. The fee is 20 euros."
    assert (
        investigate(r, CorrectionConfig(trusted_revisions=("a",)))[0]["retired"] is None
    )


def test_separate_explicit_cohorts():
    r = audit()
    r.chunks[0].text = "For 2025, the fee is 12 euros."
    r.chunks[1].text = "For 2026, the fee is 18 euros."
    assert investigate(r, CorrectionConfig())[0]["status"] == "Different scope"


@pytest.fixture(scope="module")
def models():
    return Models()


@pytest.mark.models
@pytest.mark.parametrize(
    "case,decision,stop",
    [
        ("scholarship-multi-gap", "Sufficient", Stop.SUFFICIENT),
        ("academic-rollback", "Needs correction", Stop.CONFLICT),
        ("scholarship-absent", "Insufficient", Stop.REPEATED),
        ("scholarship-complete", "Sufficient", Stop.SUFFICIENT),
        ("scholarship-duplicates", "Sufficient", Stop.SUFFICIENT),
    ],
)
def test_live_corrective_cases(tmp_path, models, case, decision, stop):
    c = next(x for x in cases() if x["id"] == case)
    provider, seed = load_case(KnowledgeBase(tmp_path / "kb"), models, c)
    r = correct(c["query"], models, provider=provider, initial=seed)
    assert r.decision == decision and r.stop == stop
    assert r.initial.policy == r.final.policy and r.tokens <= r.config["tokens"]
    if case == "academic-rollback":
        assert (
            r.attempts[0].added and not r.attempts[0].accepted and r.initial is r.final
        )
        h = history(r.data())
        assert h[-1]["selected"] == r.initial.score and h[-1]["status"] == "Rejected"
    if case == "scholarship-complete":
        assert r.retrieval_calls == 0 and not r.attempts
    if case == "scholarship-multi-gap":
        assert (
            len(r.recovered) == 2
            and len(r.citations["final"]) >= 3
            and r.retrieval_calls >= 2
        )
    if case == "scholarship-duplicates":
        assert r.attempts[0].removed
    decoded = json.loads(json.dumps(r.data()))
    pdf = PdfReader(BytesIO(report_pdf(decoded)))
    assert r.decision in pdf.pages[0].extract_text() and r.query in " ".join(
        pdf.pages[0].extract_text().split()
    )


@pytest.mark.models
def test_external_empty_ambiguity_and_errors(tmp_path, models):
    q = "What are the application fee and submission deadline?"
    seed = external_passages(["The application fee is 15 euros."])
    r = correct(q, models, initial=seed)
    assert (
        r.stop == Stop.EXTERNAL
        and r.retrieval_calls == 0
        and r.suggestions
        and set(r.sources) == {p.id for p in seed}
    )
    with pytest.raises(ValueError):
        correct("", models, initial=seed)
    with pytest.raises(ValueError):
        correct(q, models, initial=seed, cfg=CorrectionConfig(tokens=1))
    with pytest.raises(ModelUnavailable):
        correct(q, Models(root=tmp_path), initial=seed)
    assert correct("What is its price?", models, initial=seed).stop == Stop.AMBIGUOUS

    class Broken:
        def search(self, *args):
            raise ValueError("Collection changed")

    bad = correct(q, models, provider=Broken(), initial=seed)
    assert (
        bad.stop == Stop.ERROR
        and bad.errors
        and bad.final is bad.initial
        and bad.attempts[0].model_status == "incomplete"
    )


@pytest.mark.models
def test_resource_limits_and_empty_database(tmp_path, models):
    from src.correction.provider import KnowledgeProvider
    from src.retrieval.search import Retriever

    db = KnowledgeBase(tmp_path / "kb")
    pv = KnowledgeProvider(Retriever(db, models), db.create("empty"))
    q = "What is the deadline?"
    r = correct(q, models, provider=pv)
    assert r.decision != "Sufficient" and r.retrieval_calls <= 1 and r.final_failures
    q = "What are the fee and deadline and benefits?"
    seed = external_passages(["The fee is 15 euros."])
    r = correct(
        q,
        models,
        provider=pv,
        initial=seed,
        cfg=CorrectionConfig(iterations=1, calls=1, candidates=1),
    )
    assert r.retrieval_calls <= 1 and len(r.attempts) <= 1


def test_independent_metrics():
    c = next(x for x in cases() if x["id"] == "academic-rollback")
    sources = {
        k: {"source": {"filename": k}, "text": v} for k, v in c["documents"].items()
    }
    before = ["a.txt"]
    after = ["a.txt", "b.txt", "contrary.txt"]
    aspect, _ = evidence(c, after, sources)
    assert len(aspect) == 2
    m = scores(
        c,
        before,
        before,
        [(before, after, False)],
        sources,
        "Needs correction",
        True,
        False,
    )
    assert (
        m["degraded"] == m["prevented"] == m["abstained"] == 1 and m["complete"] is None
    )


@pytest.mark.models
def test_studio_and_stale_export(tmp_path, monkeypatch):
    monkeypatch.setenv("RIGOR_DATA", str(tmp_path))
    a = AppTest.from_file("app.py", default_timeout=60).run()
    a.sidebar.selectbox[0].set_value("Correction Studio").run()
    next(b for b in a.button if b.label == "Run targeted correction").click().run()
    assert not a.exception and len(a.get("download_button")) == 2
    assert a.session_state["correction_result"][1]["recovered"]
    next(v for v in a.text_input if v.label == "Question to audit").set_value(
        "Another query?"
    ).run()
    assert not a.get("download_button")


@pytest.mark.models
def test_unchecked_conflicts_cannot_be_removed_to_force_release(models, monkeypatch):
    from src.auditor import IntegrityAuditor

    q = "What are the application fee and submission deadline?"
    seed = external_passages(["The application fee is 15 euros."])
    more = external_passages(["The submission deadline is 12 June."])
    original = IntegrityAuditor.audit

    def limited(self, query, parts, *args, **kwargs):
        value = original(self, query, parts, *args, **kwargs)
        if len(parts) > 1:
            value.metrics["X"] = None
            value.score = None
        return value

    class Provider:
        def search(self, *args):
            return more, {}

    monkeypatch.setattr(IntegrityAuditor, "audit", limited)
    r = correct(q, models, provider=Provider(), initial=seed)
    assert (
        r.stop == Stop.UNCERTAIN and r.final is r.initial and r.decision != "Sufficient"
    )
    assert (
        not r.attempts[0].accepted
        and r.attempts[0].model_status == "Uncertain assessment"
    )
