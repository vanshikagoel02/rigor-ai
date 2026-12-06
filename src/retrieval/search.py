from collections import Counter, defaultdict
from dataclasses import dataclass, asdict, field
from math import log1p
import re
from time import perf_counter
import numpy as np
from ..auditor import IntegrityAuditor
from ..models import ModelUnavailable
from ..schemas import SourcedText
from .config import SearchConfig


def terms(text):
    out = []
    for w in re.findall(r"\w+(?:[./:-]\w+)*", text.casefold()):
        out.append(w)
        pieces = re.split(r"[./:_-]+", w)
        if len(pieces) > 1:
            out.extend(x for x in pieces if x)
    return out


class BM25:
    def __init__(self, parts):
        self.postings = defaultdict(list)
        self.lengths = {}
        for p in parts:
            words = terms(p.text)
            self.lengths[p.id] = len(words)
            for w, n in Counter(words).items():
                self.postings[w].append((p.id, n))
        self.n = len(parts)
        self.avg = sum(self.lengths.values()) / max(1, self.n) or 1

    def search(self, words, cfg):
        scores = defaultdict(float)
        matched = defaultdict(list)
        for w in sorted(set(words)):
            postings = self.postings.get(w, [])
            idf = log1p((self.n - len(postings) + 0.5) / (len(postings) + 0.5))
            for key, f in postings:
                scores[key] += (
                    idf
                    * f
                    * (cfg.k1 + 1)
                    / (f + cfg.k1 * (1 - cfg.b + cfg.b * self.lengths[key] / self.avg))
                )
                matched[key].append(w)
        return [
            (k, scores[k], matched[k])
            for k in sorted(scores, key=lambda k: (-scores[k], k))[: cfg.lexical_pool]
        ]


def fusion(rankings, k):
    scores = defaultdict(float)
    for order in rankings:
        for i, key in enumerate(order, 1):
            scores[key] += 1 / (k + i)
    return sorted(scores.items(), key=lambda pair: (-pair[1], pair[0]))


@dataclass
class Hit:
    chunk: str
    lexical_rank: int | None = None
    bm25: float | None = None
    matched: list = field(default_factory=list)
    dense_rank: int | None = None
    cosine: float | None = None
    fusion_rank: int | None = None
    rrf: float | None = None
    rerank_rank: int | None = None
    logit: float | None = None
    final_rank: int | None = None
    exclusion: str = ""


@dataclass
class Run:
    query: str
    kb: str
    kb_name: str
    version: int
    effective_strategy: str
    config: dict
    index_config: dict
    signature: str
    models: dict = field(default_factory=dict)
    hits: dict = field(default_factory=dict)
    selected: list = field(default_factory=list)
    times: dict = field(default_factory=dict)
    counts: dict = field(default_factory=dict)
    warnings: list = field(default_factory=list)


