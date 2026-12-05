import re


INTRO = re.compile(
    r"^(?:(?:what|who|when|where|which|how much|how many)\s+(?:is|are|was|were|does|do)\s+|(?:please\s+)?(?:list|describe|compare|explain|give me|identify)\s+|(?:the|a|an)\s+)",
    re.I,
)


def clean(text):
    while True:
        shorter = INTRO.sub("", text.strip(" ,?.!"))
        if shorter == text:
            return text.strip()
        text = shorter


def extract(query, models=None, override=None):
    if override is not None:
        return list(
            dict.fromkeys(
                x.strip() for x in override if isinstance(x, str) and x.strip()
            )
        )
    comparison = re.fullmatch(
        r"compare (.+?) (?:for|of) (.+?) (?:and|versus|vs\.?) (.+?)[?.!]?", query, re.I
    )
    if comparison:
        attribute, left, right = comparison.groups()
        return [f"{clean(attribute)} for {item}" for item in (left, right)]
    comparison = re.fullmatch(
        r"compare (.+?) (?:and|versus|vs\.?) (.+?) (?:on|by|in terms of) (.+?)[?.!]?",
        query,
        re.I,
    )
    if comparison:
        left, right, attribute = comparison.groups()
        return [f"{clean(attribute)} for {item}" for item in (left, right)]
    if not re.search(r"\w", query) or re.fullmatch(
        r"(?:what|who|how|which|when|why)[?!. ]*", query, re.I
    ):
        return []
    # Keep modifiers and named entities together, including names containing conjunctions.
    protected = []
    if models:
        doc = models.parse(query)
        protected = [
            (e.start_char, e.end_char)
            for e in doc.ents
            if e.label_ in {"ORG", "GPE", "PERSON", "DATE", "WORK_OF_ART"}
        ]
        protected += [
            (c.start_char, c.end_char)
            for c in doc.noun_chunks
            if not any(t.dep_ == "cc" for t in c)
        ]
    start = 0
    parts = []
    for m in re.finditer(r",\s*(?:and\s+)?|\s+(?:and|versus|vs\.?)\s+", query, re.I):
        if any(a < m.start() + 1 < b for a, b in protected):
            continue
        parts.append(query[start : m.start()])
        start = m.end()
    parts.append(query[start:])
    return list(
        dict.fromkeys(
            piece for p in parts if (piece := clean(p)) and re.search(r"\w", piece)
        )
    )


def aspect_question(query, aspect, *, use_original):
    if use_original:
        return query
    # Preserve shared context in the relevance stage; restrict extraction to one requested field.
    if re.match(r"^(who|how|when|where|what|why|which|can|does|is)\b", aspect, re.I):
        return aspect.rstrip("?") + "?"
    return f"What is the {aspect}?"
