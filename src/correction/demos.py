"""The gallery and benchmark share the same independently authored document bundles."""

import json
from pathlib import Path

from ..retrieval.search import Retriever
from .provider import KnowledgeProvider

DATA = (
    Path(__file__).resolve().parents[2]
    / "evaluation"
    / "datasets"
    / "correction_benchmark.jsonl"
)
DEMOS = {
    "Scholarship gaps": "scholarship-multi-gap",
    "Repeated evidence": "scholarship-duplicates",
    "Conflicting deadlines": "scholarship-conflict",
    "Unavailable fact": "scholarship-absent",
    "Already sufficient": "scholarship-complete",
    "Rollback": "academic-rollback",
}


def cases():
    return [json.loads(s) for s in DATA.read_text(encoding="utf-8").splitlines() if s]


def load_case(store, models, case):
    name = "Controlled · " + case["id"]
    kb = next((b["id"] for b in store.bases() if b["name"] == name), None)
    if kb is None:
        kb = store.create(name)
    for file, text in case["documents"].items():
        _, status, err = store.add(kb, file, text.encode("utf-8"), models)
        if status not in ("indexed", "duplicate"):
            raise ValueError(err or status)
    provider = KnowledgeProvider(Retriever(store, models), kb)
    original = {p.name: provider.source(p) for p in provider.parts.values()}
    if set(original) != set(case["documents"]) or any(
        original[k].text != v for k, v in case["documents"].items()
    ):
        raise ValueError(
            "Demo collection differs from the saved fixture. Use a fresh demo database."
        )
    return provider, [original[name] for name in case["initial_files"]]
