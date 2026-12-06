"""Evaluate observed passages, investigate conflicting claims and compare evidence sets."""

import re
from dataclasses import asdict
from itertools import combinations

from ..intelligence.scope import periods, separate
from ..intelligence.scoring import SUFFICIENT
from .diagnosis import supported


def state(audit):
    return dict(
        ids=[c.id for c in audit.chunks],
        score=audit.score,
        metrics=audit.metrics,
        decision=audit.decision,
        supported=sorted(supported(audit)),
        aspects={a.text: a.status for a in audit.aspects},
        conflicts=[(v.first.chunk, v.second.chunk) for v in audit.conflicts],
    )


def investigate(audit, cfg):
    chunks = {c.id: c for c in audit.chunks}
    findings = []
    for f in audit.conflicts:
        a, b = chunks[f.first.chunk], chunks[f.second.chunk]
        record = dict(
            first=asdict(f.first),
            second=asdict(f.second),
            sources=[a.source, b.source],
            status="Potential contradiction requiring investigation",
            score=f.score,
            retired=None,
            witness=None,
        )
        if cfg.investigate:
            record["status"] = "Unresolved material contradiction"
            if separate(f.first.text, f.second.text):
                record["status"] = "Different scope"
            else:
                for old, other in ((a, b), (b, a)):
                    name = old.source.get("filename")
                    if not name:
                        continue
                    for witness in audit.chunks:
                        if (
                            witness.source.get("document_id") in cfg.trusted_revisions
                            and witness.id != old.id
                            and (
                                witness.id == other.id
                                or (
                                    f.first if other.id == a.id else f.second
                                ).text.casefold()
                                in witness.text.casefold()
                            )
                            and re.search(
                                r"(?:^|[.!?]\s+)This\s+(?:(?:notice|document|revision)\s+)?(?:supersedes|replaces)\s+"
                                + re.escape(name)
                                + r"(?![\w-]|\.\w)",
                                witness.text,
                                re.IGNORECASE,
                            )
                            and any(
                                cell.chunk == witness.id and cell.status == "supported"
                                for asp in audit.aspects
                                for cell in asp.matrix
                            )
                            and not separate(witness.text, other.text)
                        ):
                            record.update(
                                status="Resolved by explicit source revision",
                                retired=old.id,
                                witness=witness.id,
                            )
                            break
                    if record["retired"]:
                        break
        findings.append(record)
    if cfg.investigate:
        # Report explicit, distinct policy periods even when Phase 1 excluded the pair from NLI.
        for a, b in combinations(audit.chunks, 2):
            left, right = periods(a.text), periods(b.text)
            if not (left and right and left.isdisjoint(right)):
                continue

            def field(text):
                return (
                    re.sub(r"\b(?:19|20)\d{2}\b", "YEAR", text.casefold())
                    .split(" is ")[0]
                    .strip()
                )

            if " is " not in a.text.lower() or field(a.text) != field(b.text):
                continue
            findings.append(
                dict(
                    first=dict(chunk=a.id, text=a.text, start=0, end=len(a.text)),
                    second=dict(chunk=b.id, text=b.text, start=0, end=len(b.text)),
                    sources=[a.source, b.source],
                    status="Different scope",
                    score=None,
                    retired=None,
                    witness=None,
                    periods=[sorted(left), sorted(right)],
                )
            )
    return findings


def blocked(findings):
    return [
        r
        for r in findings
        if r["status"]
        not in ("Different scope", "Resolved by explicit source revision")
    ]


