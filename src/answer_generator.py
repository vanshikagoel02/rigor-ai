from .intelligence.scoring import SUFFICIENT


def extract_evidence(audit):
    missing = [a.text for a in audit.aspects if a.status != "supported"]
    return {
        "mode": "Extractive evidence",
        "decision": audit.decision,
        "missing": missing,
        "passages": [
            dict(aspect=a.text, chunk=s.chunk, start=s.start, end=s.end, text=s.text)
            for a in audit.aspects
            for s in a.evidence[:1]
        ]
        if audit.decision == SUFFICIENT
        else [],
    }
