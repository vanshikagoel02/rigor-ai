from io import BytesIO
import json
from xml.sax.saxutils import escape
import re

from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
from .answer_generator import extract_evidence


def report_json(result):
    return json.dumps(
        {**result.data(), "extractive_evidence": extract_evidence(result)},
        ensure_ascii=False,
        indent=2,
        allow_nan=False,
    )


def generate_pdf_report(result, retrieval=None):
    out = BytesIO()
    styles = getSampleStyleSheet()
    story = []

    def add(text, style="BodyText"):
        safe = escape(re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(text)))
        story.append(Paragraph(safe, styles[style]))

    add("RIGOR-AI | Evidence audit", "Title")
    add(result.query, "Heading2")
    score = "unavailable" if result.score is None else f"{result.score:.1f}/100"
    add(f"{result.decision} | RIS {score} | {result.mode} | {result.seconds:.3f} s")
    add(f"Context sufficiency: {result.sufficiency}")
    if retrieval:
        add("Knowledge base retrieval", "Heading2")
        add(
            f"{retrieval['kb_name']} · revision {retrieval['version']} · {retrieval['effective_strategy']}"
        )
        for row in retrieval["candidates"]:
            if row["final_rank"]:
                add(f"Rank {row['final_rank']} [{row['chunk']}] {row['location']}")
                add(
                    f"BM25 {row['bm25']} · cosine {row['cosine']} · RRF {row['rrf']} · reranker logit {row['logit']}"
                )
        for e in retrieval["source_evidence"]:
            add(
                f"{e['aspect']}: [{e['chunk']}] {e['filename']}, characters {e['start']}-{e['end']}: {e['original']}"
            )
    add("Components", "Heading2")
    for key, label in zip(
        "RCSDX",
        [
            "Relevance",
            "Coverage",
            "Sufficiency",
            "Redundancy penalty",
            "Contradiction penalty",
        ],
    ):
        v = result.metrics[key]
        add(f"{label}: " + ("unknown" if v is None else f"{v:.3f}"))
    add("Aspects and supporting evidence", "Heading2")
    for a in result.aspects:
        add(f"{a.id} · {a.text} · {a.status}", "Heading3")
        add(a.reason)
        for cell in a.matrix:
            if cell.answer:
                add(
                    f"[{cell.chunk}, characters {cell.answer.start}-{cell.answer.end}] {cell.sentence.text}"
                )
                add(f"Extracted span: {cell.answer.text}")
    add("Chunk ranking", "Heading2")
    for c in sorted(result.chunks, key=lambda c: -c.relevance):
        add(f"Input {c.rank} [{c.id}] · {c.relevance:.3f} · {c.explanation}")
    add("Duplicate groups and potential contradictions", "Heading2")
    for g in result.duplicates:
        add(f"Representative {g.representative} · {', '.join(g.members)}")
    for x in result.conflicts:
        add(
            f"{x.classification} ({x.score:.3f}): [{x.first.chunk}] {x.first.text} / [{x.second.chunk}] {x.second.text}"
        )
    if not result.conflicts and not result.duplicates:
        add("No groups or conflicts reported by the available checks.")
    for title, lines in [
        ("Corrective actions", result.actions),
        ("Limitations", result.limitations),
        ("Models used", list(result.models.values()) or ["None"]),
    ]:
        add(title, "Heading2")
        for line in lines:
            add(line)
    story.append(Spacer(1, 10))
    SimpleDocTemplate(out, title="RIGOR-AI evidence audit").build(story)
    out.seek(0)
    return out