def reconstruct(audit, old, sizes, cfg, findings):
    chunks = {c.id: c for c in audit.chunks}
    idx = {c.id: i for i, c in enumerate(audit.chunks)}
    support = {k: set() for k in chunks}
    for a in audit.aspects:
        for cell in a.matrix:
            if cell.status == "supported":
                support[cell.chunk].add(a.text)
    forced = {
        f[side]["chunk"] for f in blocked(findings) for side in ("first", "second")
    }
    retired = {f["retired"] for f in findings if f["retired"]}
    witnesses = {f["witness"] for f in findings if f["witness"]}
    reasons = {
        k: "Explicitly superseded by a designated revision source" for k in retired
    }
    pool = set(chunks) - retired
    if cfg.dedup:
        for group in audit.duplicates:
            members = sorted(
                pool.intersection(group.members),
                key=lambda k: (
                    k not in forced | witnesses,
                    -len(support[k]),
                    -chunks[k].relevance,
                    -len(chunks[k].text),
                    k,
                ),
            )
            if not members:
                continue
            rep = members[0]
            for k in members[1:]:
                if k not in forced | witnesses and support[k] <= support[rep]:
                    pool.remove(k)
                    reasons[k] = f"Equivalent passage represented by {rep}"
    selected = []
    covered = set()
    remaining = cfg.tokens
    while pool and len(selected) < cfg.chunks:
        eligible = [
            k
            for k in pool
            if sizes[k] <= remaining
            and (
                k in forced | witnesses
                or support[k]
                or (k in old and chunks[k].relevance >= cfg.min_relevance)
            )
        ]
        if not eligible:
            break

        def priority(k):
            similarity = (
                max(
                    (audit.similarity_matrix[idx[k]][idx[s]] for s in selected),
                    default=0,
                )
                if audit.similarity_matrix
                else 0
            )
            score = (
                cfg.mmr_lambda * chunks[k].relevance - (1 - cfg.mmr_lambda) * similarity
                if cfg.diversity
                else chunks[k].relevance
            )
            return (
                k in forced | witnesses,
                len(support[k] - covered),
                bool(support[k]),
                score,
                k in old,
            )

        k = max(sorted(eligible), key=priority)
        reasons[k] = (
            "Preserve conflict or revision evidence"
            if k in forced | witnesses
            else (
                "Adds supported aspects: " + ", ".join(sorted(support[k] - covered))
                if support[k] - covered
                else "Retained supporting context"
            )
        )
        selected.append(k)
        covered.update(support[k])
        remaining -= sizes[k]
        pool.remove(k)
    for k in pool:
        reasons[k] = (
            "No accepted aspect support"
            if not support[k]
            else "Context budget or lower marginal contribution"
        )
    trace = [
        dict(
            chunk=k,
            source=v.source,
            text=v.text,
            aspects=sorted(support[k]),
            relevance=v.relevance,
            tokens=sizes[k],
            selected=k in selected,
            reason=reasons[k],
        )
        for k, v in chunks.items()
    ]
    return selected, trace


def acceptance(before, after, findings):
    if blocked(findings) or after.conflicts:
        return False, "Unresolved conflicting claims require abstention."
    witnesses = {f["witness"] for f in findings if f["witness"]}
    if not witnesses <= {c.id for c in after.chunks}:
        return False, "A required source revision did not fit in the proposed context."
    old, new = supported(before), supported(after)
    if old - new:
        return False, "The proposal loses previously supported aspects."
    if before.score is not None and after.score is None:
        return False, "A required assessment became unavailable."
    if new - old:
        return (
            True,
            "The re-audit recovered essential evidence and preserved prior support.",
        )
    if before.conflicts and not after.conflicts:
        return True, "A designated revision resolved the conflict."
    if before.decision != SUFFICIENT and after.decision == SUFFICIENT:
        return True, "The re-audit now passes the centralized release gates."
    for key in ("C", "S"):
        x, y = before.metrics[key], after.metrics[key]
        if x is not None and (y is None or y < x):
            return False, "Coverage or sufficiency decreased."
    if (
        before.metrics["D"] is not None
        and after.metrics["D"] is not None
        and after.metrics["D"] < before.metrics["D"]
    ):
        return True, "Redundancy decreased with supported aspects preserved."
    if (
        len(after.irrelevant) < len(before.irrelevant)
        and after.chunks
        and after.score is not None
        and (before.score is None or after.score >= before.score)
    ):
        return True, "Weak evidence was removed without degrading the audit."
    return False, "No evidence gain justified replacing the previous context."
