"""A provider supplies revision-consistent evidence and retrieval provenance."""

from dataclasses import asdict, replace
from typing import Protocol

from ..retrieval.config import SearchConfig
from ..retrieval.search import source_evidence
from ..schemas import SourcedText


class Provider(Protocol):
    def search(
        self, question: str, limit: int, tokens: int
    ) -> tuple[list[SourcedText], dict]: ...


class KnowledgeProvider:
    def __init__(self, retriever, kb, config=SearchConfig()):
        self.retriever, self.kb, self.config = retriever, kb, config
        snapshot = retriever.store.snapshot(kb, retriever.models)
        self.revision = snapshot.version
        self.parts = {p.id: p for p in snapshot.passages}

    def source(self, p):
        return SourcedText(
            p.id,
            p.text,
            dict(
                filename=p.name,
                document_id=p.doc_id,
                page=p.page,
                heading=p.heading,
                start=p.start,
                end=p.end,
                location=p.citation(),
                tokens=p.tokens,
            ),
        )

    def citations(self, audit):
        return source_evidence(
            audit, [self.parts[c.id] for c in audit.chunks if c.id in self.parts]
        )

    def search(self, question, limit, tokens):
        run, parts = self.retriever.search(
            self.kb,
            question,
            replace(
                self.config,
                top_k=limit,
                lexical_pool=max(limit, self.config.lexical_pool),
                dense_pool=max(limit, self.config.dense_pool),
                rerank_pool=max(limit, self.config.rerank_pool),
                context_tokens=tokens,
            ),
        )
        if run.version != self.revision:
            raise ValueError(
                "Collection changed during correction. Start a new session."
            )
        return [self.source(p) for p in parts], dict(
            query=question,
            method=run.effective_strategy,
            kb=run.kb,
            revision=run.version,
            counts=run.counts,
            times=run.times,
            settings=run.config,
            models=run.models,
            hits=[asdict(h) for h in run.hits.values()],
            selected=run.selected,
        )
