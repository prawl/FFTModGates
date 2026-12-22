#!/usr/bin/env python
"""The leave an owner gives a number to stand worse than its floor.

`health.py floor --write --allow-worse --card <id>` writes it under `allowed` in floor.json or
files.json. It holds while its card is a row of the ledger, and every build names it.
"""
SAID = "ON LEAVE from its floor under %s: %s, its floor is now %s."
NO_ROW = "%s was widened under %s, which is not a row of the ledger at %s; the allowance is ignored."


def valid(rec, ref, ledger, has_card):
    """The keys a record widened under a card of the ledger, and a note per card that is not one."""
    allowed, notes = {}, []
    given = (rec or {}).get("allowed", {})
    text = ledger() if given else ""
    for key, card in given.items():
        if has_card(text, card):
            allowed[key] = card
        else:
            notes.append(NO_ROW % (key, card, ref))
    return allowed, notes


def totals(floor, allowed, labels):
    held = floor["snapshot"]
    return [SAID % (card, labels.get(key, key), held.get(key)) for key, card in sorted(allowed.items())]


def rows(held, allowed, labels):
    return [SAID % (card, key, ", ".join("%d %s" % (held[key][c], labels[c]) for c in labels))
            for key, card in sorted(allowed.items()) if key in held]
