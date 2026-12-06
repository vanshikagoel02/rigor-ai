import re

import numpy as np

from ..schemas import Aspect, Cell, Span
from .aspects import aspect_question
from .relevance import lexical, tokens
from .scope import explicit_field_mismatch, separate


def sentences(chunks, models):
    spans = []
    for chunk in chunks:
        if models:
            units = [(s.start_char, s.end_char) for s in models.parse(chunk.text).sents]
        else:
            units = [
                m.span()
                for m in re.finditer(r".+?(?:[.!?](?=\s|$)|$)", chunk.text, re.S)
            ]
        for start, end in units:
            spans.append(Span(chunk.id, start, end, chunk.text[start:end]))
    return spans


def assess(query, names, chunks, spans, models, policy, *, manual=False):
    if not names:
        return [], None, None
    texts = [s.text for s in spans]
    sv = models.encode(texts) if models else None
    sims = (
        np.clip(models.encode(names) @ sv.T, 0, 1)
        if models
        else np.array([[lexical(a, t) for t in texts] for a in names])
    )
    aspects = []
    indexes = {c.id: [] for c in chunks}
    for i, s in enumerate(spans):
        indexes[s.chunk].append(i)
    for ai, name in enumerate(names):
        row = sims[ai]
        shortlist = [
            int(i)
            for i in np.argsort(-row, kind="stable")[: policy.candidates]
            if row[i] >= policy.topic
            and not separate(query, texts[i])
            and (not models or not explicit_field_mismatch(name, texts[i], models))
        ]
        question = aspect_question(
            query, name, use_original=len(names) == 1 and not manual
        )
        answers = (
            dict(
                zip(
                    shortlist, models.answers([(question, texts[i]) for i in shortlist])
                )
            )
            if models and shortlist
            else {}
        )
        cells, support = [], []
        for c in chunks:
            best = max(indexes[c.id], key=lambda i: row[i])
            cell = Cell(c.id, float(row[best]))
            if row[best] >= policy.topic:
                cell.status, cell.sentence = "partial", spans[best]
            for i in (n for n in shortlist if spans[n].chunk == c.id):
                pred = answers.get(i)
                if pred is None:
                    continue
                left, right, margin = pred
                value = texts[i][left:right]
                if cell.qa_margin is None or cell.status != "supported":
                    cell.qa_margin = margin
                unspecified = re.search(
                    r"\b(?:unknown|unspecified|undecided|unannounced|to be (?:announced|confirmed|determined)|not (?:specified|stated|available))\b",
                    value,
                    re.I,
                )
                if (
                    unspecified
                    or margin < policy.qa_margin
                    or not tokens(value) - tokens(question)
                ):
                    continue
                if cell.status == "supported" and margin <= cell.qa_margin:
                    continue
                s = spans[i]
                cell.status, cell.qa_margin, cell.sentence = "supported", margin, s
                cell.answer = Span(c.id, s.start + left, s.start + right, value)
            if cell.answer:
                support.append(cell.answer)
                if cell.sentence not in c.evidence:
                    c.evidence.append(cell.sentence)
            cells.append(cell)
        status = (
            "supported"
            if support
            else "partial"
            if any(c.status == "partial" for c in cells)
            else "unsupported"
        )
        reason = {
            "supported": "An extractable answer cleared the null-span margin.",
            "partial": "Related wording was found without an accepted answer span.",
            "unsupported": "No sentence met the topic threshold.",
        }[status]
        aspects.append(Aspect(f"A{ai + 1}", name, status, support, reason, cells))
    coverage = sum(
        {"supported": 1, "partial": 0.5, "unsupported": 0}[a.status] for a in aspects
    ) / len(aspects)
    return aspects, coverage, sv
