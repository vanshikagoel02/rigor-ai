from dataclasses import asdict
import hashlib
from time import perf_counter

from .config import load_policy
from .schemas import Audit, Chunk, SourcedText
from .models import Models
from .intelligence import aspects, coverage, relevance, relations, scoring
from .explainer import recommendations


class IntegrityAuditor:
    def __init__(self, mode="semantic", rerank=False, models=None, policy=None):
        if mode not in {"semantic", "lexical"} or (mode == "lexical" and rerank):
            raise ValueError(
                "Choose semantic mode or explicit lexical mode without reranking."
            )
        self.mode = mode
        self.models = (
            (models if models is not None else Models()) if mode == "semantic" else None
        )
        self.rerank = rerank
        self.policy = policy or load_policy()

    def audit(self, query, chunks, manual_aspects=None):
        start = perf_counter()
        model, p = self.models, self.policy
        if model:
            model.used.clear()
        load_start = model.load_seconds if model else 0
        q = query.strip() if isinstance(query, str) else ""
        result = Audit(q, self.mode, policy=asdict(p))
        sources = {}
        if (
            isinstance(chunks, (list, tuple))
            and chunks
            and all(isinstance(c, SourcedText) for c in chunks)
        ):
            if len({c.id for c in chunks}) != len(chunks):
                raise ValueError("Duplicate source identifiers.")
            sources = dict(enumerate(chunks, 1))
            chunks = [c.text for c in chunks]
        if not isinstance(chunks, (list, tuple)) or any(
            not isinstance(c, str) for c in chunks
        ):
            result.limitations.append("Expected a list of text chunks.")
        elif not q or not any(c.strip() for c in chunks):
            result.limitations.append(
                "Both a question and nonempty context are required."
            )
        else:
            if len(chunks) > p.max_chunks:
                raise ValueError(f"At most {p.max_chunks} chunks per audit.")
            seen = {}
            for i, text in enumerate(chunks, 1):
                if not text.strip():
                    continue
                if i in sources:
                    c = sources[i]
                    result.chunks.append(Chunk(c.id, i, text, source=c.source))
                    continue
                key = hashlib.sha256(text.encode()).hexdigest()[:16]
                seen[key] = seen.get(key, 0) + 1
                result.chunks.append(Chunk(f"{key}.{seen[key]}", i, text))
            self._analyze(result, manual_aspects)
        result.actions = recommendations(result)
        result.seconds = perf_counter() - start
        if model:
            result.load_seconds = model.load_seconds - load_start
            result.models = model.provenance()
        return result

    def _analyze(self, result, manual):
        p, m = self.policy, self.models
        q, chunks = result.query, result.chunks
        if len(q) > 1500 or any(len(c.text) > 5000 for c in chunks):
            raise ValueError(
                "Use a shorter question or split long chunks before auditing."
            )
        names = aspects.extract(q, m, manual)
        if len(names) > p.max_aspects:
            raise ValueError(f"Use at most {p.max_aspects} aspects per audit.")
        spans = coverage.sentences(chunks, m)
        if len(spans) > p.max_sentences:
            raise ValueError(f"Use at most {p.max_sentences} sentences per audit.")
        vectors, r = relevance.assess(q, chunks, m, self.rerank, p)
        result.irrelevant = [c.id for c in chunks if c.relevance < p.relevant]
        result.aspects, c, sv = coverage.assess(
            q, names, chunks, spans, m, p, manual=manual is not None
        )
        s, result.sufficiency = scoring.sufficiency(q, result.aspects, m is not None)
        result.duplicates, result.similarity_matrix, d, d_incomplete = (
            relations.duplicates(chunks, vectors, m, p)
        )
        relevant = {chunk.id for chunk in chunks if chunk.id not in result.irrelevant}
        relevant.update(
            cell.chunk
            for a in result.aspects
            for cell in a.matrix
            if cell.status != "unsupported"
        )
        if sv is None and m:
            sv = m.encode([s.text for s in spans])
        result.conflicts, x_incomplete = relations.contradictions(
            spans, sv, relevant, m, p
        )
        x = float(bool(result.conflicts))
        result.metrics = dict(
            R=r,
            C=c,
            S=s,
            D=None if d_incomplete else d,
            X=None if x_incomplete and not x else x,
        )
        if d_incomplete or x_incomplete:
            result.limitations.append(
                "Semantic pair checks were unavailable or exceeded the pair budget. RIS is unavailable when a component is unknown."
            )
        if not m:
            result.limitations.append(
                "Lexical fallback: token overlap and exact duplicates only. Semantic support and sufficiency are unassessed."
            )
        result.limitations.append(
            "English, extractive evidence only. Top-ranked candidate checks can miss evidence or conflicts. Source truth is unverified."
        )
        result.score, result.decision = scoring.decide(
            result.metrics, result.sufficiency, bool(result.conflicts), p
        )
