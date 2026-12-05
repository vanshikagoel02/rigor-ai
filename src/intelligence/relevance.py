import re
import numpy as np


def tokens(text):
    return set(re.findall(r"\w+", text.casefold()))


def lexical(query, text):
    words = tokens(query)
    return len(words & tokens(text)) / max(1, len(words))


def assess(query, chunks, models, rerank, policy):
    query = re.sub(r"\b(\w+)(?:\s+\1\b)+", r"\1", query, flags=re.I)
    texts = [c.text for c in chunks]
    vectors = None
    if models:
        encoded = models.encode([query, *texts])
        vectors = encoded[1:]
        cosines = np.clip(vectors @ encoded[0], -1, 1)
        logits = (
            models.rank([(query, text) for text in texts])
            if rerank
            else [None] * len(texts)
        )
        for c, cosine, logit in zip(chunks, cosines, logits):
            c.cosine, c.cross_logit = float(cosine), logit
            c.relevance = max(0.0, float(cosine))
            if logit is not None:
                c.relevance = (
                    c.relevance + 1 / (1 + np.exp(-np.clip(logit, -40, 40)))
                ) / 2
            c.explanation = "Query–chunk cosine" + (
                " blended with sigmoid of ranking logit."
                if rerank
                else "; negative values clipped for aggregation."
            )
    else:
        for c in chunks:
            c.relevance = lexical(query, c.text)
            c.explanation = (
                "Fraction of distinct query tokens present (lexical fallback)."
            )
    head = sorted((c.relevance for c in chunks), reverse=True)[:3]
    score = policy.head_weight * head[0] + (1 - policy.head_weight) * sum(head) / len(
        head
    )
    return vectors, float(score)
