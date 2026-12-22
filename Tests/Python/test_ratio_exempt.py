"""The files rules.json leaves out of the test line ratio, what they change and what is refused."""
import argparse
import contextlib
import io
import json
import unittest

from git_fixture import Case
import health  # noqa: E402

RULES = {"prod": "Prod/", "tests": "Tests/", "ticketPrefix": "XX"}
LEDGER = "## Backlog\n\n- [XX-7] 2026-12-21: The owner lets a new part in.\n- [ ] a checkbox\n"
OLD_KEYS = ["prod_files", "prod_lines", "code_lines", "test_files", "test_lines", "test_ratio",
            "comment_share", "empty_catches", "catches", "methods", "long_methods", "long_files",
            "duplication", "duplicated_lines"]
BOTH = {"Prod/New.cs": "XX-7", "Tests/NewTests.cs": "XX-7"}


def lines_of(name, count):
    """A file of exactly this many lines, none of them like another file's."""
    return "\n".join("int %s%d;" % (name, i) for i in range(count))


class ExemptCase(Case):
    """Old code, 20 test lines over 10, on the floor. The new part is 30 with 5 lines of tests."""

    def setUp(self):
        super().setUp()
        self.write_rules()
        self.repo.write("docs/TODO.md", LEDGER)
        self.repo.write("Prod/Old.cs", lines_of("old", 10))
        self.repo.write("Tests/OldTests.cs", lines_of("oldTest", 20))
        self.floor_and_commit()

    def write_rules(self, files=None, **extra):
        rules = dict(RULES)
        if files is not None:
            rules["testRatioExempt"] = dict({"files": files}, **extra)
        self.repo.write("rules.json", json.dumps(rules))

    def write_setting(self, setting):
        self.repo.write("rules.json", json.dumps(dict(RULES, testRatioExempt=setting)))

    def add_new_part(self):
        self.repo.write("Prod/New.cs", lines_of("fresh", 30))
        self.repo.write("Tests/NewTests.cs", lines_of("freshTest", 5))

    def run_tool(self, command, **args):
        health.configure(self.repo.root)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = command(argparse.Namespace(**args))
        return code, out.getvalue()

    def ratchet(self, base=None):
        return self.run_tool(health.cmd_ratchet, base=base)

    def floor(self, write=True, allow_worse=False, card=None):
        return self.run_tool(health.cmd_floor, write=write, allow_worse=allow_worse, card=card)

    def floor_and_commit(self):
        code, out = self.floor()
        self.assertEqual(code, 0, out)
        return self.repo.commit()

    def snapshot(self):
        health.configure(self.repo.root)
        return health.snapshot(health.worktree_files())

    def refused(self, *words):
        """The ratchet refuses with these words, and so does the floor, override or not."""
        for code, out in (self.ratchet(), self.floor(allow_worse=True, card="XX-7")):
            self.assertEqual(code, 1, out)
            for word in words:
                self.assertIn(word, out)


class RatioTests(ExemptCase):
    def test_a_listed_part_leaves_the_ratio_and_the_build_passes(self):
        self.add_new_part()
        self.write_rules(BOTH, lowest=0.6)
        self.floor_and_commit()
        snap = self.snapshot()
        self.assertEqual((snap["test_ratio"], snap["test_ratio_all"]), (2.0, 0.625))
        self.assertEqual((snap["exempt_prod_files"], snap["exempt_test_files"]), (1, 1))
        code, out = self.ratchet()
        self.assertEqual(code, 0, out)

    def test_tests_of_a_listed_file_do_not_prop_up_the_rest(self):
        self.add_new_part()
        self.repo.write("Tests/NewTests.cs", lines_of("freshTest", 500))
        self.write_rules(BOTH, lowest=0.6)
        self.assertEqual(self.snapshot()["test_ratio"], 2.0)

    def test_an_untested_file_off_the_list_is_still_refused(self):
        self.add_new_part()
        self.write_rules(BOTH, lowest=0.1)
        self.floor_and_commit()
        self.repo.write("Prod/Sneaky.cs", lines_of("sneaky", 2))
        code, out = self.ratchet()
        self.assertEqual(code, 1, out)
        self.assertIn("test lines per production line: 1.67, was 2.0", out)
        code, out = self.floor()
        self.assertEqual(code, 1, out)
        self.assertIn("test lines per production line: 1.67, was 2.0", out)

    def test_every_other_measure_still_counts_a_listed_file(self):
        self.add_new_part()
        long_one = lines_of("fresh", 201) + "\n// why\ntry { } catch { }\n" + lines_of("old", 10)
        self.repo.write("Prod/New.cs", long_one)
        plain = self.snapshot()
        self.write_rules(BOTH, lowest=0.1)
        listed = self.snapshot()
        counted = listed["empty_catches"], listed["long_files"], listed["duplicated_lines"]
        self.assertEqual(counted, (1, 1, 20))
        for key in OLD_KEYS:
            if key != "test_ratio":
                self.assertEqual(listed[key], plain[key], key)
        code, out = self.floor()
        self.assertEqual(code, 1, out)
        self.assertIn("New.cs is new, or renamed", out)


