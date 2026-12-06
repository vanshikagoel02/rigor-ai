"""Controlled, independently labelled correction experiments (English, CPU)."""

import argparse
import csv
import json
from dataclasses import asdict, replace
from itertools import groupby
from math import log2
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from src.auditor import IntegrityAuditor
from src.correction.controller import correct
from src.correction.demos import DATA, DEMOS, cases, load_case
from src.correction.schemas import CorrectionConfig
from src.correction.selection import state
from src.models import Models
from src.retrieval.config import digest
from src.retrieval.storage import KnowledgeBase

BASELINES = ("Initial", "Naive expansion", "Targeted", "Full")
SWITCHES = {
    "No targeted queries": "targeted",
    "No deduplication": "dedup",
    "No diversity": "diversity",
    "No investigation": "investigate",
    "No rollback": "rollback",
    "No correction": "enabled",
}


def evidence(case, ids, sources):
    selected = [sources[k] for k in ids]

    def matches(label, source):
        return (
            label["file"] == source["source"].get("filename")
            and label["quote"] in source["text"]
        )

    aspects = {
        a
        for a, labels in case["essential"].items()
        if any(matches(label, s) for label in labels for s in selected)
    }
    relevant = [
        any(
            matches(label, s)
            for labels in case["essential"].values()
            for label in labels
        )
        for s in selected
    ]
    return aspects, relevant


def ratio(a, b):
    return a / b if b else None


def scores(case, initial, final, proposals, sources, decision, attempted, accepted):
    annotations = set(case["essential"])
    first, _ = evidence(case, initial, sources)
    last, rel = evidence(case, final, sources)
    adequate = bool(case["answerable"] and last == annotations)
    relevant_files = {
        v["file"] for labels in case["essential"].values() for v in labels
    }
    relevant_files_seen = {
        sources[k]["source"]["filename"] for k, hit in zip(final, rel) if hit
    }
    harmful = prevented = 0
    for before, after, accept in proposals:
        prior = evidence(case, before, sources)[0]
        proposed = evidence(case, after, sources)[0]

        def both(ids):
            return bool(case["conflict_files"]) and set(case["conflict_files"]) <= {
                sources[k]["source"]["filename"] for k in ids
            }

        if prior - proposed or (both(after) and not both(before)):
            harmful += 1
            prevented += int(not accept)
    dcg = sum(hit / log2(i + 2) for i, hit in enumerate(rel))
    ideal = sum(1 / log2(i + 2) for i in range(min(5, len(relevant_files))))
    return dict(
        complete=int(adequate) if case["answerable"] else None,
        aspect_recall=ratio(len(last), len(annotations))
        if case["answerable"]
        else None,
        correction_success=int(adequate) if case["repairable"] else None,
        false_accept=int(not adequate) if accepted else None,
        preserved=len(first & last),
        previous=len(first),
        degraded=harmful,
        prevented=prevented,
        attempt_count=len(proposals),
        abstained=int(decision != "Sufficient") if not case["answerable"] else None,
        unnecessary=int(attempted) if case["initial_sufficient"] else None,
        precision=sum(rel) / 5 if case["answerable"] else None,
        recall=ratio(len(relevant_files_seen), len(relevant_files))
        if case["answerable"]
        else None,
        mrr=next((1 / i for i, hit in enumerate(rel, 1) if hit), 0)
        if case["answerable"]
        else None,
        ndcg=ratio(dcg, ideal) if case["answerable"] else None,
    )


