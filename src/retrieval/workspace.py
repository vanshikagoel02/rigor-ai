from dataclasses import asdict, replace
import json
from pathlib import Path
import pandas as pd
import streamlit as st
from .config import IndexConfig, SearchConfig, METHODS
from .storage import KnowledgeBase
from .search import Retriever, source_evidence
from ..report_generator import generate_pdf_report, report_json


def render(models, render_audit):
    if "kb_service" not in st.session_state:
        st.session_state.kb_service = Retriever(KnowledgeBase(), models)
    svc = st.session_state.kb_service
    db = svc.store
    bases = {b["id"]: b for b in db.bases()}
    with st.expander("Create knowledge base", expanded=not bases):
        name = st.text_input("New knowledge base name")
        if st.button("Create knowledge base"):
            st.session_state.active_kb = db.create(name)
            st.rerun()
    if not bases:
        st.info("Create a knowledge base to start indexing documents.")
        return
    kb = st.selectbox(
        "Knowledge base",
        list(bases),
        format_func=lambda k: bases[k]["name"],
        key="active_kb",
    )
    base = bases[kb]
    cfg = IndexConfig(**json.loads(base["config"]))
    docs = db.documents(kb)
    st.caption(
        f"{sum(d['status'] == 'indexed' for d in docs)} indexed documents · {sum(d['chunks'] for d in docs)} passages · revision {base['version']}"
    )
    with st.expander("Manage documents and index", expanded=not docs):
        if docs:
            st.dataframe(docs, hide_index=True)
        files = st.file_uploader(
            "Documents",
            type=["pdf", "docx", "txt", "md", "markdown"],
            accept_multiple_files=True,
            key=kb + "upload",
        )
        left, right = st.columns(2)
        upload = left.button("Index uploaded documents", disabled=not files)
        demo = right.button("Load sample documents")
        if upload or demo:
            inputs = (
                [
                    (p.name, p.read_bytes())
                    for p in sorted(
                        (
                            Path(__file__).resolve().parents[2] / "demo" / "documents"
                        ).glob("*.md")
                    )
                ]
                if demo
                else [(f.name, f.getvalue()) for f in files]
            )
            bar = st.progress(0, text="Loading encoder")
            notice = []
            for idx, (name, data) in enumerate(inputs):
                _, status, error = db.add(
                    kb,
                    name,
                    data,
                    models,
                    lambda n, total: bar.progress(
                        (idx + n / total) / len(inputs), text="Encoding passages"
                    ),
                )
                notice.append(f"{name} · {status}" + (f" · {error}" if error else ""))
                bar.progress((idx + 1) / len(inputs))
            st.session_state.notice = (kb, notice)
            st.rerun()
        if docs:
            names = {d["id"]: d["name"] for d in docs}
            doc = st.selectbox("Document to remove", list(names), format_func=names.get)
            if st.button("Remove selected document"):
                db.remove(kb, doc)
                st.session_state.pop("notice", None)
                st.rerun()
        notice = st.session_state.get("notice")
        if notice and kb == notice[0]:
            st.text("\n".join(notice[1]))
    with st.expander("Index settings and statistics"):
        style = st.radio(
            "Chunking strategy",
            ["structure", "fixed"],
            index=["structure", "fixed"].index(cfg.strategy),
            key=kb + "style",
        )
        c = st.columns(2)
        size = c[0].number_input(
            "Wordpieces per chunk", 16, 254, cfg.tokens, key=kb + "size"
        )
        overlap = c[1].number_input("Overlap", 0, 253, cfg.overlap, key=kb + "overlap")
        limit = c[0].number_input(
            "Maximum document size (MiB)", 1, 25, cfg.max_mb, key=kb + "limit"
        )
        batch = c[1].number_input(
            "Embedding batch size", 1, 32, cfg.batch, key=kb + "batch"
        )
        if st.button("Rebuild index"):
            with st.spinner("Rebuilding from extracted sources"):
                db.rebuild(kb, IndexConfig(style, size, overlap, limit, batch), models)
            st.rerun()
        if docs:
            snap = db.snapshot(kb, models)
            if snap.passages:
                counts = (
                    pd.Series([p.tokens for p in snap.passages])
                    .value_counts()
                    .sort_index()
                )
                st.bar_chart(
                    counts, x_label="Wordpieces per passage", y_label="Passages"
                )
                st.caption(
                    f"{snap.vectors.shape[1]} dimensions · {snap.vectors.nbytes:,} vector bytes"
                )
    st.subheader("Search the knowledge base")
    query = st.text_input("Retrieval question", key=kb + "query")
    method = st.selectbox("Retrieval method", METHODS, index=3)
    top = st.number_input("Passages to audit", 1, 32, 5)
    with st.expander("Retrieval settings"):
        cols = st.columns(3)
        lex = cols[0].number_input("BM25 candidates", 1, 100, 20)
        dense = cols[1].number_input("Dense candidates", 1, 100, 20)
        pool = cols[2].number_input("Reranker candidates", 1, 100, 20)
        fusion = cols[0].number_input("RRF constant", 1, 1000, 60)
        budget = cols[1].number_input("Context wordpiece budget", 1, 8192, 1200)
        k1 = cols[0].number_input("BM25 k1", 0.05, 5.0, 1.2)
        b = cols[1].number_input("BM25 b", 0.0, 1.0, 0.75)
        fallback = st.checkbox("Allow fused ranking if the reranker is unavailable")
    config = SearchConfig(
        method, top, lex, dense, pool, fusion, budget, k1, b, fallback
    )
    sig = (kb, base["version"], query.strip(), config)
    left, right = st.columns(2)
    if left.button("Search and audit", type="primary"):
        st.session_state.pop("kb_result", None)
        with st.spinner("Searching and auditing with local models"):
            run, parts, audit = svc.audit(kb, query, config)
            info = {
                **asdict(run),
                "candidates": svc.trace(run),
                "source_evidence": source_evidence(audit, parts),
            }
            info.pop("hits")
            exported = json.dumps(
                {**json.loads(report_json(audit)), "retrieval": info},
                indent=2,
                ensure_ascii=False,
                allow_nan=False,
            )
            st.session_state.kb_result = (
                sig,
                info,
                audit,
                generate_pdf_report(audit, info).getvalue(),
                exported,
            )
    if right.button("Compare all four methods"):
        comparison = []
        with st.spinner("Comparing four retrieval methods"):
            for strategy in METHODS:
                run, parts = svc.search(kb, query, replace(config, strategy=strategy))
                if run.version != base["version"]:
                    raise ValueError("Corpus changed. Compare again.")
                comparison.append(
                    {
                        "Method": run.effective_strategy,
                        "Search ms": round(run.times["Total search"] * 1000, 2),
                        "Sources in rank order": " → ".join(p.citation() for p in parts)
                        or "No hits",
                    }
                )
        st.session_state.comparison = (sig, comparison)
    comp = st.session_state.get("comparison")
    if comp and comp[0] == sig:
        st.dataframe(comp[1], hide_index=True)
    saved = st.session_state.get("kb_result")
    if not saved or saved[0] != sig:
        if saved:
            st.caption(
                "Run search for the current question, corpus revision and settings."
            )
        return
    _, info, audit, pdf, exported = saved
    st.subheader("Retrieval trace")
    st.caption(f"{info['effective_strategy']} · index revision {info['version']}")
    for message in info["warnings"]:
        st.warning(message)
    rows = info["candidates"]
    if rows:
        df = pd.DataFrame(rows)
        st.dataframe(
            df[
                [
                    "filename",
                    "chunk",
                    "lexical_rank",
                    "dense_rank",
                    "fusion_rank",
                    "rerank_rank",
                    "final_rank",
                    "bm25",
                    "cosine",
                    "rrf",
                    "logit",
                ]
            ],
            hide_index=True,
        )
        if method.startswith("Hybrid"):
            st.caption(
                f"{sum(r['lexical_rank'] is not None and r['dense_rank'] is not None for r in rows)} shared candidates among {len(rows)} distinct passages."
            )
        with st.expander("Stage counts and timings"):
            st.json(info["counts"])
            st.bar_chart(
                pd.Series(
                    {
                        k: 1000 * v
                        for k, v in info["times"].items()
                        if k not in {"Total search", "Model loading within search"}
                    },
                    name="Milliseconds",
                )
            )
            if df.cosine.notna().any():
                st.bar_chart(df.dropna(subset=["cosine"]).set_index("chunk")["cosine"])
        st.subheader("Evidence explorer")
        filt = st.text_input("Filter passages by filename or text").casefold()
        lookup = {c.id: c for c in audit.chunks}
        for r in rows:
            if r["final_rank"] and filt in (r["filename"] + " " + r["text"]).casefold():
                with st.expander(f"Rank {r['final_rank']} · {r['chunk']}"):
                    st.text(r["location"])
                    st.text(r["original"])
                    st.caption(f"Audit relevance {lookup[r['chunk']].relevance:.3f}")
        if audit.aspects:
            st.dataframe(
                pd.DataFrame.from_dict(
                    {
                        a.text: {c.chunk: c.status for c in a.matrix}
                        for a in audit.aspects
                    },
                    orient="index",
                )
            )
    else:
        st.info("No passages selected.")
    render_audit(audit, pdf, exported)
