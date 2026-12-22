#!/usr/bin/env python
"""The files a repo leaves out of its test line ratio, named one by one in its rules.json.

  "testRatioExempt": {"lowest": 1.7, "files": {"Mod/New.cs": "MG-1", "Mod.Tests/New.cs": "MG-1"}}

health.py measures through this. A listed file leaves the ratio, production and test alike, and
every other measure still counts it. With every file counted in, the ratio may not go under
`lowest`. A repo without the setting measures, records and prints as if this file were not here.
"""
import collections
import json
import math
import re

KEY = "testRatioExempt"
CARD = re.compile(r"[A-Z]+-\d+")
REFUSED = "CODE HEALTH REFUSED: the list of files left out of the test line ratio cannot stand"
SHAPE = "%s in rules.json needs files, each path with its ledger row, and lowest, a number above 0"
SUMMARY = ("Test line ratio: %.2f with %d production and %d test files left out, "
           "%.3f with every file counted in, lowest allowed %s.")
ADDED = "Newly left out of it since %s, under %s: %s."
OTHER_ROW = "%s is left out under %s, and was under %s at %s."
FELL = "With every file counted in it was %.3f at %s."
CHANGED = "Left out files whose lines changed since %s: %s."
NO_FILE = "%s is on the list and is no production or test file here, by exact path, one file each"
NO_ROW = "%s is left out under %s, which is not a row of the ledger"
UNDER = ("test lines per production line with every file counted in: %.4f, the lowest allowed is "
         "%s; add tests, or the owner lowers it in rules.json")


def two_places(x):
    return "%.2f" % x


def page_rows(snap):
    """The second ratio's row for the release page, in the shape of health.py's SNAPSHOT_ROWS."""
    if "test_ratio_all" not in snap:
        return []
    label = "Test lines per production line, every file counted in"
    return [(label, "test_ratio_all", two_places, two_places, False)]


def trend_cell(snap):
    cell = two_places(snap["test_ratio"])
    if "test_ratio_all" not in snap:
        return cell
    return "%s (%s with every file)" % (cell, two_places(snap["test_ratio_all"]))


def line_ratio(tests, prod):
    test_lines, prod_lines = (sum(len(t.split("\n")) for t in g.values()) for g in (tests, prod))
    return test_lines / prod_lines if prod_lines else 0


def count(text):
    return len((text or "").split("\n"))


def a_lowest(value):
    real = isinstance(value, (int, float)) and not isinstance(value, bool)
    return value if real and math.isfinite(value) and value > 0 else None


class Exempt:
    """The setting as one rules.json holds it. A setting of the wrong shape leaves nothing out."""

    def __init__(self, rules):
        setting = rules.get(KEY)
        setting = setting if isinstance(setting, dict) else {}
        self.on = KEY in rules
        self.lowest = a_lowest(setting.get("lowest"))
        self.whole = isinstance(setting.get("files"), dict) and self.lowest is not None
        self.files = setting["files"] if self.whole else {}

    def measure(self, tests, prod):
        """The ratio keys of a snapshot. Both ratios go on record, so the list never hides one."""
        rest = [{p: t for p, t in g.items() if p not in self.files} for g in (tests, prod)]
        ratio = {"test_ratio": round(line_ratio(*rest), 2)}
        if self.on:
            ratio["test_ratio_all"] = round(line_ratio(tests, prod), 3)
            ratio["exempt_prod_files"] = len(prod) - len(rest[1])
            ratio["exempt_test_files"] = len(tests) - len(rest[0])
        return ratio

    def lines(self, snap, texts, ref, read, floor):
        """What every build prints. texts is the files counted, read gives a file's text at ref and
        floor is the record at ref, so a new name and a lower ratio both show."""
        if not self.whole:
            return []
        left_out = snap["exempt_prod_files"], snap["exempt_test_files"]
        out = [SUMMARY % (snap["test_ratio"], *left_out, snap["test_ratio_all"], self.lowest)]
        old, added = Exempt(json.loads(read("rules.json") or "{}")), collections.defaultdict(list)
        for path in sorted(set(self.files) - set(old.files)):
            added[str(self.files[path])].append(path)
        for card, paths in sorted(added.items()):
            out.append(ADDED % (ref, card, ", ".join(paths)))
        both = sorted(set(self.files) & set(old.files))
        out += [OTHER_ROW % (p, self.files[p], old.files[p], ref) for p in both
                if self.files[p] != old.files[p]]
        was = ((floor or {}).get("snapshot") or {}).get("test_ratio_all")
        if was and snap["test_ratio_all"] < was:
            out.append(FELL % (was, ref))
            moved = [(p, count(texts.get(p)) - count(read(p))) for p in both]
            named = ["%s %+d" % (p, n) for p, n in moved if n]
            out += [CHANGED % (ref, ", ".join(named))] if named else []
        if old.whole and old.lowest != self.lowest:
            out.append("Its lowest allowed was %s at %s." % (old.lowest, ref))
        return out

    def faults(self, snap, measured, is_row):
        """Why the list cannot stand, or nothing. is_row says whether the ledger holds a row."""
        if not self.whole:
            return [SHAPE % KEY]
        out = [NO_FILE % p for p in sorted(self.files) if p not in measured]
        for path, card in sorted(self.files.items()):
            if not (isinstance(card, str) and CARD.fullmatch(card) and is_row(card)):
                out.append(NO_ROW % (path, card))
        # Unrounded, so a ratio a hair under cannot round its way past.
        ratio = snap["test_lines"] / snap["prod_lines"] if snap["prod_lines"] else 0
        return out + ([UNDER % (ratio, self.lowest)] if ratio < self.lowest else [])
