from dataclasses import replace
from io import BytesIO
import json

from pypdf import PdfReader
import pytest

from src.auditor import IntegrityAuditor
from src.answer_generator import extract_evidence
from src.config import Policy
from src.intelligence.aspects import extract
from src.intelligence.scoring import decide
from src.models import Models, ModelUnavailable
from src.report_generator import generate_pdf_report, report_json
from src.schemas import Audit
from evaluation.benchmark import read_cases, binary_metrics


@pytest.mark.parametrize(
    "query,expected",
    [
        (
            "What are the pricing tiers, eligibility criteria and API rate limits?",
            ["pricing tiers", "eligibility criteria", "API rate limits"],
        ),
        ("What is the fee?", ["fee"]),
        ("What is the AI age limit?", ["AI age limit"]),
        ("Compare Red and Blue on cost.", ["cost for Red", "cost for Blue"]),
        ("Compare the fees for Basic and Pro.", ["fees for Basic", "fees for Pro"]),
        ("???", []),
        ("what?", []),
    ],
)
def test_aspects(query, expected):
    assert extract(query) == expected


@pytest.mark.parametrize(
    "q,cs", [("", ["x"]), ("fee", []), (None, [42]), ("q", "one"), ("q", [" "])]
)
def test_empty_or_malformed(q, cs):
    a = IntegrityAuditor().audit(q, cs)
    assert a.score is None and a.decision == "Insufficient" and not a.models


def test_lexical_mode_unknown_and_stable_ids():
    auditor = IntegrityAuditor("lexical")
    r = auditor.audit("How much?", ["", "Tickets cost $5.", "Tickets cost $5."])
    assert r.mode == "lexical" and not r.models and r.score is None
    assert (
        r.metrics["S"] is None
        and r.metrics["X"] is None
        and r.sufficiency == "Uncertain"
    )
    assert len(r.duplicates) == 1 and not extract_evidence(r)["passages"]
    assert [c.rank for c in r.chunks] == [2, 3]
    again = auditor.audit("How much?", ["Different.", "Tickets cost $5."])
    assert again.chunks[1].id == r.chunks[0].id


def test_no_aspects_is_unknown():
    a = IntegrityAuditor("lexical").audit("Where is it?", ["Here."], manual_aspects=[])
    assert not a.aspects and a.metrics["C"] is None and a.score is None


def test_missing_model_explicit(tmp_path):
    m = Models(root=tmp_path)
    with pytest.raises(ModelUnavailable, match="encoder"):
        m.encode(["question"])
    with pytest.raises(ModelUnavailable):
        IntegrityAuditor(models=m).audit("How much?", ["Tickets cost five dollars."])


def test_central_gates():
    p = Policy()
    best = dict(R=1.0, C=1.0, S=1.0, D=0.0, X=0.0)
    assert decide(best, "Sufficient", False, p) == (100, "Sufficient")
    assert decide(dict(R=0, C=0, S=0, D=1, X=1), "Insufficient", False, p) == (
        0,
        "Insufficient",
    )
    for status, conflict in [
        ("Needs correction", False),
        ("Sufficient", True),
        ("Uncertain", False),
    ]:
        assert decide(best, status, conflict, p)[1] == "Needs correction"
    assert decide({**best, "X": None}, "Sufficient", False, p) == (
        None,
        "Needs correction",
    )
    with pytest.raises(ValueError):
        replace(p, weights=(1, 1, 1, 1, 1))
    with pytest.raises(ValueError):
        decide({**best, "R": 2}, "Sufficient", False, p)


def test_exports_escape_user_content():
    q = "<b>Literal</b> & <tag>"
    r = IntegrityAuditor("lexical").audit(q, ["</para><b>raw</b>"], manual_aspects=[q])
    exported = json.loads(report_json(r))
    assert (
        exported["query"] == q
        and exported["decision"] == r.decision
        and exported["chunks"][0]["text"] == "</para><b>raw</b>"
    )
    pdf = PdfReader(BytesIO(generate_pdf_report(r).getvalue()))
    text = " ".join(p.extract_text() for p in pdf.pages)
    assert q in text and r.decision in text


def test_dataset_and_metrics():
    cases = read_cases()
    assert len({c["id"] for c in cases}) == len(cases) >= 30
    positive = {"label": "Sufficient", "accepted": True}
    negative = {"label": "Needs correction", "accepted": True}
    v = binary_metrics([positive, negative])
    assert (
        v["accuracy"] == 0.5
        and v["false_acceptance"] == 1
        and v["false_abstention"] == 0
    )


def test_abstention_never_releases_evidence():
    for status in ["Insufficient", "Needs correction"]:
        assert (
            extract_evidence(Audit("q", "semantic", decision=status, score=99))[
                "passages"
            ]
            == []
        )
