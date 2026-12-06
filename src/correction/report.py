from io import BytesIO
from textwrap import wrap

from reportlab.pdfgen.canvas import Canvas

NAMES = {
    "R": "Relevance",
    "C": "Coverage",
    "S": "Sufficiency",
    "D": "Non-redundancy",
    "X": "Consistency",
}


def oriented(metrics):
    return {
        name: (
            None if metrics[k] is None else 1 - metrics[k] if k in "DX" else metrics[k]
        )
        for k, name in NAMES.items()
    }


def history(data):
    base = data["initial"]["score"]
    rows = [dict(iteration=0, proposal=base, selected=base, status="Initial")]
    selected = base
    for a in data["attempts"]:
        trial = a["proposed"].get("score")
        if a["accepted"]:
            selected = trial
        rows.append(
            dict(
                iteration=a["iteration"],
                proposal=trial,
                selected=selected,
                status="Accepted" if a["accepted"] else "Rejected",
            )
        )
    return rows


def report_pdf(data):
    buffer = BytesIO()
    pdf = Canvas(buffer)
    pdf.setTitle("RIGOR-AI correction report")
    y = 800
    lines = [
        "RIGOR-AI | Evidence correction",
        data["query"],
        f"Session {data['session_id']}",
        data["mode"],
        f"Decision: {data['decision']}",
        "Termination: " + data["stop"],
        f"Initial RIS: {data['initial']['score']}   Final retained RIS: {data['final']['score']}",
        "Recovered aspects: " + ", ".join(data["recovered"]),
        "Remaining gaps: " + ", ".join(data["remaining"]),
    ]
    for a in data["attempts"]:
        lines.append(
            f"Attempt {a['iteration']} | {'Accepted' if a['accepted'] else 'Rejected'} | {a['reason']}"
        )
        lines.extend("Search: " + s["text"] for s in a["subqueries"])
    for f in data["conflicts"]:
        lines.append(f["status"])
        lines.extend(
            f"{s.get('filename', 'Supplied source')}: {f[k]['text']}"
            for k, s in zip(("first", "second"), f["sources"])
        )
    lines.append("Final selected passages")
    for c in data["final"]["chunks"]:
        lines.extend(
            [
                c["source"].get("location", c["source"].get("filename", c["id"])),
                c["text"],
            ]
        )
    for line in lines:
        for part in wrap(str(line), 94) or [""]:
            if y < 60:
                pdf.showPage()
                y = 800
            pdf.setFont("Helvetica", 10)
            pdf.drawString(42, y, part)
            y -= 14
        y -= 3
    pdf.save()
    return buffer.getvalue()
