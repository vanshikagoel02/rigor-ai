import re


def periods(text):
    return set(
        re.findall(
            r"\b(?:in|during|for|as of|effective|since|from)\s+(?:FY\s*)?((?:19|20)\d{2})\b",
            text,
            re.I,
        )
    )


def separate(a, b):
    if periods(a) and periods(b) and periods(a).isdisjoint(periods(b)):
        return True
    # Explicitly contrasting scopes, including eligibility and service tiers.
    for alternatives in (
        {"indoor", "outdoor"},
        {"domestic", "international"},
        {"adult", "child"},
        {"undergraduate", "postgraduate"},
        {"weekday", "weekend"},
    ):
        x, y = (alternatives & set(re.findall(r"\w+", t.casefold())) for t in (a, b))
        if x and y and x.isdisjoint(y):
            return True
    return False


def subject_head(doc):
    return next(
        (
            t.lemma_.casefold()
            for t in doc
            if t.dep_ in {"nsubj", "nsubjpass"} and t.pos_ in {"NOUN", "PROPN"}
        ),
        None,
    )


def explicit_field_mismatch(aspect, sentence, models):
    """A named entity in a copular record cannot by itself ground a different field."""
    match = re.fullmatch(r"(.+?)\s+(?:for|of)\s+(.+)", aspect.strip(" ?."), re.I)
    if not match:
        return False
    field, entity = match.groups()
    entity = re.split(r"\s+(?:in|during|as of)\s+\d{4}\b", entity, flags=re.I)[0]
    entity = re.sub(r"^the\s+", "", entity.strip(), flags=re.I)
    if not entity or entity.casefold() not in sentence.casefold():
        return False
    sentence_doc = models.parse(sentence)
    if not any(t.dep_ == "ROOT" and t.lemma_ == "be" for t in sentence_doc):
        return False
    subject = subject_head(sentence_doc)
    field_doc = models.parse(field)
    head = next(
        (
            t.lemma_.casefold()
            for t in field_doc
            if t.dep_ == "ROOT" and t.pos_ in {"NOUN", "PROPN"}
        ),
        None,
    )
    if not head or not subject or head == subject:
        return False
    vectors = models.encode([head, subject])
    return float(vectors[0] @ vectors[1]) < 0.55
