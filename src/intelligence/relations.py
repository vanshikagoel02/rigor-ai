import re
from itertools import combinations

import numpy as np

from ..schemas import Conflict, DuplicateGroup
from .scope import separate, subject_head


def normalized(text):
    return " ".join(text.casefold().split())


def numbers(text):
    return set(re.findall(r"\b\d+(?:[.,]\d+)*\b", text))


def duplicates(chunks, vectors, models, policy):
    n = len(chunks)
    sim = np.clip(vectors @ vectors.T, -1, 1) if models else None
    exact, candidates = set(), []
    for i, j in combinations(range(n), 2):
        a, b = chunks[i].text, chunks[j].text
        if normalized(a) == normalized(b):
            exact.add((i, j))
        elif (
            models and sim[i, j] >= policy.duplicate_cosine and numbers(a) == numbers(b)
        ):
            candidates.append((float(sim[i, j]), i, j))
    pairs = sorted(candidates, reverse=True)[: policy.max_duplicate_pairs]
    inputs = []
    for _, i, j in pairs:
        a, b = chunks[i].text, chunks[j].text
        inputs.extend([(a, b), (b, a)])
    results = models.infer_nli(inputs) if inputs else []
    matched = exact.copy()
    for k, (_, i, j) in enumerate(pairs):
        if (
            min(x["entailment"] for x in results[k * 2 : k * 2 + 2])
            >= policy.duplicate_entailment
        ):
            matched.add((i, j))
    # Complete linkage prevents a paraphrase chain from collapsing distinct facts.
    groups = []
    for j in range(n):
        for group in groups:
            if all((i, j) in matched for i in group):
                group.append(j)
                break
        else:
            groups.append([j])
    output = [
        DuplicateGroup(chunks[g[0]].id, [chunks[i].id for i in g])
        for g in groups
        if len(g) > 1
    ]
    redundant = sum(len(g.members) - 1 for g in output) / n
    incomplete = len(candidates) > len(pairs) or (not models and n > 1)
    return output, sim.tolist() if models else [], redundant, incomplete


def different_scope(a, b, models):
    if separate(a, b):
        return True

    # Subjects denoting distinct named people, organizations or places may have different facts.
    def subjects(text):
        doc = models.parse(text)
        return {
            e.text.casefold()
            for e in doc.ents
            if e.label_ in {"ORG", "PERSON", "GPE", "FAC", "PRODUCT"}
            and e.root.dep_ in {"nsubj", "nsubjpass", "poss", "compound"}
        }

    # Related records can describe different properties of the same named entity.
    left, right = models.parse(a), models.parse(b)
    heads = [subject_head(x) for x in (left, right)]
    shared = {t.lower_ for t in left if t.pos_ == "PROPN"} & {
        t.lower_ for t in right if t.pos_ == "PROPN"
    }
    if shared and all(heads) and heads[0] != heads[1]:
        vec = models.encode(heads)
        if float(vec[0] @ vec[1]) < 0.55:
            return True
    x, y = subjects(a), subjects(b)
    return bool(x and y and x.isdisjoint(y))


def contradictions(spans, vectors, relevant_ids, models, policy):
    if not models:
        return [], len(spans) > 1
    if len(spans) < 2:
        return [], False
    candidates = []
    sims = vectors @ vectors.T
    for i, j in combinations(range(len(spans)), 2):
        a, b = spans[i], spans[j]
        if (
            a.chunk not in relevant_ids
            or b.chunk not in relevant_ids
            or normalized(a.text) == normalized(b.text)
        ):
            continue
        if sims[i, j] >= policy.claim_similarity:
            candidates.append((float(sims[i, j]), i, j))
    selected = sorted(candidates, reverse=True)[: policy.max_pairs]
    pairs = [
        (spans[i], spans[j])
        for _, i, j in selected
        if not different_scope(spans[i].text, spans[j].text, models)
    ]
    pred = models.infer_nli([(a.text, b.text) for a, b in pairs])
    conflicts = [
        Conflict(a, b, "potential contradiction", p["contradiction"])
        for (a, b), p in zip(pairs, pred)
        if p["contradiction"] >= policy.conflict
        and max(p, key=p.get) == "contradiction"
    ]
    return conflicts, len(candidates) > len(selected)
