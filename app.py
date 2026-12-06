from io import BytesIO
import re

import streamlit as st
from pypdf import PdfReader

from src.auditor import IntegrityAuditor
from src.answer_generator import extract_evidence
from src.models import ModelUnavailable, Models
from src.retrieval.workspace import render as render_workspace
from src.report_generator import generate_pdf_report, report_json


EXAMPLES = {
    "Complete evidence": (
        "What are the application fee and submission deadline?",
        "The application fee is 15 euros.\n\nThe submission deadline is 12 June.",
    ),
    "Missing detail": (
        "What are the application fee and submission deadline?",
        "The application fee is 15 euros.\n\nThe submission deadline will be announced.",
    ),
    "Conflicting dates": (
        "When is the submission deadline?",
        "The submission deadline is 12 June.\n\nThe submission deadline is 18 June.",
    ),
}


def render_audit(audit, pdf, report):
    st.subheader(audit.decision)
    st.text(audit.query)
    cards = st.columns(3)
    cards[0].metric(
        "Retrieval integrity",
        "Unavailable" if audit.score is None else f"{audit.score:.1f} / 100",
    )
    cards[1].metric(
        "Supported aspects",
        f"{sum(a.status == 'supported' for a in audit.aspects)} / {len(audit.aspects)}",
    )
    cards[2].metric("Potential conflicts", len(audit.conflicts))
    st.caption(
        f"{audit.mode.capitalize()} mode · {audit.seconds:.2f} s · Sufficiency: {audit.sufficiency}"
    )
    evidence, quality, details = st.tabs(["Evidence", "Diagnostics", "Run details"])
    with evidence:
        rank = {c.id: f"Chunk {c.rank}" for c in audit.chunks}
        if audit.aspects:
            st.dataframe(
                [
                    {
                        "Aspect": a.text,
                        "Coverage": a.status,
                        "Sources": ", ".join(rank[e.chunk] for e in a.evidence),
                    }
                    for a in audit.aspects
                ]
            )
        for a in audit.aspects:
            with st.expander(f"Inspect {a.id}"):
                st.text(a.text)
                st.write(a.reason)
                for cell in a.matrix:
                    st.text(
                        f"{rank[cell.chunk]} · {cell.similarity:.2f} similarity · {cell.status}"
                    )
                    if cell.sentence:
                        st.text(cell.sentence.text)
                    if cell.answer:
                        st.text(
                            f"Extracted [{cell.answer.start}:{cell.answer.end}]: {cell.answer.text}"
                        )
        st.subheader("Extractive evidence")
        extracts = extract_evidence(audit)["passages"]
        if not extracts:
            st.write("Evidence release withheld by the audit decision.")
        for e in extracts:
            st.text(f"{rank[e['chunk']]} · {e['aspect']} · {e['text']}")
    with quality:
        st.table(
            [
                {"Metric": name, "Value": "Unknown" if v is None else f"{v:.3f}"}
                for name, v in zip(
                    [
                        "Relevance",
                        "Coverage",
                        "Sufficiency",
                        "Redundancy penalty",
                        "Contradiction penalty",
                    ],
                    audit.metrics.values(),
                )
            ]
        )
        st.subheader("Chunk relevance")
        for c in sorted(audit.chunks, key=lambda c: -c.relevance):
            with st.expander(f"Chunk {c.rank} · {c.relevance:.2f}"):
                st.text(c.text)
                st.text(
                    f"{c.id} · cosine {c.cosine} · cross-encoder logit {c.cross_logit}"
                )
                st.write(c.explanation)
        st.subheader("Duplicate groups")
        for g in audit.duplicates:
            st.text(
                f"Keep {rank[g.representative]} · Group: {', '.join(rank[id_] for id_ in g.members)}"
            )
        if not audit.duplicates:
            st.write("No group reported.")
        st.subheader("Potential contradictions")
        for pair in audit.conflicts:
            st.warning(
                f"{rank[pair.first.chunk]} / {rank[pair.second.chunk]} · NLI score {pair.score:.3f}"
            )
            st.text(pair.first.text)
            st.text(pair.second.text)
        if not audit.conflicts:
            st.write("No conflict reported.")
        st.subheader("Corrective actions")
        for action in audit.actions:
            st.text(action)
        if not audit.actions:
            st.write("No correction requested.")
    with details:
        st.json(audit.models)
        for line in audit.limitations:
            st.write(line)
        st.caption(
            "Similarity and RIS are heuristic scores. Inspect the source spans when making a decision."
        )
    left, right = st.columns(2)
    left.download_button("Download PDF", pdf, "rigor-audit.pdf", "application/pdf")
    right.download_button(
        "Download JSON", report, "rigor-audit.json", "application/json"
    )


