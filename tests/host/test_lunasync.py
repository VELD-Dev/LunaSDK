"""Host tests for tools/symbols/lunasync.py (Ghidra <-> decls/ + symbols/).

The merge output is fed back to the decls reader and lint, so the tests prove
the appended YAML is valid, not just that it looks right."""

import pathlib
import sys
import tempfile
import textwrap
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "symbols"))

import lunasync as S  # noqa: E402

D = S.D
yaml = S.yaml

KNOWN = D.Known(enums={"Level": 4}, classes={"HeroSettings": (0x100, 4)}, class_names={"Hero"})

FUNCTIONS = textwrap.dedent("""\
    # header comment, kept
    game: test

    functions:
      - name: Old_Func
        status: named
        signature: "u32 ()"
        hookable: false
        doc: "Existing."
        evidence: "Existing."
    """)
GLOBALS = "game: test\n\nglobals: []\n"
TYPES = "game: test\nenums: []\nstructs: []\n"
SYMBOLS = textwrap.dedent("""\
    game: test
    symbols:
      - name: Old_Func
        kind: function
        opd: 0x00000100
        code: 0x00010000
        toc: 0x00000200
        status: named
        evidence: "x"
    """)


def fn(name, ns="", code=0x10010, opd=0x108, ret="uint", params=(), comment="Does it.\n\nEvidence: Seen."):
    return {"name": name, "namespace": ns, "code": code, "opd": opd, "toc": 0x200,
            "first_insn": 0xF821FF81, "return": ret,
            "params": [{"name": n, "type": t} for n, t in params], "comment": comment}


class Pieces(unittest.TestCase):
    def setUp(self):
        self.types = S.Types(D.Decls("test", "", [], [], [], []), KNOWN)

    def test_translate(self):
        t = self.types.translate
        self.assertEqual(t("uint"), "u32")
        self.assertEqual(t("Level"), "Level")
        self.assertEqual(t("Hero *"), "HeroSettings*")
        self.assertEqual(t("HeroSettings * *"), "HeroSettings**")
        self.assertEqual(t("SomeGhidraStruct *"), "void*")
        self.assertIsNone(t("SomeGhidraStruct * *"))
        self.assertIsNone(t("SomeGhidraStruct"))
        self.assertIsNone(t("undefined"))
        self.assertIsNone(t("ulong"))
        self.assertIsNone(t("void * *"))

    def test_comment_round_trip(self):
        text = S.comment_for("Does it.", "Seen in game.", "named", False)
        self.assertEqual(S.parse_comment(text), ("Does it.", "Seen in game.", False))
        self.assertEqual(S.parse_comment("A\nwrapped line.\n\nEvidence: x"), ("A wrapped line.", "x", True))
        self.assertEqual(S.parse_comment(None), ("", "", True))

    def test_names(self):
        self.assertEqual(S.decls_name("Jump", "Hero", {"Hero"}), ("Hero", "Jump"))
        self.assertEqual(S.decls_name("Get", "Players", {"Hero"}), (None, "Players_Get"))
        self.assertEqual(S.decls_name("Get", "A::B", set()), (None, "A_B_Get"))
        self.assertEqual(S.decls_name("Moby_FromHandle", "", set()), (None, "Moby_FromHandle"))

    def test_append_entries(self):
        self.assertEqual(S.append_entries("globals: []\n", "globals", ["  - a"]), "globals:\n\n  - a\n")
        self.assertEqual(S.append_entries("x: 1\n", "globals", ["  - a"]), "x: 1\n\nglobals:\n\n  - a\n")
        self.assertEqual(S.append_entries("x\n", "globals", []), "x\n")


