"""Exercise a real-model evidence audit and its provenance."""

from src.auditor import IntegrityAuditor
from src.answer_generator import extract_evidence


if __name__ == "__main__":
    query = "What is the entry fee?"
    audit = IntegrityAuditor().audit(query, ["The entry fee is 20 euros."])
    extracts = extract_evidence(audit)["passages"]
    assert audit.decision == "Sufficient" and extracts and "20" in extracts[0]["text"]
    print(audit.decision, round(audit.score, 2), extracts[0])
