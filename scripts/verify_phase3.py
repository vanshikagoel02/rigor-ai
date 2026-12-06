"""Exercise six actual corrective runs and one natural KB search using local models."""

from pathlib import Path
from tempfile import TemporaryDirectory

from src.correction.controller import correct
from src.correction.demos import DEMOS, cases, load_case
from src.correction.schemas import Stop
from src.models import Models
from src.retrieval.storage import KnowledgeBase


def verify():
    models = Models()
    by_id = {c["id"]: c for c in cases()}
    with TemporaryDirectory() as tmp:
        store = KnowledgeBase(Path(tmp) / "verify.db")
        for label, key in DEMOS.items():
            case = by_id[key]
            provider, seed = load_case(store, models, case)
            result = correct(case["query"], models, provider=provider, initial=seed)
            if label in ("Scholarship gaps", "Repeated evidence"):
                assert (
                    result.recovered
                    and result.citations["final"]
                    and result.decision == "Sufficient"
                )
                if label == "Repeated evidence":
                    assert any(a.removed for a in result.attempts)
            elif label == "Already sufficient":
                assert result.decision == "Sufficient" and result.retrieval_calls == 0
                natural = correct(case["query"], models, provider=provider)
                assert (
                    natural.initial_search["method"] == "Hybrid + reranker"
                    and natural.citations["final"]
                )
            elif label == "Unavailable fact":
                assert result.decision == "Insufficient" and not result.recovered
            else:
                assert (
                    result.stop == Stop.CONFLICT
                    and result.decision == "Needs correction"
                )
                if label == "Rollback":
                    assert result.final is result.initial and any(
                        not a.accepted and a.added for a in result.attempts
                    )
            print(
                f"{label}: {result.initial.decision} -> {result.decision} | {result.stop}"
            )
    print(
        "PASS: Phase 3 local models, corrective search, evidence provenance, abstention and rollback."
    )


if __name__ == "__main__":
    verify()