class RefusalTests(ExemptCase):
    """The part is on the list and committed, so the list is the one thing left to refuse."""

    def setUp(self):
        super().setUp()
        self.add_new_part()
        self.write_rules(BOTH, lowest=0.1)
        self.floor_and_commit()
        self.assertEqual(self.ratchet()[0], 0)

    def test_going_under_the_lowest_number_is_refused(self):
        self.write_rules(BOTH, lowest=0.7)
        self.refused("with every file counted in: 0.6250, the lowest allowed is 0.7")
        self.assertEqual(self.floor()[0], 1)

    def test_a_hair_under_the_lowest_number_does_not_round_its_way_past(self):
        self.repo.write("Prod/New.cs", lines_of("fresh", 9990))
        self.repo.write("Tests/NewTests.cs", lines_of("freshTest", 16979))
        self.write_rules(BOTH, lowest=1.7)
        self.assertEqual(self.snapshot()["test_ratio_all"], 1.7)
        self.assertIn("1.6999, the lowest allowed is 1.7", self.ratchet()[1])
        self.repo.write("Tests/NewTests.cs", lines_of("freshTest", 16980))
        self.assertNotIn("lowest allowed is", self.ratchet()[1])

    def test_a_name_that_is_no_counted_file_is_refused(self):
        self.repo.write("Prod/notes.txt", "not code")
        for name in ("Prod/Gone.cs", "Prod/", "Prod", "Prod/*.cs", "Prod\\New.cs", "prod/new.cs",
                     "./Prod/New.cs", "Prod/notes.txt", "docs/TODO.md"):
            with self.subTest(name=name):
                self.write_rules(dict(BOTH, **{name: "XX-7"}), lowest=0.1)
                self.refused("%s is on the list" % name)
                self.write_rules({name: "XX-7"}, lowest=0.1)
                self.assertEqual(self.snapshot()["test_ratio"], 0.62)

    def test_a_row_the_ledger_lacks_is_refused(self):
        for card in ("XX-8", "", " ", "XX", None, 7, ["XX-7"]):
            with self.subTest(card=card):
                self.write_rules({"Prod/New.cs": card, "Tests/NewTests.cs": "XX-7"}, lowest=0.1)
                self.refused("Prod/New.cs is left out under %s, which is not a row" % card)

    def test_a_shipped_row_still_explains_its_files(self):
        self.repo.write("docs/TODO.md", "## Backlog\n")
        self.repo.write("docs/CHANGELOG.md", "- [XX-7] SHIPPED abc1234 2026-12-21: in.\n")
        self.write_rules(BOTH, lowest=0.1)
        self.assertNotIn("not a row", self.ratchet()[1])

    def test_a_list_with_no_lowest_number_is_refused(self):
        self.write_rules(BOTH)
        self.refused("needs files", "and lowest")
        for lowest in (None, 0, -1, True, "1.7", float("nan"), float("inf")):
            with self.subTest(lowest=lowest):
                self.write_rules(BOTH, lowest=lowest)
                self.refused("needs files", "and lowest")

    def test_a_setting_of_another_shape_is_refused(self):
        no_rows = {"lowest": 0.1, "files": ["Prod/New.cs"]}
        for setting in (None, [], "Prod/New.cs", {"lowest": 0.1}, no_rows):
            with self.subTest(setting=setting):
                self.write_setting(setting)
                self.refused("needs files", "and lowest")