def trial(case, mode, provider, seed, models, cfg):
    start = perf_counter()
    base = (
        correct(
            case["query"],
            models,
            initial=seed,
            provider=provider,
            cfg=replace(cfg, enabled=False),
        )
        if mode in ("Naive expansion", "Targeted")
        else None
    )
    if base is None:
        settings = (
            replace(cfg, enabled=False)
            if mode == "Initial"
            else replace(cfg, **{SWITCHES[mode]: False})
            if mode in SWITCHES
            else cfg
        )
        result = correct(
            case["query"], models, initial=seed, provider=provider, cfg=settings
        )
    else:
        result = base
        if mode == "Naive expansion" or base.initial.decision != "Sufficient":
            from src.correction.diagnosis import subqueries
            from src.correction.schemas import Attempt, Stop

            questions = (
                [case["query"]]
                if mode == "Naive expansion"
                else [s.text for s in subqueries(base.initial, models, cfg)]
            )
            pool = dict((p.id, p) for p in seed) if mode == "Targeted" else {}
            trace = Attempt(1, [], [], state(base.initial))
            for q in dict.fromkeys(questions):
                if result.retrieval_calls >= cfg.calls:
                    break
                result.retrieval_calls += 1
                found, search = provider.search(q, cfg.candidates, 8192)
                result.reranking_calls += int(
                    bool(search["counts"].get("Reranker inputs"))
                )
                trace.searches.append(search)
                for p in found:
                    pool.setdefault(p.id, p)
            selected = []
            used = 0
            for p in pool.values():
                if (
                    len(selected) < cfg.chunks
                    and used + p.source["tokens"] <= cfg.tokens
                ):
                    selected.append(p)
                    used += p.source["tokens"]
            result.sources.update({p.id: asdict(p) for p in pool.values()})
            result.candidates_reviewed = len(set(pool) - {p.id for p in seed})
            result.final = IntegrityAuditor(models=models).audit(
                case["query"], selected
            )
            result.decision = result.final.decision
            result.tokens = used
            trace.proposed = state(result.final)
            trace.accepted = set(trace.before["ids"]) != set(trace.proposed["ids"])
            trace.reason = "Baseline uses its fixed selection rule."
            trace.times["Re-audit"] = result.final.seconds
            result.attempts = [trace]
            result.stop = (
                Stop.SUFFICIENT if result.decision == "Sufficient" else Stop.LIMIT
            )
    initial = state(result.initial)
    final = state(result.final)
    proposals = [
        (a.before["ids"], a.proposed["ids"], a.accepted)
        for a in result.attempts
        if a.proposed
    ]
    accepted = any(a.accepted for a in result.attempts)
    row = dict(
        id=case["id"],
        split=case["split"],
        scenario=case["scenario"],
        method=mode,
        initial=initial["ids"],
        final=final["ids"],
        decision=result.decision,
        stop=result.stop,
        accepted=accepted,
        initial_ris=initial["score"],
        final_ris=final["score"],
        ris_delta=final["score"] - initial["score"]
        if None not in (initial["score"], final["score"])
        else None,
        calls=result.retrieval_calls,
        reranks=result.reranking_calls,
        candidates=result.candidates_reviewed,
        iterations=len(result.attempts),
        audit_ms=1000
        * sum(
            a.times.get("Re-audit", 0) + a.times.get("Candidate assessment", 0)
            for a in result.attempts
        ),
        latency_ms=(perf_counter() - start) * 1000,
        tokens=result.tokens,
        **scores(
            case,
            initial["ids"],
            final["ids"],
            proposals,
            result.sources,
            result.decision,
            bool(result.attempts),
            accepted,
        ),
    )
    return row, result


def aggregate(rows):
    def mean(key):
        vals = [r[key] for r in rows if r[key] is not None]
        return sum(vals) / len(vals) if vals else None

    def total(k):
        return sum(r[k] for r in rows)

    return dict(
        n=len(rows),
        answerable=sum(r["complete"] is not None for r in rows),
        repairable=sum(r["correction_success"] is not None for r in rows),
        **{
            k: mean(k)
            for k in (
                "complete",
                "aspect_recall",
                "correction_success",
                "false_accept",
                "abstained",
                "unnecessary",
                "precision",
                "recall",
                "mrr",
                "ndcg",
                "calls",
                "reranks",
                "candidates",
                "iterations",
                "tokens",
                "ris_delta",
            )
        },
        preservation=ratio(total("preserved"), total("previous")),
        degradation=ratio(total("degraded"), total("attempt_count")),
        rollback_effectiveness=ratio(total("prevented"), total("degraded")),
        attempted_proposals=total("attempt_count"),
        degraded_proposals=total("degraded"),
        prevented_proposals=total("prevented"),
        median_ms=median(r["latency_ms"] for r in rows),
        median_additional_assessment_ms=median(r["audit_ms"] for r in rows),
    )


