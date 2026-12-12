"""Tests for tools/symbols/gamestable.py (the loader's game version table)."""

import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "symbols"))

import gamestable as GT  # noqa: E402


def fn(code, insn, status="named"):
    return {"name": f"f_{code:x}", "kind": "function", "code": code, "first_insn": insn, "status": status}


class CheckWords(unittest.TestCase):
    def test_verified_first_then_spread(self):
        syms = [fn(0x1000, 1, "verified"), fn(0x2000, 2, "verified")]
        syms += [fn(0x10000 + 4 * k, k) for k in range(100)]
        syms.append({"name": "g", "kind": "global", "code": 0x5000, "first_insn": 9})
        syms.append(fn(0x6000, None))
        words = GT.check_words(syms, limit=6)
        self.assertEqual(len(words), 6)
        self.assertIn((0x1000, 1), words)
        self.assertIn((0x2000, 2), words)
        self.assertEqual(words, sorted(words))
        named = [w for w in words if w[0] >= 0x10000]
        self.assertEqual(named, [(0x10000, 0), (0x10000 + 4 * 25, 25), (0x10000 + 4 * 50, 50),
                                 (0x10000 + 4 * 75, 75)])

    def test_few_symbols(self):
        self.assertEqual(GT.check_words([fn(0x10, 7)], limit=32), [(0x10, 7)])
        self.assertEqual(GT.check_words([]), [])


class Names(unittest.TestCase):
    def test_fnv1a64(self):
        # Reference values of 64-bit FNV-1a; loader/core/detect.h hash_name
        # is checked against the same ones (tests/host/loader_core/test_hook.cpp).
        self.assertEqual(GT.fnv1a64(""), 0xCBF29CE484222325)
        self.assertEqual(GT.fnv1a64("a"), 0xAF63DC4C8601EC8C)
        self.assertEqual(GT.fnv1a64("foobar"), 0x85944171F73967E8)

    def test_functions_sorted_and_filtered(self):
        syms = [dict(fn(0x30, 1, "named"), name="b"), dict(fn(0x20, 1, "verified"), name="a"),
                dict(fn(0x40, 1, "unknown"), name="c")]
        out = GT.functions(syms)
        self.assertEqual([n for *_, n in out], sorted(["a", "b"], key=GT.fnv1a64))
        with self.assertRaises(SystemExit):
            GT.functions(syms + [dict(fn(0x50, 1, "named"), name="a")])


class Globals(unittest.TestCase):
    def test_globals_and_toc(self):
        syms = [{"name": "G", "kind": "global", "address": 0xEF7D90, "status": "verified"},
                {"name": "H", "kind": "global", "address": 0x10, "status": "unknown"},
                dict(fn(0x10, 1), toc=0xD34770), dict(fn(0x20, 1), toc=0xD34770), dict(fn(0x30, 1), toc=0x1)]
        self.assertEqual(GT.globals_(syms), [(GT.fnv1a64("G"), 0xEF7D90, "G")])
        self.assertEqual(GT.game_toc(syms), 0xD34770)
        text = GT.generate([("x.yaml", dict(Generate.DATA, symbols=Generate.DATA["symbols"] + syms))])
        self.assertIn(f"{{0x{GT.fnv1a64('G'):016X}ull, 0x00EF7D90u}},  // G", text)
        self.assertIn("0x00D34770u, kGlobals0, 1},", text)


class Generate(unittest.TestCase):
    DATA = {"game": "acit", "title": 'R&C "x" é', "title_id": "NPUA80966", "app_ver": "01.20",
            "eboot_sha1": "ab", "symbols": [fn(0x10280, 0x38400000, "verified")]}

    def test_output(self):
        text = GT.generate([("NPUA80966-01.20.yaml", self.DATA)])
        self.assertIn("{0x00010280u, 0x38400000u},", text)
        self.assertIn('"R&C \\"x\\" \\303\\251"', text)
        self.assertIn('"NPUA80966", "01.20", "ab", kChecks0, 1, kFunctions0, 1, kVtables0, 0, '
                      '0x00000000u, kGlobals0, 0},', text)
        self.assertIn(f"{{0x{GT.fnv1a64('f_10280'):016X}ull, 0x00010280u, 0x00000000u}},  // f_10280", text)
        self.assertIn("const std::size_t kGameVersionCount = 1;", text)

    def test_missing_key(self):
        data = dict(self.DATA)
        del data["title_id"]
        with self.assertRaises(SystemExit):
            GT.generate([("x.yaml", data)])

    def test_bad_formats(self):
        for key, value in (("title_id", "NPUA8096"), ("app_ver", "1.2a")):
            data = dict(self.DATA, **{key: value})
            with self.assertRaises(SystemExit):
                GT.generate([("x.yaml", data)])

    def test_real_symbols(self):
        path = ROOT / "symbols" / "acit" / "NPUA80966-01.20.yaml"
        with tempfile.TemporaryDirectory() as d:
            out = pathlib.Path(d) / "games.gen.cpp"
            self.assertEqual(GT.main(["-o", str(out), str(path)]), 0)
            text = out.read_text()
        checks = text[text.index("kChecks0[]"):text.index("kFunctions0[]")]
        self.assertEqual(checks.count("u, 0x"), GT.CHECKS)
        # Functions by name, sorted by hash; vtables from the classes CSV.
        self.assertIn("// sub_1705C4", text)
        self.assertIn("{0x47u, 58u, 0x00C52D88u},", text)
        # The entry point (verified) is always checked.
        self.assertIn("{0x00010280u, 0x38400000u},", text)


if __name__ == "__main__":
    unittest.main()