class Retriever:
    def __init__(self, store, models):
        self.store = store
        self.models = models
        self.lex_snapshot = None
        self.lex = None

    def search(self, kb, query, cfg=SearchConfig()):
        t0 = perf_counter()
        load = self.models.load_seconds
        q = query.strip() if isinstance(query, str) else ""
        words = terms(q)
        if not words or len(q) > 1500:
            raise ValueError("Enter a searchable question of up to 1,500 characters.")
        s = self.store.snapshot(kb, self.models)
        run = Run(
            q, kb, s.name, s.version, cfg.strategy, asdict(cfg), s.config, s.signature
        )
        run.times["Query and index lookup"] = perf_counter() - t0
        parts = {p.id: p for p in s.passages}
        run.counts["Indexed passages"] = len(parts)

        def hit(key):
            if key not in run.hits:
                run.hits[key] = Hit(key)
            return run.hits[key]

        lexical = []
        semantic = []
        order = []
        if not parts:
            run.warnings.append("No indexed passages in this knowledge base.")
        if parts and cfg.strategy != "Dense":
            t = perf_counter()
            if self.lex_snapshot is not s:
                self.lex = BM25(s.passages)
                self.lex_snapshot = s
            for i, (key, score, matched) in enumerate(self.lex.search(words, cfg), 1):
                h = hit(key)
                h.lexical_rank, h.bm25, h.matched = i, score, matched
                lexical.append(key)
            run.times["BM25"] = perf_counter() - t
            run.counts["BM25"] = len(lexical)
        if parts and cfg.strategy != "BM25":
            t = perf_counter()
            v = self.models.encode([q])[0]
            run.times["Query encoding"] = perf_counter() - t
            run.models["encoder"] = self.models.manifest["encoder"]
            t = perf_counter()
            if len(v) != s.vectors.shape[1]:
                raise ValueError("Incompatible vector dimensions. Rebuild the index.")
            scores = np.clip(s.vectors @ v, -1, 1)
            for rank, i in enumerate(
                np.argsort(-scores, kind="stable")[: cfg.dense_pool], 1
            ):
                key = s.passages[i].id
                h = hit(key)
                h.dense_rank, h.cosine = rank, float(scores[i])
                semantic.append(key)
            run.times["Vector search"] = perf_counter() - t
            run.counts["Vector search"] = len(semantic)
        if cfg.strategy.startswith("Hybrid") and parts:
            t = perf_counter()
            for rank, (key, score) in enumerate(
                fusion([lexical, semantic], cfg.fusion_k), 1
            ):
                h = hit(key)
                h.fusion_rank, h.rrf = rank, score
                order.append(key)
            run.times["Rank fusion"] = perf_counter() - t
            run.counts["Rank fusion"] = len(order)
        else:
            order = lexical or semantic
        if cfg.strategy == "Hybrid + reranker" and order:
            t = perf_counter()
            pool = order[: cfg.rerank_pool]
            try:
                scores = self.models.rank([(q, parts[k].text) for k in pool])
            except ModelUnavailable as exc:
                if not cfg.allow_fallback:
                    raise
                run.effective_strategy = "Hybrid (explicit reranker fallback)"
                run.warnings.append(str(exc))
            else:
                run.models["reranker"] = self.models.manifest["reranker"]
                order = []
                for rank, (key, score) in enumerate(
                    sorted(zip(pool, scores, strict=True), key=lambda z: -z[1]), 1
                ):
                    h = hit(key)
                    h.rerank_rank, h.logit = rank, score
                    order.append(key)
            run.times["Reranking"] = perf_counter() - t
            run.counts["Reranker inputs"] = len(pool)
        remaining = cfg.context_tokens
        for key in order:
            if len(run.selected) >= cfg.top_k:
                break
            if parts[key].tokens > remaining:
                hit(key).exclusion = "Outside remaining token budget"
                continue
            remaining -= parts[key].tokens
            run.selected.append(key)
            hit(key).final_rank = len(run.selected)
        run.counts.update(
            selected=len(run.selected), selected_tokens=cfg.context_tokens - remaining
        )
        run.times["Total search"] = perf_counter() - t0
        run.times["Model loading within search"] = self.models.load_seconds - load
        return run, [parts[k] for k in run.selected]

    def audit(self, kb, q, cfg=SearchConfig()):
        run, parts = self.search(kb, q, cfg)
        t = perf_counter()
        inputs = [
            SourcedText(
                p.id,
                p.text,
                dict(
                    filename=p.name,
                    document_id=p.doc_id,
                    page=p.page,
                    heading=p.heading,
                    start=p.start,
                    end=p.end,
                    position=p.position,
                    location=p.citation(),
                ),
            )
            for p in parts
        ]
        audit = IntegrityAuditor(models=self.models).audit(run.query, inputs)
        run.times["Integrity auditing"] = perf_counter() - t
        run.counts["Audited passages"] = len(audit.chunks)
        return run, parts, audit

    def trace(self, run):
        snap = self.store.snapshot(run.kb, self.models)
        if snap.version != run.version:
            raise ValueError("Corpus changed during retrieval. Search again.")
        rows = []
        for p in snap.passages:
            if p.id in run.hits:
                rows.append(
                    dict(
                        **asdict(run.hits[p.id]),
                        filename=p.name,
                        document_id=p.doc_id,
                        page=p.page,
                        heading=p.heading,
                        location=p.citation(),
                        start=p.start,
                        end=p.end,
                        position=p.position,
                        original=p.original,
                        text=p.text,
                        characters=len(p.text),
                        tokens=p.tokens,
                        content_hash=p.content_hash,
                        embedding_key=p.embedding_key,
                    )
                )
        return sorted(
            rows,
            key=lambda r: (
                r["final_rank"] or 999,
                r["rerank_rank"]
                or r["fusion_rank"]
                or r["lexical_rank"]
                or r["dense_rank"],
                r["chunk"],
            ),
        )


def source_evidence(audit, parts):
    lookup = {p.id: p for p in parts}
    rows = []
    for a in audit.aspects:
        for e in a.evidence:
            if e.chunk not in lookup:
                supplied = next(c for c in audit.chunks if c.id == e.chunk)
                rows.append(dict(aspect=a.text, **asdict(e), source=supplied.source))
                continue
            p = lookup[e.chunk]
            left, right = p.source_span(e.start, e.end)
            rows.append(
                dict(
                    aspect=a.text,
                    chunk=e.chunk,
                    filename=p.name,
                    page=p.page,
                    heading=p.heading,
                    start=left,
                    end=right,
                    original=p.original[left - p.start : right - p.start],
                    text=e.text,
                )
            )
    return rows
