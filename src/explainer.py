def recommendations(result):
    actions = []
    for a in result.aspects:
        if a.status != "supported":
            actions.append(f"Retrieve a passage giving a concrete answer for {a.text}.")
    for group in result.duplicates:
        actions.append(
            f"Keep {group.representative} as representative of {', '.join(group.members)}."
        )
    for pair in result.conflicts:
        actions.append(
            f"Check the source, date and scope of the claims in {pair.first.chunk} and {pair.second.chunk}."
        )
    if result.irrelevant:
        actions.append(
            "Review low-relevance chunks: " + ", ".join(result.irrelevant) + "."
        )
    if not result.aspects:
        actions.append(
            "Provide an explicit question or enter the requested aspects manually."
        )
    if result.sufficiency == "Uncertain":
        actions.append("Inspect the evidence manually before answering.")
    return actions