st.set_page_config(page_title="RIGOR-AI · Evidence audit", layout="wide")
st.title("RIGOR-AI")
st.caption("Audit retrieved evidence before answering a question.")
workspace = st.sidebar.selectbox(
    "Workspace",
    ["External retrieval audit", "Knowledge base retrieval", "Correction Studio"],
)
if "shared_models" not in st.session_state:
    st.session_state.shared_models = Models()
if workspace == "Correction Studio":
    from src.correction.studio import render

    try:
        render(st.session_state.shared_models)
    except (ValueError, ModelUnavailable, OSError) as exc:
        st.error(str(exc))
    st.stop()
if workspace == "Knowledge base retrieval":
    try:
        render_workspace(st.session_state.shared_models, render_audit)
    except (ValueError, ModelUnavailable, OSError) as exc:
        st.error("Could not complete this operation.")
        st.text(str(exc))
    st.stop()
source = st.radio("Context source", ["Example", "Manual", "Upload"], horizontal=True)
mode = st.sidebar.radio("Audit engine", ["Semantic", "Lexical fallback"])
rerank = (
    st.sidebar.checkbox("Use cross-encoder relevance", disabled=mode != "Semantic")
    and mode == "Semantic"
)
st.sidebar.caption(
    "Semantic mode uses local CPU models. Lexical fallback reports token matches and exact duplicates."
)
example = st.selectbox("Scenario", list(EXAMPLES)) if source == "Example" else ""
initial_q, initial_text = EXAMPLES.get(example, ("", ""))
key = source + example
query = st.text_input("Question", value=initial_q, key=key + "q")
raw = initial_text
upload_error = None
if source == "Upload":
    file = st.file_uploader("Context file", type=["txt", "md", "pdf"])
    if file:
        try:
            if file.size > 5 * 1024 * 1024:
                raise ValueError("Choose a file under 5 MB.")
            if file.name.lower().endswith(".pdf"):
                reader = PdfReader(BytesIO(file.getvalue()), strict=False)
                if len(reader.pages) > 50:
                    raise ValueError("Choose up to 50 PDF pages.")
                raw = "\n\n".join(p.extract_text() or "" for p in reader.pages)
            else:
                raw = file.getvalue().decode("utf-8-sig")
            if not raw.strip():
                raise ValueError(
                    "No extractable text. Paste text from a searchable document."
                )
        except Exception as exc:
            upload_error = str(exc)
            st.error("Could not read the context file.")
            st.text(upload_error)
    st.caption(
        "Upload uses document paragraphs as supplied context. Paragraph order supplies the input rank."
    )
else:
    raw = st.text_area(
        "Context chunks · separate with a blank line",
        value=initial_text,
        height=165,
        key=key + "c",
    )
override = st.text_input("Optional aspect override · separate with |", key=key + "a")
signature = (query, raw, override, mode, rerank, source)
if st.button("Run audit", type="primary", disabled=upload_error is not None):
    st.session_state.pop("saved", None)
    try:
        if not query.strip() or not raw.strip():
            raise ValueError("Enter a question and at least one context chunk.")
        engine_mode = "semantic" if mode == "Semantic" else "lexical"
        with st.spinner("Checking passages and evidence…"):
            engine_key = (engine_mode, rerank)
            if st.session_state.get("engine_key") != engine_key:
                st.session_state.engine = IntegrityAuditor(
                    engine_mode, rerank, models=st.session_state.shared_models
                )
                st.session_state.engine_key = engine_key
            result = st.session_state.engine.audit(
                query,
                re.split(r"\n\s*\n", raw),
                override.split("|") if override.strip() else None,
            )
            st.session_state.saved = (
                signature,
                result,
                generate_pdf_report(result).getvalue(),
                report_json(result),
            )
    except (ValueError, ModelUnavailable) as exc:
        st.error(str(exc))
saved = st.session_state.get("saved")
if saved:
    previous, audit, pdf, report = saved
    st.divider()
    if previous != signature:
        st.info("Inputs have changed. The report below shows the last completed audit.")
    render_audit(audit, pdf, report)
