"""Streamlit front end for both evidence pathways and reproducible demo runs."""

import csv
import json
from dataclasses import asdict
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from ..retrieval.config import digest
from ..retrieval.search import Retriever
from ..retrieval.storage import KnowledgeBase
from .controller import correct, external_passages
from .demos import DEMOS, cases, load_case
from .provider import KnowledgeProvider
from .report import history, oriented, report_pdf
from .schemas import CorrectionConfig


def display(r):
    initial, final = r["initial"], r["final"]
    st.subheader(r["decision"])
    st.text(r["stop"])
    cards = st.columns(3)

    def score(x):
        return "Unassessed" if x is None else f"{x:.1f}"

    cards[0].metric("Initial RIS", score(initial["score"]))
    cards[1].metric("Final retained RIS", score(final["score"]))
    cards[2].metric("Additional retrieval calls", r["retrieval_calls"])
    st.caption(
        f"Initial decision · {initial['decision']}   |   Retained context decision · {final['decision']}   |   Session decision · {r['decision']}"
    )
    if r["errors"]:
        st.error(" · ".join(r["errors"]))
    if r["recovered"]:
        st.write("Recovered aspects", r["recovered"])
    if r["remaining"]:
        st.write("Remaining gaps", r["remaining"])
    for finding in r["initial_failures"]:
        with st.expander(f"{finding['severity'].title()} · {finding['category']}"):
            st.text(finding["explanation"])
            st.json(finding)
    metrics, aspect, evidence, actions, research = st.tabs(
        [
            "Audit comparison",
            "Aspect coverage",
            "Evidence",
            "Action timeline",
            "Research",
        ]
    )
    with metrics:
        h = pd.DataFrame(history(r))
        line = (
            alt.Chart(h)
            .mark_line(point=True, color="#17538a")
            .encode(
                x=alt.X("iteration:O", title="Attempt (0 = initial)"),
                y=alt.Y("selected:Q", title="RIS", scale=alt.Scale(domain=[0, 100])),
            )
        )
        dots = (
            alt.Chart(h)
            .mark_point(filled=True, size=95)
            .encode(
                x="iteration:O",
                y="proposal:Q",
                color="status:N",
                shape="status:N",
                tooltip=["iteration", "status", "proposal", "selected"],
            )
        )
        st.altair_chart(line + dots, use_container_width=True)
        values = pd.DataFrame(
            [
                dict(stage=stage, metric=k, value=v)
                for stage, a in (("Initial", initial), ("Final", final))
                for k, v in oriented(a["metrics"]).items()
            ]
        )
        st.altair_chart(
            alt.Chart(values)
            .mark_bar()
            .encode(
                x="metric:N",
                xOffset="stage:N",
                y=alt.Y("value:Q", scale=alt.Scale(domain=[0, 1])),
                color="stage:N",
                tooltip=["metric", "stage", "value"],
            ),
            use_container_width=True,
        )
        st.caption(
            "Blank values indicate unavailable assessments. Higher component values indicate stronger evidence."
        )
    with aspect:
        rows = [
            dict(
                stage=stage,
                aspect=a["text"],
                overall=a["status"],
                source=r["sources"][c["chunk"]]["source"].get("filename", c["chunk"]),
                chunk=c["chunk"],
                status=c["status"],
                extract=c["answer"]["text"] if c["answer"] else "",
            )
            for stage, audit in (("Initial", initial), ("Final", final))
            for a in audit["aspects"]
            for c in a["matrix"]
        ]
        if rows:
            chart = (
                alt.Chart(pd.DataFrame(rows))
                .mark_rect()
                .encode(
                    x="source:N",
                    y="aspect:N",
                    color=alt.Color(
                        "status:N",
                        scale=alt.Scale(
                            domain=["unsupported", "partial", "supported"],
                            range=["#ddd", "#fac65a", "#278576"],
                        ),
                    ),
                    tooltip=["stage", "aspect", "chunk", "status", "extract"],
                )
                .facet(row="stage:N")
            )
            st.altair_chart(chart, use_container_width=True)
            st.dataframe(rows, hide_index=True)
    with evidence:
        st.write("Cited extracts in the retained evidence")
        st.dataframe(r["citations"]["final"], hide_index=True)
        first = {c["id"] for c in initial["chunks"]}
        last = {c["id"] for c in final["chunks"]}
        for k, src in r["sources"].items():
            change = (
                "Retained"
                if k in first & last
                else "Added"
                if k in last
                else "Removed"
                if k in first
                else "Candidate only"
            )
            with st.expander(f"{change} · {src['source'].get('filename', k)}"):
                st.text(src["text"])
                st.json(src["source"])
        for f in r["conflicts"]:
            st.write(f["status"])
            st.text(f["first"]["text"])
            st.text(f["second"]["text"])
            st.json(f["sources"])
    with actions:
        if not r["attempts"]:
            st.write("No correction attempt was needed or enabled.")
        timing = [
            dict(stage=k, seconds=v) for k, v in r["times"].items() if k != "Total"
        ]
        for a in r["attempts"]:
            with st.expander(
                f"Attempt {a['iteration']} · "
                + ("Accepted" if a["accepted"] else "Rejected"),
                expanded=True,
            ):
                st.text(a["reason"])
                st.dataframe(a["strategies"], hide_index=True)
                for sub in a["subqueries"]:
                    st.text(sub["text"])
                if a["candidates"]:
                    st.dataframe(
                        [
                            {k: v for k, v in c.items() if k not in ("text", "source")}
                            for c in a["candidates"]
                        ],
                        hide_index=True,
                    )
                st.json(a["searches"], expanded=False)
            timing.extend(
                dict(stage=f"{a['iteration']} · {k}", seconds=v)
                for k, v in a["times"].items()
            )
        st.bar_chart(pd.DataFrame(timing), x="stage", y="seconds", horizontal=True)
        if r["mode"].startswith("external"):
            st.caption(
                "Suggested searches require a connected retriever. This session can only reorganize the supplied passages."
            )
    with research:
        path = (
            Path(__file__).resolve().parents[2]
            / "evaluation/results/phase3/failure_category_metrics.csv"
        )
        if path.exists():
            with path.open(encoding="utf8") as f:
                rows = [
                    dict(
                        scenario=v["scenario"],
                        repair_success=float(v["correction_success"]),
                        repairable=int(v["repairable"]),
                    )
                    for v in csv.DictReader(f)
                    if v["split"] == "test" and v["correction_success"]
                ]
            if rows:
                st.altair_chart(
                    alt.Chart(pd.DataFrame(rows))
                    .mark_bar()
                    .encode(
                        x="repair_success:Q",
                        y="scenario:N",
                        tooltip=["scenario", "repair_success", "repairable"],
                    ),
                    use_container_width=True,
                )
            st.caption(
                "Held-out controlled cases. Rates use independent source labels and exclude scenarios with no repairable cases."
            )
    left, right = st.columns(2)
    left.download_button(
        "Download correction JSON",
        json.dumps(r, ensure_ascii=False, indent=2),
        "rigor-correction.json",
        "application/json",
    )
    right.download_button(
        "Download correction PDF",
        report_pdf(r),
        "rigor-correction.pdf",
        "application/pdf",
    )


