import re

SUFFICIENT = "Sufficient"
CORRECT = "Needs correction"
INSUFFICIENT = "Insufficient"


def sufficiency(query, aspects, semantic):
    broad_comparison = query.casefold().startswith("compare ") and not re.search(
        r"\b(for|of|on|by|in terms of)\b", query, re.I
    )
    if (
        not aspects
        or not semantic
        or broad_comparison
        or re.search(
            r"\b(?:why|analyse|analyze|evaluate|trade-?offs?|infer|synthesize)\b",
            query,
            re.I,
        )
    ):
        return None, "Uncertain"
    count = sum(a.status == "supported" for a in aspects)
    if count == len(aspects):
        return 1.0, SUFFICIENT
    if count:
        return count / len(aspects), CORRECT
    return 0.0, INSUFFICIENT


def decide(metrics, status, has_conflict, policy):
    values = [metrics[k] for k in "RCSDX"]
    score = None
    if all(v is not None for v in values):
        r, c, s, d, x = values
        if any(not 0 <= v <= 1 for v in values):
            raise ValueError("Score components must be within [0, 1].")
        score = 100 * sum(
            w * v for w, v in zip(policy.weights, (r, c, s, 1 - d, 1 - x))
        )
    if has_conflict:
        return score, CORRECT
    if status == INSUFFICIENT:
        return score, INSUFFICIENT
    if score is None or status != SUFFICIENT or score < policy.accept_score:
        return score, CORRECT
    return score, SUFFICIENT
