"""Compare candidate ranking and evidence retrieval on fixed corpora."""

import argparse
import csv
from dataclasses import asdict, replace
import hashlib
import json
from math import log2
from pathlib import Path
import platform
from statistics import median, mean
from tempfile import TemporaryDirectory
from time import perf_counter
from reportlab.graphics.shapes import Drawing, String, Rect
from reportlab.graphics import renderSVG
from reportlab.lib import colors

from src.models import Models
from src.retrieval.config import IndexConfig, SearchConfig, METHODS, digest
from src.retrieval.storage import KnowledgeBase
from src.retrieval.search import Retriever, BM25

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "datasets" / "retrieval_controlled.json"
REV = "1908d6afbbead072334abe2965f91bd2709910ab"
PUBLIC_SHA = "c20b638ca82b21d04fe12e14ff417ad05153d4d215a65de54497fca4e972f7c6"
METRICS = ("precision", "recall", "mrr", "ndcg", "aspect_recall", "complete")


def measures(order, groups, k):
    relevant = set().union(*groups)
    if not relevant:
        return dict.fromkeys(METRICS)
    hits = [int(x in relevant) for x in order[:k]]
    covered = sum(bool(g.intersection(order[:k])) for g in groups)
    ideal = sum(1 / log2(i + 2) for i in range(min(k, len(relevant))))
    return dict(
        precision=sum(hits) / k,
        recall=sum(hits) / len(relevant),
        mrr=next((1 / (i + 1) for i, hit in enumerate(hits) if hit), 0),
        ndcg=sum(hit / log2(i + 2) for i, hit in enumerate(hits)) / ideal,
        aspect_recall=covered / len(groups),
        complete=int(covered == len(groups)),
    )


def controlled():
    data = json.loads(DATA.read_text(encoding="utf8"))
    docs = data["corpora"]
    qs = data["questions"]
    assert not set(docs["test"]) & set(docs["dev"])
    assert not {q["family"] for q in qs if q["split"] == "dev"} & {
        q["family"] for q in qs if q["split"] == "test"
    }
    for split, corpus in docs.items():
        yield split, corpus, [q for q in qs if q["split"] == split]


def public_cases(path, count):
    from pyarrow.parquet import ParquetFile

    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != PUBLIC_SHA:
            raise ValueError("Unexpected HotpotQA revision.")
    for r in next(ParquetFile(path).iter_batches(batch_size=count)).to_pylist():
        ctx = dict(zip(r["context"]["title"], r["context"]["sentences"], strict=True))
        docs = {
            title: title + "\n\n" + " ".join(t.strip() for t in ss)
            for title, ss in ctx.items()
        }
        fs = r["supporting_facts"]
        refs = [
            dict(doc=d, span=ctx[d][i].strip())
            for d, i in zip(fs["title"], fs["sent_id"], strict=True)
        ]
        yield (
            "public",
            docs,
            [
                dict(
                    family=r["id"],
                    query=r["question"],
                    category=r["type"],
                    aspects=refs,
                )
            ],
        )


def evaluate(corpora, svc, cfg):
    rows = []
    build = []
    for seq, (split, docs, qs) in enumerate(corpora):
        kb = svc.store.create(f"{split}-{seq}")
        ids = {}
        t = perf_counter()
        for i, (key, text) in enumerate(docs.items()):
            doc, status, error = svc.store.add(
                kb, f"source-{i + 1:03}.txt", text.encode(), svc.models
            )
            if status not in {"indexed", "duplicate"}:
                raise ValueError(error)
            ids[key] = doc
        snap = svc.store.snapshot(kb, svc.models)
        svc.lex_snapshot = snap
        svc.lex = BM25(snap.passages)
        build.append(
            dict(
                split=split,
                documents=len(docs),
                chunks=len(snap.passages),
                seconds=perf_counter() - t,
            )
        )
        for q in qs:
            groups = []
            for ref in q["aspects"]:
                name, span = ref["doc"], ref["span"]
                a = docs[name].index(span)
                b = a + len(span)
                group = {
                    p.id
                    for p in snap.passages
                    if p.doc_id == ids[name] and p.start <= a and p.end >= b
                }
                if not group:
                    raise ValueError(f"Missing reference span for {q['family']}")
                groups.append(group)
            for method in METHODS:
                svc.models.cache.pop(q["query"], None)
                config = replace(cfg, strategy=method)
                if split == "public":
                    run, parts = svc.search(kb, q["query"], config)
                    audit = None
                else:
                    run, parts, audit = svc.audit(kb, q["query"], config)
                rows.append(
                    dict(
                        split=split,
                        id=q["family"],
                        category=q["category"],
                        method=method,
                        reference=[sorted(g) for g in groups],
                        ordered=run.selected,
                        trace=[asdict(run.hits[p.id]) for p in parts],
                        metrics=measures(run.selected, groups, cfg.top_k),
                        seconds=run.times,
                        audit=audit.decision if audit else None,
                    )
                )
    return rows, build


