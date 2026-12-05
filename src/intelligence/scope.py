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
