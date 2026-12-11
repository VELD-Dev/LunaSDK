"""Host tests for tools/symbols (PPC signature masks, search, symbol file edits).

Uses hand-assembled instruction words only: no game bytes (rule 7)."""

import pathlib
import struct
import sys
import textwrap
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "symbols"))

import lunasym  # noqa: E402
import ppcsig as P  # noqa: E402

FULL = P.FULL
# Instruction words used below.
STDU = 0xF821FF81        # stdu r1, -0x80(r1)
MFLR = 0x7C0802A6        # mflr r0
BL = 0x48001235          # bl +0x1234
BC = 0x4182000C          # beq +0xC
LWZ_TOC = 0x8162_93B0    # lwz r11, -0x6C50(r2)
LWZ_R11 = 0x812B_0010    # lwz r9, 0x10(r11)   (r11 came from the TOC)
LIS = 0x3D20_00EE        # lis r9, 0xEE
ADDI_R9 = 0x3929_403C    # addi r9, r9, 0x403C (low half of an address)
ORI_R9 = 0x6129_403C     # ori r9, r9, 0x403C
LD_TOC = 0xE962_8000     # ld r11, -0x8000(r2)
LWZ_R3 = 0x8063_0004     # lwz r3, 4(r3)       (r3 is an argument: exact)
LI = 0x3860_0001         # li r3, 1            (addi r3, 0, 1: exact)
BLR = 0x4E800020


def code(words: list[int], base: int = 0x10000) -> P.Code:
    return P.Code([(base, struct.pack(f">{len(words)}I", *words))])


class Masks(unittest.TestCase):
    def test_branches(self):
        self.assertEqual(P.masks([BL, BC, BLR]), [0xFC000003, 0xFFFF0003, FULL])

    def test_toc_and_absolute(self):
        self.assertEqual(P.masks([LWZ_TOC, LWZ_R11]), [0xFFFF0000, 0xFFFF0000])
        self.assertEqual(P.masks([LIS, ADDI_R9]), [0xFFFF0000, 0xFFFF0000])
        self.assertEqual(P.masks([LIS, ORI_R9]), [0xFFFF0000, 0xFFFF0000])
        self.assertEqual(P.masks([LD_TOC]), [0xFFFF0003])

    def test_exact(self):
        self.assertEqual(P.masks([STDU, MFLR, LWZ_R3, LI]), [FULL] * 4)

    def test_format_and_parse(self):
        text = P.format_sig([STDU, BL], P.masks([STDU, BL]))
        self.assertEqual(text, "F821FF81 48000001/FC000003")
        self.assertEqual(P.parse_sig(text), [(STDU, FULL), (0x48000001, 0xFC000003)])
        for bad in ("", "F821FF8", "48001235/FC000003", "zz000000"):
            with self.assertRaises(ValueError):
                P.parse_sig(bad)


class Search(unittest.TestCase):
    def test_find_masked_and_aligned(self):
        c = code([STDU, BL, 0, STDU, 0x48000105, 0])
        self.assertEqual(c.find(P.parse_sig("F821FF81 48000001/FC000003")), [0x10000, 0x1000C])
        self.assertEqual(c.find(P.parse_sig("F821FF81 48000001/FC000003"), limit=1), [0x10000])
        # An unaligned byte match is not a match.
        c2 = P.Code([(0x10000, b"\x00\x00" + struct.pack(">II", STDU, MFLR) + b"\x00\x00")])
        self.assertEqual(c2.find(P.parse_sig("F821FF81")), [])

    def test_make_grows_until_unique(self):
        # Two functions with the same first three instructions.
        c = code([STDU, MFLR, BL, LI, BLR, STDU, MFLR, BL, LWZ_R3, BLR])
        self.assertEqual(P.make(c, 0x10000, min_words=1), "F821FF81 7C0802A6 48000001/FC000003 38600001")
        self.assertEqual(P.make(c, 0x10014, min_words=1), "F821FF81 7C0802A6 48000001/FC000003 80630004")
        self.assertTrue(P.matches(c, 0x10014, "F821FF81 7C0802A6"))

    def test_make_none_when_identical(self):
        # From 0x10004 every prefix also matches at 0x10000.
        c = code([STDU, STDU, STDU])
        self.assertIsNone(P.make(c, 0x10004, min_words=1))

    def test_make_at_segment_end(self):
        c = code([MFLR, STDU, BLR])
        self.assertEqual(P.make(c, 0x10008, min_words=4), "4E800020")


class SymbolFile(unittest.TestCase):
    TEXT = textwrap.dedent("""\
        # header comment
        game: test
        eboot_sha1: abc
        symbols:
          - name: A
            kind: function
            opd: 0x100
            code: 0x10000
            toc: 0x200
            first_insn: 0xF821FF81   # stdu
            status: named
          - name: B
            kind: function
            opd: 0x108
            code: 0x10014
            toc: 0x200
            signature: "OLD"
            status: named
          - name: G
            kind: global
            address: 0x300
        """)

    def test_set_signatures_keeps_the_rest(self):
        out = lunasym.set_signatures(self.TEXT, {"A": "F821FF81", "B": "7C0802A6"})
        self.assertIn('    first_insn: 0xF821FF81   # stdu\n    signature: "F821FF81"\n    status: named', out)
        self.assertIn('    toc: 0x200\n    signature: "7C0802A6"\n    status: named', out)
        self.assertNotIn("OLD", out)
        self.assertTrue(out.startswith("# header comment\n"))
        self.assertEqual(out.count("signature"), 2)

    def test_check(self):
        import yaml
        words = [STDU, MFLR, BL, LI, BLR, STDU, MFLR, BL, LWZ_R3, BLR]
        elf = lunasym.Elf.__new__(lunasym.Elf)
        opd = struct.pack(">IIII", 0x10000, 0x200, 0x10014, 0x200)
        elf.segments = [lunasym.Segment(0x10000, struct.pack(f">{len(words)}I", *words), 40, 5),
                        lunasym.Segment(0x100, opd + b"\0" * 0x200, 0x300, 6)]
        db = yaml.safe_load(self.TEXT)
        db["symbols"][1]["signature"] = "F821FF81 7C0802A6 48000001/FC000003 80630004"
        self.assertEqual(lunasym.check(elf, "abc", db), [])
        db["symbols"][1]["signature"] = "F821FF81"
        db["symbols"][0]["first_insn"] = 0x7C0802A6
        db["symbols"][2]["address"] = 0x5000
        problems = lunasym.check(elf, "def", db)
        self.assertEqual(len(problems), 4, problems)


if __name__ == "__main__":
    unittest.main()
