"""Compare acceptance policies on fixed, source-separated regression fixtures."""

import argparse
from collections import Counter
from dataclasses import asdict
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
import platform
from statistics import median
from time import perf_counter
import tempfile

from src.baseline.auditor import IntegrityAuditor as Original
from src.auditor import IntegrityAuditor
from src.config import load_policy
from src.intelligence.relevance import assess
from src.intelligence.scoring import SUFFICIENT
from src.models import Models
from src.schemas import Chunk

BASE = Path(__file__).resolve().parent
DATA = BASE / "datasets" / "regression.jsonl"


def ratio(a, b):
    return a / b if b else None


def binary_metrics(rows):
    pairs = [(row["label"] == SUFFICIENT, row["accepted"]) for row in rows]
    counts = Counter(pairs)
    tp, tn, fp, fn = [
        counts[x] for x in [(True, True), (False, False), (False, True), (True, False)]
    ]
    pos, neg = ratio(2 * tp, 2 * tp + fp + fn), ratio(2 * tn, 2 * tn + fp + fn)
    return dict(
        n=len(rows),
        tp=tp,
        tn=tn,
        fp=fp,
        fn=fn,
        accuracy=ratio(tp + tn, len(rows)),
        precision=ratio(tp, tp + fp),
        recall=ratio(tp, tp + fn),
        macro_f1=ratio(
            sum(x for x in (pos, neg) if x is not None),
            sum(x is not None for x in (pos, neg)),
        ),
        false_acceptance=ratio(fp, fp + tn),
        false_abstention=ratio(fn, fn + tp),
    )


def pairs_metrics(rows, name):
    tp = fp = fn = 0
    for row in rows:
        gold, pred = (
            set(map(tuple, row[key][name])) for key in ("reference", "diagnostics")
        )
        tp += len(gold & pred)
        fp += len(pred - gold)
        fn += len(gold - pred)
    return dict(
        tp=tp, fp=fp, fn=fn, precision=ratio(tp, tp + fp), recall=ratio(tp, tp + fn)
    )


def read_cases():
    cases = [json.loads(line) for line in DATA.read_text(encoding="utf8").splitlines()]
    dev, test = [
        {c["source"] for c in cases if c["split"] == split} for split in ("dev", "test")
    ]
    if dev & test:
        raise ValueError("Source leakage between development and test.")
    for c in cases:
        for e in c["evidence"]:
            assert c["chunks"][e["rank"] - 1][e["start"] : e["end"]] == e["text"]
    return cases


def run(split="all"):
    cases = [c for c in read_cases() if split == "all" or c["split"] == split]
    p = load_policy()
    rows, summary, load = [], {}, {}
    for method in ("original", "semantic_only", "phase1"):
        m = Models() if method != "original" else None
        original = Original()
        engine = IntegrityAuditor(models=m, policy=p) if method == "phase1" else None
        if m:
            m.graph("encoder")
            if engine:
                m.graph("qa")
                m.graph("nli")
                _ = m.parser
        load[method] = m.load_seconds if m else 0
        for case in cases:
            q, chunks = case["query"], case["chunks"]
            if m:
                m.cache.clear()  # consistent cold-text, warm-model latency
            started = perf_counter()
            valid = (
                isinstance(q, str)
                and q.strip()
                and isinstance(chunks, list)
                and chunks
                and all(isinstance(x, str) and x.strip() for x in chunks)
            )
            diagnostics = dict(conflicts=[], duplicates=[], evidence=[])
            if method == "phase1":
                audit = engine.audit(q, chunks)
                score, status = audit.score, audit.decision
                ranks = {c.id: c.rank for c in audit.chunks}
                diagnostics["duplicates"] = sorted(
                    [
                        sorted([ranks[i], ranks[j]])
                        for g in audit.duplicates
                        for i, j in combinations(g.members, 2)
                    ]
                )
                diagnostics["conflicts"] = sorted(
                    [
                        sorted([ranks[x.first.chunk], ranks[x.second.chunk]])
                        for x in audit.conflicts
                    ]
                )
                diagnostics["evidence"] = [
                    dict(rank=ranks[e.chunk], start=e.start, end=e.end, text=e.text)
                    for a in audit.aspects
                    for e in a.evidence
                ]
                diagnostics["aspects"] = {a.text: a.status for a in audit.aspects}
            elif not valid:
                score, status = None, "Insufficient"
            elif method == "original":
                old = original.audit(q, chunks)
                score, status = old.score, old.status
            else:
                _, score = assess(
                    q,
                    [Chunk(str(i), i, s) for i, s in enumerate(chunks, 1)],
                    m,
                    False,
                    p,
                )
                status = SUFFICIENT if score >= p.semantic_only_accept else "Abstain"
            rows.append(
                dict(
                    method=method,
                    id=case["id"],
                    source=case["source"],
                    split=case["split"],
                    category=case["category"],
                    label=case["label"],
                    status=status,
                    score=score,
                    accepted=status in {SUFFICIENT, "Safe"},
                    seconds=perf_counter() - started,
                    diagnostics=diagnostics if engine else None,
                    reference={
                        k: case[k] for k in ("evidence", "conflicts", "duplicates")
                    },
                )
            )
        for s in sorted({c["split"] for c in cases}):
            group = [r for r in rows if r["method"] == method and r["split"] == s]
            info = dict(
                binary_metrics(group),
                median_latency_s=median(r["seconds"] for r in group),
            )
            info["by_category"] = {
                k: binary_metrics([r for r in group if r["category"] == k])
                for k in sorted({r["category"] for r in group})
            }
            if engine:
                info["decision_accuracy"] = sum(
                    r["status"] == r["label"] for r in group
                ) / len(group)
                info["pairs"] = {
                    k: pairs_metrics(group, k) for k in ("duplicates", "conflicts")
                }
            summary.setdefault(s, {})[method] = info
    return dict(
        task="Accept only sufficient evidence; Needs correction and Insufficient both abstain.",
        baseline_commit="d3a2b9cbffecad6016782583716b125b961f2d8a",
        dataset_sha256=sha256(DATA.read_bytes()).hexdigest(),
        policy=asdict(p),
        model_manifest=m.manifest,
        parser=m.parser.meta["version"],
        platform=platform.platform(),
        python=platform.python_version(),
        cold_model_init_s=load,
        summary=summary,
        predictions=rows,
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--split", choices=["dev", "test", "all"], default="all")
    cli.add_argument("--output", type=Path, default=BASE / "results" / "benchmark.json")
    args = cli.parse_args()
    result = run(args.split)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", dir=args.output.parent, delete=False, encoding="utf8"
    ) as target:
        json.dump(result, target, ensure_ascii=False, allow_nan=False, indent=2)
        target.write("\n")
    Path(target.name).replace(args.output)
    for split, methods in result["summary"].items():
        for method, stats in methods.items():
            print(
                split,
                method,
                {
                    k: stats[k]
                    for k in ("n", "tp", "tn", "fp", "fn", "accuracy", "macro_f1")
                },
            )