def render(models):
    st.header("Correction Studio")
    mode = st.radio(
        "Evidence source",
        ["Symposium demo", "Knowledge base", "Supplied passages"],
        horizontal=True,
    )
    db = KnowledgeBase()
    seed = None
    provider = None
    case = None
    original = ""
    revision = None
    text = ""
    if mode == "Symposium demo":
        label = st.selectbox("Controlled scenario", list(DEMOS))
        case = next(x for x in cases() if x["id"] == DEMOS[label])
        original = case["query"]
        st.caption(
            "This demonstration supplies a labelled initial context. Each subsequent search uses the indexed documents and real models."
        )
    elif mode == "Knowledge base":
        bases = {b["id"]: b for b in db.bases()}
        if not bases:
            st.info("Create and index a collection in Knowledge base retrieval first.")
            return
        kb = st.selectbox(
            "Indexed collection", list(bases), format_func=lambda i: bases[i]["name"]
        )
        revision = (kb, bases[kb]["version"])
    else:
        text = st.text_area("Supplied passages (separate with a blank line)")
    q = st.text_input(
        "Question to audit",
        value=original,
        key=f"studio-q-{case['id'] if case else mode}",
    )
    enabled = st.checkbox("Enable automatic correction", value=True)
    with st.expander("Correction settings"):
        it = st.number_input("Maximum iterations", 1, 8, 3)
        tokens = st.number_input("Context token budget", 1, 8192, 1200)
        count = st.number_input("Maximum final passages", 1, 16, 5)
        k = st.number_input("Initial search passages", 1, count, min(2, count))
        flags = {
            field: st.checkbox(label, value=True)
            for field, label in (
                ("targeted", "Targeted subqueries"),
                ("dedup", "Semantic deduplication"),
                ("diversity", "Diversity-aware selection"),
                ("investigate", "Investigate conflicts"),
            )
        }
    cfg = CorrectionConfig(
        enabled=enabled, iterations=it, tokens=tokens, chunks=count, **flags
    )
    key = digest(
        json.dumps(
            [mode, q, text, case and case["id"], revision, asdict(cfg), k],
            sort_keys=True,
        )
    )
    run, reset = st.columns(2)
    if reset.button("Reset correction session"):
        st.session_state.pop("correction_result", None)
    if run.button("Run targeted correction", type="primary"):
        st.session_state.pop("correction_result", None)
        with st.spinner("Auditing evidence and checking proposed changes"):
            if case:
                from tempfile import TemporaryDirectory

                with TemporaryDirectory() as d:
                    provider, seed = load_case(
                        KnowledgeBase(Path(d) / "demo.db"), models, case
                    )
                    result = correct(
                        q, models, provider=provider, initial=seed, cfg=cfg
                    )
            else:
                if mode == "Knowledge base":
                    provider = KnowledgeProvider(Retriever(db, models), kb)
                else:
                    import re

                    seed = external_passages(re.split(r"\n\s*\n", text))
                    if not seed:
                        raise ValueError("Supply at least one passage.")
                result = correct(
                    q, models, provider=provider, initial=seed, cfg=cfg, initial_k=k
                )
            st.session_state.correction_result = (key, result.data())
    stored = st.session_state.get("correction_result")
    if stored and stored[0] == key:
        display(stored[1])
