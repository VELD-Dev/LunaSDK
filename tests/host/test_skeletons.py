"""Host tests for tools/symbols/skeletons.py (class skeletons and vtables in decls/)."""

import pathlib
import struct
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "symbols"))

import lunasym  # noqa: E402
import skeletons as K  # noqa: E402

D = K.D
TOC = 0x8000


def fake_image() -> K.Image:
    """Code at 0x10000; descriptors D0..D5 at 0x1000; vtables at 0x1100.

    0x10 A        [D0, D1]
    0x11 B : A    [D0, D5, D2]           overrides slot 1, adds slot 2
    0x12 C : A    [D0, D1, D3] + D4      D4's slot is referenced and followed by 0: cut
    0x13 P        [D0, D1, D2]           its child Q has 2 entries: cut to 2
    0x14 Q : P    [D0, D1]
    """
    data = bytearray(0x300)
    desc = [0x1000 + 8 * i for i in range(6)]
    for i, d in enumerate(desc):
        struct.pack_into(">II", data, d - 0x1000, 0x10000 + 4 * i, TOC)
    for at, entries in ((0x1100, [0, 1]), (0x1110, [0, 5, 2]), (0x1120, [0, 1, 3, 4]), (0x1140, [0, 1, 2]),
                        (0x1150, [0, 1])):
        for j, e in enumerate(entries):
            struct.pack_into(">I", data, at - 0x1000 + 4 * j, desc[e])
    struct.pack_into(">I", data, 0x1200 - 0x1000, 0x112C)        # a reference to C's last entry
    elf = lunasym.Elf.__new__(lunasym.Elf)
    elf.segments = [lunasym.Segment(0x10000, struct.pack(">8I", *[0x60000000] * 8), 32, 5),
                    lunasym.Segment(0x1000, bytes(data), len(data), 6)]
    return K.Image(elf, TOC)


TABLE = {0x10: (-1, 8, 0x1100), 0x11: (0x10, 8, 0x1110), 0x12: (0x10, 8, 0x1120), 0x13: (-1, 8, 0x1140),
         0x14: (0x13, 8, 0x1150), 0x15: (0x10, 8, 0)}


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


class Vtables(unittest.TestCase):
    def test_measure_and_corrections(self):
        raw, notes = K.measure(fake_image(), TABLE)
        self.assertEqual({n: len(e) for n, e in raw.items()}, {0x10: 2, 0x11: 3, 0x12: 3, 0x13: 2, 0x14: 2})
        self.assertEqual(len(notes), 2, notes)
        self.assertIn("member-function pointer", notes[0])
        self.assertIn("class 0x13", notes[1])

    def test_plan(self):
        d = D.Decls("t", "", [], [], [], [])
        vt, funcs, syms, problems, _ = K.plan_vtables(fake_image(), TABLE, d, {"symbols": []},
                                                      sign=lambda a: "SIG")
        self.assertEqual(problems, [])
        self.assertEqual(len(vt), 5)
        self.assertEqual(funcs, [
            "  - { name: sub_10000, status: unknown, signature: raw, slot: 0, classes: [0x10, 0x13] }",
            "  - { name: sub_10004, status: unknown, signature: raw, slot: 1, classes: [0x10, 0x13] }",
            "  - { name: sub_10008, status: unknown, signature: raw, slot: 2, classes: [0x11] }",
            "  - { name: sub_1000C, status: unknown, signature: raw, slot: 2, classes: [0x12] }",
            "  - { name: sub_10014, status: unknown, signature: raw, slot: 1, classes: [0x11] }"])
        self.assertIn("    opd: 0x00001028\n    code: 0x00010014\n    toc: 0x00008000\n"
                      "    first_insn: 0x60000000\n    signature: \"SIG\"", syms[4])

    def test_existing_entries_are_kept(self):
        f = D.Function("sub_10008", None, "unknown", None, False, "", "", [], 2, [0x11, 0x12])
        d = D.Decls("t", "", [f], [], [], [], [], [D.Vtable(0x10, "named", 3, {}, "", "")])
        vt, funcs, syms, problems, _ = K.plan_vtables(
            fake_image(), TABLE, d, {"symbols": [{"name": "Named", "kind": "function", "opd": 0x1000}]})
        self.assertEqual(len(vt), 4)
        self.assertEqual(len(funcs), 3)       # sub_10000 is in the symbol file as Named; sub_10008 declared
        self.assertEqual(len(problems), 2, problems)   # 0x10 has 2 slots, not 3; sub_10008 classes differ


if __name__ == "__main__":
    unittest.main()