def csvout(path, rows):
    with path.open("w", encoding="utf8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def benchmark(out, part=None, ablations=True):
    out.mkdir(parents=True, exist_ok=True)
    models = Models()
    cfg = CorrectionConfig()
    entries = [x for x in cases() if not part or x["split"] == part]
    rows = []
    methods = [*BASELINES, *(SWITCHES if ablations else [])]
    with (
        TemporaryDirectory() as tmp,
        (out / "correction_attempts.jsonl").open("w", encoding="utf8") as attempts,
    ):
        db = KnowledgeBase(Path(tmp) / "benchmark.db")
        for c in entries:
            provider, seed = load_case(db, models, c)
            for method in methods:
                row, result = trial(c, method, provider, seed, models, cfg)
                rows.append(row)
                for a in result.attempts:
                    record = asdict(a)
                    record["searches"] = [
                        {
                            k: v
                            for k, v in s.items()
                            if k in ("query", "aspect", "method", "selected", "counts")
                        }
                        for s in a.searches
                    ]
                    record["candidates"] = [
                        {k: v for k, v in v.items() if k not in ("text", "source")}
                        for v in a.candidates
                    ]
                    attempts.write(
                        json.dumps(
                            dict(id=c["id"], method=method, **record),
                            ensure_ascii=False,
                        )
                        + "\n"
                    )
                if method == "Full" and c["id"] in DEMOS.values():
                    d = out / "demo_traces"
                    d.mkdir(exist_ok=True)
                    (d / (c["id"] + ".json")).write_text(
                        json.dumps(result.data(), ensure_ascii=False), encoding="utf8"
                    )
            print(c["id"], flush=True)
    (out / "correction_predictions.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in rows), encoding="utf8"
    )

    def groups(keys, subset):
        def key(row):
            return tuple(row[k] for k in keys)

        return [
            dict(zip(keys, k), **aggregate(list(g)))
            for k, g in groupby(sorted(subset, key=key), key)
        ]

    main = groups(("split", "method"), [r for r in rows if r["method"] in BASELINES])
    csvout(out / "baseline_comparison.csv", main)
    csvout(out / "correction_metrics.csv", [r for r in main if r["method"] == "Full"])
    csvout(
        out / "failure_category_metrics.csv",
        groups(("split", "scenario"), [r for r in rows if r["method"] == "Full"]),
    )
    if ablations:
        csvout(
            out / "ablation_results.csv",
            groups(
                ("split", "method"),
                [r for r in rows if r["method"] in SWITCHES or r["method"] == "Full"],
            ),
        )
    (out / "benchmark_config.json").write_text(
        json.dumps(
            dict(
                dataset_sha256=digest(DATA.read_bytes()),
                controlled_initial=True,
                config=asdict(cfg),
                methods=methods,
                models=models.manifest,
                policy=result.final.policy,
                initialization_s=models.load_seconds,
            ),
            indent=2,
        ),
        encoding="utf8",
    )
    summary = [
        "# Controlled corrective retrieval experiment",
        "",
        f"{len(entries)} authored cases. All methods received the same initial evidence and final context limits. Times include warm model work and depend on hardware.",
        "",
        "| Split | Method | Cases | Complete evidence / answerable | Successful repairs / repairable | Appropriate abstentions / needed | Median ms |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for r in main:
        block = [
            x for x in rows if x["split"] == r["split"] and x["method"] == r["method"]
        ]

        def count(key):
            v = [x[key] for x in block if x[key] is not None]
            return f"{sum(v)}/{len(v)}"

        summary.append(
            f"| {r['split']} | {r['method']} | {r['n']} | {count('complete')} | {count('correction_success')} | {count('abstained')} | {r['median_ms']:.1f} |"
        )
    (out / "benchmark_summary.md").write_text(
        "\n".join(summary) + "\n", encoding="utf8"
    )
    from evaluation.correction_figures import figures

    figures(out)


def natural_benchmark(out, split=None):
    """Pair all four methods on the same naturally ranked top-two seed per question."""
    out.mkdir(parents=True, exist_ok=True)
    models = Models()
    cfg = CorrectionConfig()
    rows = []
    with TemporaryDirectory() as tmp:
        store = KnowledgeBase(Path(tmp) / "natural.db")
        for case in cases():
            if split and case["split"] != split:
                continue
            provider, _ = load_case(store, models, case)
            seed, search = provider.search(case["query"], 2, cfg.tokens)
            hit, _ = evidence(
                case, [p.id for p in seed], {p.id: asdict(p) for p in seed}
            )
            initial_ok = case["answerable"] and len(hit) == len(case["essential"])
            labelled = dict(
                case,
                initial_sufficient=initial_ok,
                repairable=case["answerable"] and not initial_ok,
            )
            for method in BASELINES:
                row, _ = trial(labelled, method, provider, seed, models, cfg)
                row["initial_search_ms"] = 1000 * search["times"]["Total search"]
                row["initial_method"] = search["method"]
                row["latency_ms"] += row["initial_search_ms"]
                rows.append(row)
    (out / "natural_predictions.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in rows), encoding="utf8"
    )
    csvout(
        out / "natural_comparison.csv",
        [
            dict(
                split=part,
                method=m,
                **aggregate(
                    [r for r in rows if r["split"] == part and r["method"] == m]
                ),
            )
            for part in sorted({r["split"] for r in rows})
            for m in BASELINES
        ],
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--output", type=Path, default=Path("evaluation/results/phase3")
    )
    parser.add_argument("--split", choices=["dev", "test"])
    parser.add_argument("--no-ablations", action="store_true")
    parser.add_argument("--natural-only", action="store_true")
    a = parser.parse_args()
    if not a.natural_only:
        benchmark(a.output, a.split, not a.no_ablations)
    natural_benchmark(a.output, a.split)
