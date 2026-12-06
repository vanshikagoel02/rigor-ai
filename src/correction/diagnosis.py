import re

from ..intelligence.scoring import SUFFICIENT
from .schemas import Diagnosis, Subquery
from .schemas import FailureType as F
from .schemas import Strategy as S


def supported(audit):
    return {a.text for a in audit.aspects if a.status == "supported"}


def diagnose(audit, exhausted=False):
    issues = []
    gaps = [a.text for a in audit.aspects if a.status != "supported"]
    ids = [c.id for c in audit.chunks]

    def add(kind, severity, aspects, chunks, signal, values, why, repair, action):
        issues.append(
            Diagnosis(
                f"F{len(issues) + 1}",
                kind,
                severity,
                aspects,
                chunks,
                signal,
                values,
                why,
                repair,
                action,
            )
        )

    if audit.conflicts:
        pairs = [(x.first.chunk, x.second.chunk) for x in audit.conflicts]
        add(
            F.CONFLICT,
            "critical",
            [],
            sorted({k for p in pairs for k in p}),
            "scope-aware NLI",
            {"pairs": pairs},
            "Relevant statements may disagree.",
            "Investigate sources",
            S.INVESTIGATE,
        )
    if (
        (not audit.aspects and audit.chunks)
        or re.search(r"\b(?:its|their|it|that one)\b", audit.query, re.IGNORECASE)
        and len(audit.query.split()) <= 7
    ):
        add(
            F.AMBIGUOUS,
            "high",
            gaps,
            [],
            "query structure",
            {"question": audit.query},
            "A referent or information requirement may be unspecified.",
            "Needs user clarification",
            S.CLARIFY,
        )
    if gaps:
        add(
            F.MISSING,
            "high",
            gaps,
            ids,
            "aspect QA matrix",
            {a.text: a.status for a in audit.aspects},
            "At least one aspect lacks an accepted evidence span.",
            "Search collection",
            S.TARGET,
        )
    if audit.sufficiency != SUFFICIENT:
        add(
            F.INSUFFICIENT,
            "high",
            gaps,
            ids,
            "sufficiency gate",
            {"S": audit.metrics["S"]},
            "The current evidence cannot support the complete question.",
            "Possibly repairable",
            S.EXPAND,
        )
    if audit.irrelevant:
        add(
            F.IRRELEVANT,
            "medium",
            gaps,
            audit.irrelevant,
            "query relevance",
            {"R": audit.metrics["R"]},
            "Some passages have weak query relevance.",
            "Local selection",
            S.FILTER,
        )
    if audit.duplicates:
        add(
            F.REDUNDANT,
            "medium",
            [],
            [i for g in audit.duplicates for i in g.members],
            "exact text or bidirectional NLI",
            {"D": audit.metrics["D"]},
            "Equivalent passages occupy context capacity.",
            "Local selection",
            S.DEDUP,
        )
    docs = {c.source.get("document_id", c.id) for c in audit.chunks}
    if len(audit.aspects) > 1 and gaps and (len(docs) <= 1 or audit.duplicates):
        add(
            F.CONCENTRATED,
            "medium",
            gaps,
            ids,
            "source and aspect distribution",
            {"sources": len(docs)},
            "Some required aspects have no independent supporting passage.",
            "Seek complementary passages",
            S.DIVERSIFY,
        )
    if exhausted or not ids:
        add(
            F.UNAVAILABLE,
            "high",
            gaps,
            [],
            "bounded search",
            {"observed_chunks": len(ids)},
            "The evidence examined does not supply a verified answer.",
            "Needs additional evidence",
            S.ABSTAIN,
        )
    return issues


def strategies(failures, cfg):
    enabled = {
        S.TARGET: cfg.targeted,
        S.DEDUP: cfg.dedup,
        S.DIVERSIFY: cfg.diversity,
        S.INVESTIGATE: cfg.investigate,
    }
    return [
        dict(strategy=f.strategy, failure=f.id, reason=f.explanation)
        for f in failures
        if enabled.get(f.strategy, True)
    ]


def subqueries(audit, models, cfg):
    q = audit.query
    doc = models.parse(q)
    anchors = [e.text for e in doc.ents]
    # Keep explicit subjects/possessors and qualifier clauses, including negation.
    anchors.extend(
        c.text
        for c in doc.noun_chunks
        if c.root.dep_ in ("poss", "nsubj", "pobj")
        and c.root.pos_ != "PRON"
        and not any(t.dep_ == "cc" for t in c)
    )
    anchors.extend(
        m.group()
        for m in re.finditer(
            r"\b[A-Za-z0-9]+(?:[-_./][A-Za-z0-9]+)+\b|\b[A-Z]{2,}\d*\b|\b\d{4}\b", q
        )
    )
    anchors.extend(
        m.group().rstrip("?.!")
        for m in re.finditer(
            r"\b(?:without|except|excluding|unless|not|never|before|after|during|under|for|of|in)\b[^,?;]*",
            q,
            re.IGNORECASE,
        )
    )
    anchors = list(dict.fromkeys(x.strip() for x in anchors if x.strip()))
    targets = [a.text for a in audit.aspects if a.status != "supported"]
    if audit.conflicts and cfg.investigate:
        targets.extend(a.text for a in audit.aspects)
    if not cfg.targeted or not targets:
        return [
            Subquery("", q, [], "Expand the original query within the candidate cap.")
        ]
    out = []
    seen = set()
    for a in targets:
        kept = [
            x
            for x in anchors
            if x.casefold() not in a.casefold()
            and not any(
                x.casefold() != y.casefold() and x.casefold() in y.casefold()
                for y in anchors
            )
        ]
        text = " ".join([a, *kept]).strip()
        if len(text) > 1500:
            text = q
        key = " ".join(text.casefold().split())
        if key not in seen:
            out.append(
                Subquery(
                    a,
                    text,
                    kept,
                    "Investigate conflicting evidence."
                    if audit.conflicts
                    else "Seek a span for this unsupported aspect.",
                )
            )
            seen.add(key)
    return out[: cfg.subqueries]