class Merge(unittest.TestCase):
    def run_merge(self, export):
        tmp = pathlib.Path(tempfile.mkdtemp())
        game = tmp / "decls" / "test"
        game.mkdir(parents=True)
        (game / "functions.yaml").write_text(FUNCTIONS)
        (game / "globals.yaml").write_text(GLOBALS)
        (game / "types.yaml").write_text(TYPES)
        d, issues = D.load(str(game))
        self.assertEqual(issues, [])
        nf, ng, ns, rep = S.merge(export, d, KNOWN, yaml.safe_load(SYMBOLS))
        (game / "functions.yaml").write_text(S.append_entries(FUNCTIONS, "functions", nf))
        (game / "globals.yaml").write_text(S.append_entries(GLOBALS, "globals", ng))
        sym = tmp / "symbols.yaml"
        sym.write_text(S.append_entries(SYMBOLS, "symbols", ns))
        d2, issues = D.load(str(game))
        issues += D.check(d2, KNOWN)
        issues += D.check_symbols(d2, str(sym))[0]
        return d2, rep, issues, (game / "functions.yaml").read_text()

    def test_new_entries_pass_the_lint(self):
        export = {"program": "EBOOT.elf", "functions": [
            fn("Jump", "Hero", params=[("this", "Hero *"), ("height", "float")], ret="void"),
            fn("Get", "Players", code=0x10020, opd=0x110, ret="Level",
               comment="Gets.\n\nEvidence: Seen.\n\nHookable: no"),
        ], "globals": [
            {"name": "Level_Now", "namespace": "", "address": 0x900, "type": "Level",
             "comment": "The level.\n\nEvidence: Read."},
        ]}
        d, rep, issues, text = self.run_merge(export)
        self.assertEqual(issues, [])
        self.assertEqual((rep.skipped, rep.conflicts), ([], []))
        jump = next(f for f in d.functions if f.symbol == "Hero::Jump")
        self.assertEqual([(p.type.spelling, p.name) for p in jump.signature.params],
                         [("HeroSettings*", "self"), ("float", "height")])
        get = next(f for f in d.functions if f.symbol == "Players_Get")
        self.assertFalse(get.hookable)
        self.assertEqual([g.name for g in d.globals], ["Level_Now"])
        self.assertTrue(text.startswith("# header comment, kept\n"))

    def test_skips_and_conflicts(self):
        export = {"functions": [
            fn("Old_Func", code=0x10000, opd=0x104),                # opd differs
            fn("NoDoc", comment="Evidence: only."),
            fn("Untyped", ret="undefined"),
            fn("NoThis", "Hero", params=[("x", "int")]),
            fn("Bad-Name"),
        ], "globals": [
            {"name": "Odd", "address": 0x900, "type": "undefined", "comment": "x\n\nEvidence: y"},
        ]}
        d, rep, issues, _ = self.run_merge(export)
        self.assertEqual(issues, [])
        self.assertEqual(rep.added, [])
        self.assertEqual(len(rep.skipped), 5, rep.skipped)
        self.assertEqual(len(rep.conflicts), 1)
        self.assertIn("opd 0x100", rep.conflicts[0])

    def test_plan(self):
        d, _, _, _ = self.run_merge({"functions": [fn("Jump", "Hero", params=[("this", "Hero *")])]})
        syms = yaml.safe_load(S.append_entries(SYMBOLS, "symbols", [S.symbol_yaml(
            {"name": "Hero::Jump", "kind": "function", "opd": 0x108, "code": 0x10010, "toc": 0x200,
             "evidence": "x"})]))
        p = S.plan(d, syms)
        self.assertEqual([(f["name"], f["code"]) for f in p["functions"]],
                         [("Old_Func", 0x10000), ("Hero::Jump", 0x10010)])
        self.assertIn("Hookable: no", p["functions"][0]["comment"])


class ClassPlan(unittest.TestCase):
    def test_named_classes_with_parent_vtable(self):
        tmp = pathlib.Path(tempfile.mkdtemp()) / "t-classes.csv"
        tmp.write_text("# comment\nnumber,parent,size,vtable\n0x6,-1,0x8,0xC21600\n"
                       "0x47,0x6,0x20,0xC22000\n0x48,0x47,0x30,0x0\n0x337,0x47,0x160,0xC45230\n")
        table = S.read_class_table(str(tmp))
        self.assertEqual(table[0x337], (0x47, 0x160, 0xC45230))
        plan = S.class_plan(table, {0x6: "Base", 0x47: "Mid", 0x48: "NoVtable", 0x337: "Leaf"})
        self.assertEqual([(c["name"], c["parent_vtable"]) for c in plan],
                         [("Base", 0), ("Mid", 0xC21600), ("Leaf", 0xC22000)])
        self.assertEqual(plan[2]["parent_name"], "Mid")


class SlotPlan(unittest.TestCase):
    def test_names_come_from_the_introducing_class(self):
        table = {0x6: (-1, 8, 0xC1), 0x47: (0x6, 0x20, 0xC2), 0x337: (0x47, 0x40, 0xC3), 0x55: (-1, 8, 0xC4)}
        d = D.Decls("t", "", [
            D.Function("sub_100", None, "unknown", None, False, "", "", [], 6, [0x337]),
            D.Function("sub_200", None, "unknown", None, False, "", "", [], 6, [0x55]),
            D.Function("sub_300", None, "unknown", None, False, "", "", [], 7, [0x47]),
        ], [], [], [], [], [D.Vtable(0x47, "named", 8, {6: "Update"}, "", ""), D.Vtable(0x55, "named", 7, {}, "", "")])
        syms = {"symbols": [{"name": f"sub_{c}", "kind": "function", "code": int(c, 16)} for c in ("100", "200")]}
        p = S.slot_plan(d, syms, table, {0x337: "Leaf"})
        self.assertEqual([(x["decl"], x["classes"], x["name"]) for x in p],
                         [("sub_100", ["Leaf"], "Update"), ("sub_200", ["Class_0x55"], "")])


if __name__ == "__main__":
    unittest.main()
