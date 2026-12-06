"""Exercise real retrieval and evidence auditing using only local model files."""

from pathlib import Path
from tempfile import TemporaryDirectory
from src.models import Models
from src.retrieval.config import METHODS, SearchConfig
from src.retrieval.storage import KnowledgeBase
from src.retrieval.search import Retriever, source_evidence

DEMO = Path(__file__).resolve().parents[1] / "demo" / "documents"


def verify():
    with TemporaryDirectory() as folder:
        path = Path(folder) / "check.sqlite3"
        models = Models()
        store = KnowledgeBase(path)
        kb = store.create("Smoke test")
        for file in sorted(DEMO.glob("*.md")):
            _, status, error = store.add(kb, file.name, file.read_bytes(), models)
            assert status == "indexed", error
        service = Retriever(KnowledgeBase(path), models)
        for method in METHODS:
            run, parts, audit = service.audit(
                kb,
                "What are the application fee and submission deadline?",
                SearchConfig(method, top_k=2),
            )
            print(method, [p.name for p in parts], audit.decision)
            assert run.selected and audit.chunks
            if method == METHODS[-1]:
                assert {p.name for p in parts} == {
                    "01-fees.md",
                    "02-calendar.md",
                } and audit.decision == "Sufficient"
                assert len(source_evidence(audit, parts)) >= 2 and all(
                    run.hits[k].logit is not None for k in run.selected
                )
        _, _, audit = service.audit(
            kb, "What is the annual reader pass price?", SearchConfig(top_k=2)
        )
        assert audit.conflicts and audit.decision == "Needs correction"
        print(
            "PASS: persisted index, real embeddings and reranking, source citations and conflict gate."
        )


if __name__ == "__main__":
    verify()
