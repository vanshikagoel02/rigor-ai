import pytest
from src.auditor import IntegrityAuditor
from src.answer_generator import extract_evidence
from src.intelligence.aspects import extract
from src.intelligence.relevance import assess
from src.models import Models
from src.config import Policy
from src.schemas import Chunk

pytestmark = pytest.mark.models


@pytest.fixture(scope="module")
def models():
    return Models()


def test_paraphrase_and_ranker(models):
    q = "Where can I leave my car?"
    cs = [
        Chunk("a", 1, "Vehicles may be parked in the underground garage."),
        Chunk("b", 2, "Pineapples take months to ripen."),
    ]
    assess(q, cs, models, True, Policy())
    assert cs[0].cosine > cs[1].cosine and cs[0].cross_logit > cs[1].cross_logit
    assert cs[0].relevance > cs[1].relevance


def test_parser_and_short_terms(models):
    assert extract(
        "What are the pricing tiers, eligibility criteria and API rate limits?", models
    ) == ["pricing tiers", "eligibility criteria", "API rate limits"]


def test_coverage_sufficiency_and_source_offsets(models):
    e = IntegrityAuditor(models=models)
    r = e.audit("What is the entry fee?", ["The entry fee is 20 euros."])
    assert r.decision == "Sufficient"
    s = r.aspects[0].evidence[0]
    assert "20" in s.text and r.chunks[0].text[s.start : s.end] == s.text
    assert extract_evidence(r)["passages"][0]["chunk"] == r.chunks[0].id
    r = e.audit(
        "What are the pricing tiers and application deadline?",
        ["The pricing tiers are Basic and Plus."],
    )
    assert r.decision == "Needs correction" and r.aspects[1].status != "supported"


def test_topic_and_word_repetition_do_not_establish_answer(models):
    q = "When is the application deadline?"
    for passage in [
        "The application deadline will be announced.",
        "Application deadline. Application deadline.",
    ]:
        r = IntegrityAuditor(models=models).audit(q, [passage])
        assert r.decision != "Sufficient" and not r.aspects[0].evidence


def test_semantic_exact_and_complementary(models):
    texts = [
        "The reading room closes at eight.",
        "The reading room shuts at eight.",
        "The reading room closes at eight.",
        "The reading room has 20 seats.",
    ]
    r = IntegrityAuditor(models=models).audit(
        "When does the reading room close?", texts
    )
    assert r.duplicates[0].members == [c.id for c in r.chunks[:3]]
    assert r.metrics["D"] == 0.5 and len(r.similarity_matrix) == 4


@pytest.mark.parametrize(
    "q,cs",
    [
        ("What is the entry fee?", ["The entry fee is $20.", "The entry fee is $50."]),
        (
            "When is the application deadline?",
            [
                "The application deadline is May 1.",
                "The application deadline is May 15.",
            ],
        ),
        (
            "Are bicycles allowed inside?",
            ["Bicycles are allowed inside.", "Bicycles are not allowed inside."],
        ),
    ],
)
def test_material_conflicts(models, q, cs):
    r = IntegrityAuditor(models=models).audit(q, cs)
    assert r.conflicts and r.conflicts[0].classification == "potential contradiction"
    assert r.decision == "Needs correction" and not extract_evidence(r)["passages"]


def test_time_scope(models):
    r = IntegrityAuditor(models=models).audit(
        "What was the bus fare in 2024?",
        ["In 2023 the bus fare was $3.", "In 2024 the bus fare was $4."],
    )
    assert not r.conflicts and not r.duplicates
    assert {s.chunk for s in r.aspects[0].evidence} == {r.chunks[1].id}


def test_analytical_uncertainty(models):
    r = IntegrityAuditor(models=models).audit(
        "Why did the price change?", ["The price is now $8."]
    )
    assert (
        r.sufficiency == "Uncertain"
        and r.score is None
        and not extract_evidence(r)["passages"]
    )


def test_manual_single_aspect_controls_extraction(models):
    r = IntegrityAuditor(models=models).audit(
        "What is the ticket price?",
        ["The ticket price is $10. The departure time is 9 am."],
        manual_aspects=["departure time"],
    )
    assert r.aspects[0].evidence and "9" in r.aspects[0].evidence[0].text


def test_repeated_query_terms(models):
    clean = [Chunk("a", 1, "The entry fee is five dollars.")]
    repeated = [Chunk("a", 1, clean[0].text)]
    assess("entry fee", clean, models, False, Policy())
    assess("entry fee fee fee", repeated, models, False, Policy())
    assert repeated[0].cosine == pytest.approx(clean[0].cosine)