class VisibleTests(ExemptCase):
    LINE = ("  -> Test line ratio: 2.00 with 1 production and 1 test files left out, "
            "0.625 with every file counted in, lowest allowed 0.6.\n")

    def setUp(self):
        super().setUp()
        self.before = self.repo.git("rev-parse", "HEAD")
        self.add_new_part()
        self.write_rules(BOTH, lowest=0.6)

    def test_every_build_prints_the_count_and_both_ratios_green_or_red(self):
        self.floor_and_commit()
        code, out = self.ratchet()
        self.assertEqual(code, 0, out)
        self.assertEqual(out.count(self.LINE), 1)
        self.repo.write("Prod/Bad.cs", "try { } catch { }")
        code, out = self.ratchet()
        self.assertEqual(code, 1, out)
        self.assertIn("1 test files left out", out)

    def test_the_floor_prints_and_records_both(self):
        code, out = self.floor()
        self.assertEqual(code, 0, out)
        self.assertIn(self.LINE, out)
        snap = health.load_floor()["snapshot"]
        self.assertEqual((snap["test_ratio"], snap["test_ratio_all"]), (2.0, 0.625))
        self.assertEqual((snap["exempt_prod_files"], snap["exempt_test_files"]), (1, 1))

    def test_a_file_added_since_the_base_is_named_with_its_row(self):
        named = "  -> Newly left out of it since %s, under XX-7: Prod/New.cs, Tests/NewTests.cs.\n"
        self.assertIn(named % "HEAD", self.ratchet()[1])
        self.floor_and_commit()
        self.assertNotIn("Newly left out", self.ratchet()[1])
        self.assertIn(named % self.before, self.ratchet(self.before)[1])

    def test_a_moved_lowest_number_says_what_it_was(self):
        self.floor_and_commit()
        self.assertNotIn("lowest allowed was", self.ratchet()[1])
        self.write_rules(BOTH, lowest=0.2)
        self.assertIn("  -> Its lowest allowed was 0.6 at HEAD.\n", self.ratchet()[1])

    def test_a_lower_ratio_with_every_file_says_what_it_was_and_which_left_out_files_changed(self):
        base = self.floor_and_commit()
        self.assertNotIn("it was", self.ratchet(base)[1])
        self.repo.write("Prod/New.cs", lines_of("fresh", 31))
        self.repo.write("Tests/NewTests.cs", lines_of("freshTest", 4))
        for ref, (_code, out) in (("HEAD", self.ratchet()), (base, self.ratchet(base))):
            self.assertIn("  -> With every file counted in it was 0.625 at %s.\n" % ref, out)
            self.assertIn("  -> Left out files whose lines changed since %s: Prod/New.cs +1, "
                          "Tests/NewTests.cs -1.\n" % ref, out)

    def test_a_lower_ratio_from_a_file_off_the_list_names_no_left_out_file(self):
        self.repo.write("Tests/MoreTests.cs", lines_of("more", 20))
        self.floor_and_commit()
        self.repo.write("Prod/Other.cs", lines_of("other", 1))
        self.write_rules(BOTH, lowest=0.6)
        out = self.ratchet()[1]
        self.assertIn("it was 1.125 at HEAD.", out)
        self.assertNotIn("lines changed", out)

    def test_a_file_moved_to_another_row_says_so(self):
        self.repo.write("docs/TODO.md", LEDGER + "- [XX-8] 2026-12-21: Another row.\n")
        self.floor_and_commit()
        self.write_rules(dict(BOTH, **{"Prod/New.cs": "XX-8"}), lowest=0.6)
        self.assertIn("  -> Prod/New.cs is left out under XX-8, and was under XX-7 at HEAD.\n",
                      self.ratchet()[1])

    def test_the_count_of_each_kind_stands_in_its_own_place(self):
        self.repo.write("Prod/Second.cs", lines_of("second", 1))
        self.write_rules(dict(BOTH, **{"Prod/Second.cs": "XX-7"}), lowest=0.6)
        self.assertIn("with 2 production and 1 test files left out", self.ratchet()[1])

    def test_the_release_page_shows_both_ratios(self):
        self.floor_and_commit()
        health.configure(self.repo.root)
        page = health.render_md([health.build_record("1.0.0", "HEAD")])
        self.assertIn("| Test lines per production line | 2.00 |", page)
        self.assertIn("| Test lines per production line, every file counted in | 0.62 |", page)
        self.assertIn("| 2.00 (0.62 with every file) |", page)

    def test_a_release_from_before_a_listed_file_still_reports(self):
        health.configure(self.repo.root)
        snap = health.build_record("1.0.0", self.before)["snapshot"]
        left_out = snap["exempt_prod_files"], snap["exempt_test_files"]
        self.assertEqual((snap["test_ratio"], left_out), (2.0, (0, 0)))


class NoSettingTests(ExemptCase):
    """A repo without the setting sees the words and the record it always did."""

    def test_the_ratchet_and_the_floor_print_the_same_words(self):
        sha = health.load_floor()["sha"]
        self.assertEqual(self.ratchet()[1].replace("  -> Code health ratchet: ", ""),
                         "no measure worse than the best committed value (floor %s).\n"
                         "1 file rows hold, none over its row.\n" % sha)
        printed = [line.strip("| ") for line in self.floor(write=False)[1].splitlines()[1:-1]]
        self.assertEqual(printed[1:], [
            "silent (empty) catches: 0", "methods over 60 code lines: 0",
            "production files over 200 code lines: 0", "lines in repeated 8-line blocks: 0",
            "test lines per production line: 2.0", "file rows: 1, over the line: none"])

    def test_the_record_holds_the_same_measures_in_the_same_order(self):
        self.assertEqual(list(self.snapshot()), OLD_KEYS)
        self.assertEqual(list(health.load_floor()["snapshot"]), OLD_KEYS)

    def test_the_release_page_has_no_second_ratio(self):
        health.configure(self.repo.root)
        page = health.render_md([health.build_record("1.0.0", "HEAD")])
        self.assertIn("| Test lines per production line | 2.00 |", page)
        self.assertNotIn("every file", page)


if __name__ == "__main__":
    unittest.main()
