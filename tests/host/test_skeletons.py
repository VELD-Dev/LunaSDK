"""Host tests for tools/symbols/skeletons.py (class skeletons and vtables in decls/)."""

import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "symbols"))

import skeletons as K  # noqa: E402

D = K.D


class InsertEntries(unittest.TestCase):
    def test_into_a_middle_section(self):
        text = "game: t\n\nclasses:\n  - { a: 1 }\n\nvtables:\n  - { b: 1 }\n"
        self.assertEqual(K.insert_entries(text, "classes", ["  - { a: 2 }"]),
                         "game: t\n\nclasses:\n  - { a: 1 }\n  - { a: 2 }\n\nvtables:\n  - { b: 1 }\n")

    def test_new_and_empty_sections(self):
        self.assertEqual(K.insert_entries("game: t\n", "classes", ["  - x"]), "game: t\n\nclasses:\n  - x\n")
        self.assertEqual(K.insert_entries("classes: []\n", "classes", ["  - x"]), "classes:\n  - x\n")
        self.assertEqual(K.insert_entries("game: t\n", "classes", []), "game: t\n")


class PlanClasses(unittest.TestCase):
    def test_adds_only_missing_and_reports_problems(self):
        table = {0x10: (-1, 0x8, 0), 0x11: (0x10, 0x20, 0xC00000), 0x12: (0x11, 0x30, 0), 0x13: (-1, 0x4, 0)}
        declared = [D.Skeleton(0x12, "Named12", "named", 0x11, 0x34, "d", "e"),   # size differs
                    D.Skeleton(0x10, "Class_0x10", "unknown", None, 0x8, "", ""),  # now in the .fields
                    D.Skeleton(0x99, "Class_0x99", "unknown", None, 0x8, "", "")]  # not in the table
        new, problems = K.plan_classes(table, {0x10}, declared)
        self.assertEqual(new, ["  - { number: 0x11, status: unknown, parent: 0x10, size: 0x20 }",
                               "  - { number: 0x13, status: unknown, size: 0x4 }"])
        self.assertEqual(len(problems), 3, problems)
        self.assertIn("size 0x30", problems[0] + problems[1] + problems[2])


if __name__ == "__main__":
    unittest.main()
