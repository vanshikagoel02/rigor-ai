from dataclasses import asdict
from time import perf_counter
from uuid import uuid4

from ..auditor import IntegrityAuditor
from ..intelligence.scoring import CORRECT, INSUFFICIENT, SUFFICIENT
from ..models import ModelUnavailable
from ..retrieval.config import digest
from ..schemas import SourcedText
from .diagnosis import diagnose, strategies, subqueries, supported
from .schemas import Attempt, CorrectionConfig, FailureType, Result, Stop
from .selection import acceptance, blocked, investigate, reconstruct, state


def external_passages(texts):
    return [
        SourcedText(
            f"external-{i}-{digest(t)[:12]}",
            t,
            {"filename": f"Supplied passage {i}", "start": 0, "end": len(t)},
        )
        for i, t in enumerate(texts, 1)
        if t.strip()
    ]


def current_conflicts(old, new):
    by_pair = {
        tuple(
            sorted(
                (
                    r["first"]["chunk"],
                    r["second"]["chunk"],
                    r["first"]["text"],
                    r["second"]["text"],
                )
            )
        ): r
        for r in [*old, *new]
    }
    return list(by_pair.values())


def correct(
    query, models, *, provider=None, initial=None, initial_k=2, cfg=CorrectionConfig()
):
    start = perf_counter()
    if not isinstance(query, str) or not query.strip() or len(query) > 1500:
        raise ValueError("Enter a question of 1–1,500 characters.")
    if initial is None and provider is None:
        raise ValueError("Supply passages or a retrieval provider.")
    auditor = IntegrityAuditor(models=models)
    initial_search = {}
    if initial is None:
        initial, initial_search = provider.search(
            query, min(initial_k, cfg.chunks), cfg.tokens
        )
    else:
        initial = list(initial)
    search_time = perf_counter() - start
    if len(initial) > cfg.chunks:
        raise ValueError("Initial passages exceed the configured context count.")
    sources = {}
    sizes = {}
    audit_cache = {}

    def register(items):
        for item in items:
            if item.id in sources:
                if item != sources[item.id]:
                    raise ValueError("A stable evidence ID changed content.")
                continue
            sources[item.id] = item
            sizes[item.id] = len(
                models.graph("encoder")
                .tokenizer.encode(item.text, add_special_tokens=False)
                .ids
            )

    register(initial)
    if sum(sizes.values()) > cfg.tokens:
        raise ValueError("Initial passages exceed the token budget.")

    def audit(ids):
        key = tuple(ids)
        if key not in audit_cache:
            audit_cache[key] = auditor.audit(query, [sources[k] for k in ids])
        return audit_cache[key]

    selected = [p.id for p in initial]
    base = audit(selected)
    t = perf_counter()
    failures = diagnose(base)
    result = Result(
        uuid4().hex,
        query,
        "knowledge base" if provider else "external supplied passages",
        asdict(cfg),
        base,
        base,
        base.decision,
        Stop.LIMIT,
        failures,
        initial_search=initial_search,
        times={
            "Initial retrieval": search_time,
            "Initial audit": base.seconds,
            "Failure diagnosis": perf_counter() - t,
        },
    )
    result.conflicts = investigate(base, cfg)
    seen_queries = set()
    seen_states = {frozenset(selected)}
    for i in range(1, cfg.iterations + 1):
        best = result.final
        t = perf_counter()
        failures = diagnose(best)
        diag_time = perf_counter() - t
        if not cfg.enabled:
            result.stop = Stop.DISABLED
            break
        if any(f.category == FailureType.AMBIGUOUS for f in failures):
            result.stop = Stop.AMBIGUOUS
            break
        if best.decision == SUFFICIENT and not blocked(result.conflicts):
            result.stop = Stop.SUFFICIENT
            break
        attempt = Attempt(
            i,
            failures,
            strategies(failures, cfg),
            state(best),
            times={"Diagnosis": diag_time},
        )
        result.attempts.append(attempt)
        try:
            t = perf_counter()
            attempt.subqueries = subqueries(best, models, cfg)
            attempt.times["Subquery generation"] = perf_counter() - t
            result.suggestions = attempt.subqueries
            pool = list(selected)
            t = perf_counter()
            for slot, sub in enumerate(attempt.subqueries):
                if (
                    not provider
                    or result.retrieval_calls >= cfg.calls
                    or len(pool) >= min(32, len(selected) + cfg.candidates)
                ):
                    break
                key = digest(" ".join(sub.text.casefold().split()))
                if key in seen_queries:
                    continue
                seen_queries.add(key)
                result.retrieval_calls += 1
                items, trace = provider.search(sub.text, cfg.candidates, 8192)
                trace = dict(trace, aspect=sub.aspect)
                result.reranking_calls += int(
                    bool(trace.get("counts", {}).get("Reranker inputs"))
                )
                attempt.searches.append(trace)
                remaining_slots = min(32, len(selected) + cfg.candidates) - len(pool)
                allowance = max(
                    1, remaining_slots // max(1, len(attempt.subqueries) - slot)
                )
                taken = 0
                for item in items:
                    if taken >= allowance:
                        break
                    if item.id not in pool and len(pool) < min(
                        32, len(selected) + cfg.candidates
                    ):
                        register([item])
                        pool.append(item.id)
                        taken += 1
            attempt.times["Corrective retrieval"] = perf_counter() - t
            t = perf_counter()
            inspected = audit(pool)
            attempt.times["Candidate assessment"] = perf_counter() - t
            t = perf_counter()
            result.candidates_reviewed += len(set(pool) - set(selected))
            if inspected.chunks and inspected.metrics["X"] is None:
                # Dropping unchecked pairs could make a smaller context appear safe.
                attempt.model_status = "Uncertain assessment"
                attempt.reason = (
                    "The pooled evidence exceeded the contradiction assessment budget."
                )
                result.stop = Stop.UNCERTAIN
                break
            findings = investigate(inspected, cfg)
            result.conflicts = current_conflicts(result.conflicts, findings)
            attempt.conflicts = findings
            proposal, attempt.candidates = reconstruct(
                inspected, set(selected), sizes, cfg, result.conflicts
            )
            attempt.times["Evidence reconstruction"] = perf_counter() - t
            t = perf_counter()
            revised = audit(proposal)
            attempt.times["Re-audit"] = perf_counter() - t
            attempt.proposed = state(revised)
            attempt.added = [k for k in proposal if k not in selected]
            attempt.removed = [k for k in selected if k not in proposal]
            attempt.retained = [k for k in selected if k in proposal]
            allowed, attempt.reason = acceptance(best, revised, result.conflicts)
            repeated = frozenset(proposal) in seen_states
            if repeated:
                allowed = False
                attempt.reason = "Previously examined evidence set."
            attempt.accepted = not repeated and (allowed or not cfg.rollback)
            if attempt.accepted:
                if not allowed:
                    attempt.reason = "Experimental rollback ablation: " + attempt.reason
                result.final = revised
                selected = proposal
            if blocked(result.conflicts):
                result.stop = Stop.CONFLICT
                break
            if result.final.decision == SUFFICIENT:
                result.stop = Stop.SUFFICIENT
                break
            if not provider:
                result.stop = Stop.EXTERNAL
                break
            if result.retrieval_calls >= cfg.calls:
                result.stop = Stop.BUDGET
                break
            if repeated:
                result.stop = Stop.REPEATED
                break
            if not attempt.accepted:
                result.stop = Stop.NO_GAIN if attempt.added else Stop.UNAVAILABLE
                break
            seen_states.add(frozenset(proposal))
        except (ValueError, ModelUnavailable, OSError) as exc:
            attempt.reason = str(exc)
            attempt.model_status = "incomplete"
            result.errors.append(str(exc))
            result.stop = Stop.ERROR
            break
    result.decision = result.final.decision
    if blocked(result.conflicts) or result.stop in (
        Stop.ERROR,
        Stop.AMBIGUOUS,
        Stop.UNCERTAIN,
    ):
        result.decision = CORRECT if result.final.chunks else INSUFFICIENT
    result.tokens = sum(sizes[k] for k in selected)
    result.recovered = sorted(supported(result.final) - supported(base))
    result.remaining = [a.text for a in result.final.aspects if a.status != "supported"]
    result.final_failures = diagnose(
        result.final,
        result.stop in (Stop.REPEATED, Stop.UNAVAILABLE, Stop.EXTERNAL, Stop.BUDGET)
        and bool(result.remaining),
    )
    result.sources = {k: asdict(v) for k, v in sources.items()}
    for stage, a in (("initial", base), ("final", result.final)):
        if provider is not None and hasattr(provider, "citations"):
            result.citations[stage] = provider.citations(a)
        else:
            result.citations[stage] = [
                dict(
                    aspect=aspect.text,
                    **asdict(span),
                    source=sources[span.chunk].source,
                )
                for aspect in a.aspects
                for span in aspect.evidence
            ]
    result.times["Total"] = perf_counter() - start
    return result