def aggregate(rows):
    positive = [r for r in rows if r["reference"]]
    negative = [r for r in rows if not r["reference"] and r["audit"] is not None]
    audittimes = [
        r["seconds"]["Integrity auditing"] for r in rows if r["audit"] is not None
    ]
    return dict(
        n=len(rows),
        answerable=len(positive),
        **{
            k: mean(r["metrics"][k] for r in positive) if positive else None
            for k in METRICS
        },
        search_ms=1000 * median(r["seconds"]["Total search"] for r in rows),
        rerank_ms=1000 * median(r["seconds"].get("Reranking", 0) for r in rows),
        audit_ms=1000 * median(audittimes) if audittimes else None,
        unanswerable=len(negative),
        insufficient=sum(r["audit"] == "Insufficient" for r in negative),
        withheld=sum(r["audit"] != "Sufficient" for r in negative),
    )


def write(out, rows, config):
    out.mkdir(parents=True, exist_ok=True)
    summary = {}
    csvrows = []
    lines = [
        "# Retrieval benchmark",
        "",
        f"K = {config['search']['top_k']}. Ranking metrics average over answerable questions.",
        "",
        "| Split | Method | Answerable | P@K | R@K | MRR@K | nDCG@K | Aspect recall | Complete | Median search (ms) |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for split in dict.fromkeys(r["split"] for r in rows):
        summary[split] = {}
        for method in METHODS:
            group = [r for r in rows if r["split"] == split and r["method"] == method]
            stats = aggregate(group)
            csvrows.append(dict(split=split, method=method, **stats))
            summary[split][method] = dict(
                **stats,
                categories={
                    c: aggregate([r for r in group if r["category"] == c])
                    for c in sorted({r["category"] for r in group})
                },
            )
            lines.append(
                f"| {split} | {method} | {stats['answerable']}/{stats['n']} | "
                + " | ".join(f"{stats[k]:.3f}" for k in (*METRICS, "search_ms"))
                + " |"
            )
    for name, data in [
        ("retrieval_comparison.json", summary),
        ("benchmark_config.json", config),
    ]:
        (out / name).write_text(
            json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf8"
        )
    with (out / "retrieval_metrics.csv").open("w", newline="", encoding="utf8") as f:
        w = csv.DictWriter(f, fieldnames=csvrows[0], lineterminator="\n")
        w.writeheader()
        w.writerows(csvrows)
    with (out / "retrieval_predictions.jsonl").open("w", encoding="utf8") as f:
        for r in rows:
            f.write(json.dumps(r, allow_nan=False) + "\n")
    lines += [
        "",
        "Dev and test use authored synthetic passages. Public uses a deterministic prefix of HotpotQA distractor validation; each question searches its supplied candidate documents. See docs/phase2.md for definitions, failures and scope.",
    ]
    (out / "benchmark_summary.md").write_text("\n".join(lines) + "\n", encoding="utf8")
    split = "test" if "test" in summary else next(iter(summary))
    fig = Drawing(510, 160)
    fig.add(
        String(
            10,
            138,
            f"Evidence aspect recall at {config['search']['top_k']} · {split}",
            fontSize=13,
        )
    )
    for i, (method, stats) in enumerate(summary[split].items()):
        y = 112 - i * 24
        v = stats["aspect_recall"]
        fig.add(String(10, y, method, fontSize=9))
        fig.add(
            Rect(
                130,
                y - 2,
                300 * v,
                12,
                fillColor=colors.HexColor("#225e76"),
                strokeColor=None,
            )
        )
        fig.add(String(440, y, f"{v:.3f}", fontSize=9))
    fig.add(String(130, 7, "0", fontSize=8))
    fig.add(String(427, 7, "1", fontSize=8))
    renderSVG.drawToFile(fig, str(out / "aspect_recall.svg"))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path, default=ROOT / "results" / "retrieval")
    cli.add_argument("--hotpot", type=Path)
    cli.add_argument("--public-count", type=int, choices=range(1, 101), default=8)
    args = cli.parse_args()
    m = Models()
    t = perf_counter()
    for role in ("encoder", "reranker", "qa", "nli"):
        m.graph(role)
    _ = m.parser
    load = perf_counter() - t
    cfg = SearchConfig(top_k=3)
    corpora = list(controlled())
    if args.hotpot:
        corpora.extend(public_cases(args.hotpot, args.public_count))
    with TemporaryDirectory() as folder:
        rows, build = evaluate(
            corpora, Retriever(KnowledgeBase(Path(folder) / "research.sqlite3"), m), cfg
        )
    write(
        args.output,
        rows,
        dict(
            search=asdict(cfg),
            index=asdict(IndexConfig()),
            controlled_sha256=digest(DATA.read_bytes()),
            dataset_version=1,
            public_revision=REV if args.hotpot else None,
            public_sha256=PUBLIC_SHA if args.hotpot else None,
            public_count=args.public_count if args.hotpot else 0,
            models=m.manifest,
            parser=m.parser.meta["version"],
            initial_model_seconds=load,
            builds=build,
            seed=None,
            python=platform.python_version(),
            platform=platform.platform(),
        ),
    )
    print((args.output / "benchmark_summary.md").read_text(encoding="utf8"))


if __name__ == "__main__":
    main()
