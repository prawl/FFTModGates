"""A build says which numbers the owner let fall under their floor, and how far."""
import unittest

from test_ratio_exempt import ExemptCase, lines_of

SAID = "  -> ON LEAVE from its floor under XX-7: "


class LeaveCase(ExemptCase):
    def widen(self):
        code, out = self.floor(allow_worse=True, card="XX-7")
        self.assertEqual(0, code, out)
        self.repo.commit()

    def test_no_leave_no_word(self):
        code, out = self.ratchet()
        self.assertEqual(0, code, out)
        self.assertNotIn("ON LEAVE", out)

    def test_a_total_on_leave_is_named_with_its_floor_on_every_build(self):
        self.repo.write("Prod/More.cs", lines_of("more", 10))
        self.widen()
        for _ in range(2):
            code, out = self.ratchet()
            self.assertEqual(0, code, out)
            self.assertIn(SAID + "test lines per production line, its floor is now 1.0.\n", out)
        self.assertEqual(1, out.count("ON LEAVE"))

    def test_a_file_on_leave_is_named_with_its_row(self):
        self.repo.write("Prod/Old.cs", lines_of("old", 10) + "\n// one\n// two")
        self.repo.write("Tests/OldTests.cs", lines_of("oldTest", 40))
        self.widen()
        out = self.ratchet()[1]
        self.assertIn(SAID + "Old.cs, its floor is now 2 comment lines, 2 longest comment block, "
                      "10 code lines, 0 silent catches, 0 methods over 60 code lines.\n", out)
        self.assertEqual(1, out.count("ON LEAVE"))

    def test_a_leave_with_no_ledger_row_is_no_leave(self):
        self.repo.write("Prod/More.cs", lines_of("more", 10))
        self.widen()
        self.repo.write("docs/TODO.md", "## Backlog\n")
        self.repo.commit()
        out = self.ratchet()[1]
        self.assertNotIn("ON LEAVE", out)
        self.assertIn("test_ratio was widened under XX-7, which is not a row of the ledger", out)


del ExemptCase

if __name__ == "__main__":
    unittest.main()
