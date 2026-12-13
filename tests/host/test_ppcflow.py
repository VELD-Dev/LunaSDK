"""Host tests for tools/symbols/ppcflow.py (symbolic PPC register tracking)."""

import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "symbols"))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import ppcflow as F  # noqa: E402
from ppcasm import addi, assemble, b, bl, bne, cmpdi, li, lwz, mr, stdu, stw  # noqa: E402

BASE = 0x10000


def track(items, data=None, toc=0x30000):
    code, labels = assemble(BASE, items)
    words = [int.from_bytes(code[k:k + 4], "big") for k in range(0, len(code), 4)]
    data = data or {}
    t = F.Tracker(words, BASE, data.get, toc)
    t.run()
    return t, labels


class Decode(unittest.TestCase):
    def test_forms(self):
        i = F.decode(0x100, 0x38800001)             # li r4,1
        self.assertEqual((i.op, i.d, i.a, i.imm), ("addi", 4, 0, 1))
        i = F.decode(0x100, 0x80840000)             # lwz r4,0(r4)
        self.assertEqual((i.op, i.d, i.a, i.imm), ("load", 4, 4, 0))
        i = F.decode(0x287818, 0x482B8875)          # bl 0x54008c (get_cam_pos glue)
        self.assertEqual((i.op, i.link, i.target), ("b", True, 0x54008C))
        i = F.decode(0x100, 0x7C641B78)             # mr r4,r3
        self.assertEqual((i.op, i.d, i.a), ("mr", 4, 3))


class Tracker(unittest.TestCase):
    def test_call_arguments(self):
        t, _ = track([li(4, 7), mr(5, 3), bl(0x20000), mr(6, 3), bl(0x20004)])
        c0, c1 = t.calls
        self.assertEqual((c0.target, F.const(c0.gpr[4]), c0.gpr[5]), (0x20000, 7, ("reg", "r3")))
        self.assertEqual(c1.gpr[6], ("ret", 0, "r"))
        self.assertIsNone(c1.gpr[4], "r4 is volatile across a call")

    def test_stack_and_toc(self):
        t, _ = track([stdu(1, -128, 1), li(9, 5), stw(9, 112, 1), lwz(4, 112, 1),
                      lwz(5, 8, 2), addi(6, 1, 112), bl(0x20000)],
                     data={0x30008: 0xCAFE})
        c = t.calls[0]
        self.assertEqual(F.const(c.gpr[4]), 5)
        self.assertEqual(F.const(c.gpr[5]), 0xCAFE)
        self.assertEqual(c.gpr[6], ("stack", -16))
        self.assertEqual(c.stack[-16], (("const", 5), 4))

    def test_both_branch_paths(self):
        t, _ = track([cmpdi(3, 0), bne("other"), li(4, 1), bl(0x20000), b("end"),
                      "other", li(4, 2), bl(0x20004), "end"])
        got = {(c.target, F.const(c.gpr[4])) for c in t.calls}
        self.assertEqual(got, {(0x20000, 1), (0x20004, 2)})

    def test_leaves(self):
        v = ("op", "add", ("reg", "r3"), ("op", "rot", ("const", 1)))
        self.assertEqual(F.leaves(v), {("reg", "r3"), ("const", 1)})



class Conversions(unittest.TestCase):
    """Integer conversions keep their width and signedness (luabind.int_type)."""

    def test_decode(self):
        for word, ext in ((0x7C6307B4, "sext32"),    # extsw r3,r3
                          (0x78640020, "zext32"),    # clrldi r4,r3,32
                          (0x78640620, "zext8"),     # clrldi r4,r3,56
                          (0x5464063E, "zext8"),     # clrlwi r4,r3,24
                          (0xFC400E5E, "toint64"),   # fctidz f2,f1 (0x77D48)
                          (0xFC40081E, None),        # fctiwz f2,f1
                          (0xA8810070, "signed"),    # lha r4,112(r1)
                          (0xA0810070, None),        # lhz r4,112(r1)
                          (0x78640000, None)):       # rldicl r4,r3,0,0 (a move, not an extension)
            self.assertEqual(F.decode(0x1000, word).ext, ext, hex(word))


if __name__ == "__main__":
    unittest.main()
