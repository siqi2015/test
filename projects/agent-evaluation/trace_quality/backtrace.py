"""Locate literal leads for a reviewed card claim. Never infer support from a match."""
import json

from evaluate import identity, index, key, require, unique_fields


def hits(text, terms):
    for n, term in enumerate(terms):
        start = 0
        while (i := text.find(term, start)) != -1:
            yield {"term": n, "span": [i, i + len(term)]}
            start = i + len(term)


def locate(row, terms):
    """Terms are supplied locally. Offsets refer to individual decoded fields."""
    identity(row)
    require(isinstance(terms, list) and terms and all(map(key, terms)), "invalid_terms")
    _, issues, _ = index(row)
    final = row.get("final_msg_index")
    messages = row["messages"]
    require(final is not None and key(messages[final].get("content")), "missing_final")
    output = json.loads(messages[final]["content"], object_pairs_hook=unique_fields)
    require(isinstance(output, dict) and isinstance(output.get("cards"), list), "invalid_cards")
    found = []

    def scan(obj, base, field, channel):
        text = obj.get(field)
        if text is None:
            return
        path = f"{base}/{field}"
        if not isinstance(text, str):
            issues.append(["non_text", path])
            return
        for hit in hits(text, terms):
            found.append({"at": path, "channel": channel, **hit})

    for i, msg in enumerate(messages):
        base = f"/messages/{i}"
        if i < final:
            role = msg["role"]
            scan(msg, base, "content", "model" if role == "assistant" else role)
        if msg["role"] == "assistant":
            scan(msg, base, "reasoning_content", "model")
            for j, call in enumerate(msg.get("tool_calls") or []):
                fn = call.get("function")
                if not isinstance(fn, dict):
                    continue
                path = f"{base}/tool_calls/{j}/function"
                args = fn.get("arguments")
                if isinstance(args, dict):
                    # Structured arguments have no stable serialized string offsets.
                    issues.append(["structured_arguments_not_scanned", path])
                else:
                    scan(fn, path, "arguments", "model")

    scan(output, "", "greeting", "display")
    for i, card in enumerate(output["cards"]):
        require(isinstance(card, dict), "invalid_card")
        base = f"/cards/{i}"
        scan(card, base, "greeting", "display")
        chips = card.get("chips", [])
        require(isinstance(chips, list), "invalid_chips")
        for j, chip in enumerate(chips):
            require(isinstance(chip, dict), "invalid_chip")
            path = f"{base}/chips/{j}"
            scan(chip, path, "displayText", "display")
            scan(chip, path, "content", "detail")
            scan(chip, path, "clawAgentPrompt", "internal")
    return {"version": "literal-0.1", "hits": found, "issues": issues}
