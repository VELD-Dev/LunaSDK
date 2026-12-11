"""Host tests for tools/fieldslint (the .fields reader and the lint rules)."""

import contextlib
import io
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "fieldslint"))

import fields as F  # noqa: E402
import fieldslint  # noqa: E402

CLASSES = ROOT / "external" / "relunacy" / "ReLunacy.Engine" / "Resources" / "Classes"
KNOWN = ROOT / "tools" / "fieldslint" / "known-issues.txt"
ACIT_TABLE = ROOT / "symbols" / "acit" / "NPUA80966-01.20-classes.csv"
FIXES = ROOT / "tools" / "fieldslint" / "fixes" / "relunacy-41abc8d.patch"

HEADER = """\
# Test file.
#   types: u8 u16 u32 s32 float bool bool32 text sound effect  ref  Moby Path Volume Clue Controller Scent Area Pod
#          ref list  Volume list  Controller list ...  a pointer to a list of references, read-only
#          component(size)  or the name of an enum declared below
#   enum Name : u32 { Entry = 1; }

"""


def lint_text(body: str) -> list[fieldslint.Diagnostic]:
    ff = F.parse(HEADER + textwrap.dedent(body), "test.fields")
    return fieldslint.lint(ff, "")


def rules(body: str, severity: str | None = None) -> list[str]:
    return [d.rule for d in lint_text(body) if severity is None or d.severity == severity]


class Reader(unittest.TestCase):
    def test_reads_relunacy_syntax(self):
        ff = F.parse(HEADER + textwrap.dedent("""\
            enum Level : u16
            {
                None = 0;
                Zolar = 0x2;
            }

            class 0x4C2 SpacePlanet : 0x11D
            {
                size 0x100;
                icon SpaceAttackController;
                label "Planet";
                [0xC8, Level, default Zolar] Destination level = "Where it \\"lands\\".";
                [0xD4, Volume list, runtime] Volumes = "";
                [0xE0, component(0x10)] Box;
                [0x3C, s32] = "-1 in every file.";
            }
            """))
        self.assertEqual(ff.problems, [])
        cls = ff.classes[0x4C2]
        self.assertEqual((cls.name, cls.parent, cls.size, cls.icon, cls.label),
                         ("SpacePlanet", 0x11D, 0x100, "SpaceAttackController", "Planet"))
        level, volumes, box, unnamed = cls.fields
        self.assertEqual((level.type.kind, level.type.length, level.default), ("enum", 2, "Zolar"))
        self.assertEqual(level.description, 'Where it "lands".')
        self.assertEqual((volumes.type.kind, volumes.type.name, volumes.runtime), ("reflist", "Volume", True))
        self.assertEqual((box.type.kind, box.type.length, box.name), ("component", 0x10, "Box"))
        self.assertEqual((unnamed.name, unnamed.offset), ("", 0x3C))
        self.assertEqual(ff.enums["Level"].entries[1][:2], ("Zolar", 2))

    def test_enum_typed_before_its_declaration_takes_its_size(self):
        ff = F.parse(HEADER + "class 0x10 A\n{\n    [0x4, Mode] M;\n}\nenum Mode : u8\n{\n    X = 1;\n}\n")
        self.assertEqual(ff.classes[0x10].fields[0].type.length, 1)

    def test_records_what_relunacy_would_skip(self):
        ff = F.parse(HEADER + "class 0x10 A\n{\n    [0x4 u32 Broken;\n    nonsense here\n    [zz, u32] Bad;\n}\n")
        self.assertEqual([p.rule for p in ff.problems], ["syntax", "syntax", "syntax"])

    def test_header_comment_is_kept_apart(self):
        ff = F.parse(HEADER)
        self.assertTrue(ff.header[0].startswith("# Test file."))


class Rules(unittest.TestCase):
    def test_clean_file(self):
        self.assertEqual(lint_text("""\
            class 0x10 Base
            {
                [0x4, u32] A;
            }
            class 0x11 Child : 0x10
            {
                [0x8, u16] B;
                [0xA, u8] C;
                [0xC, component(0x8)] Obj;
                [0xC, float] Inside obj;
                [0x10, Moby] Also inside;
            }
            """), [])

    def test_duplicate_class_and_self_inheritance(self):
        got = rules("class 0x66 M\n{\n}\nclass 0x66 M : 0x66\n{\n}\n")
        self.assertEqual(sorted(got), ["duplicate-class", "self-inheritance"])

    def test_cycle(self):
        got = rules("class 0x10 A : 0x11\n{\n}\nclass 0x11 B : 0x10\n{\n}\n")
        self.assertEqual(got, ["cyclic-inheritance", "cyclic-inheritance"])

    def test_undeclared_parent(self):
        d, = lint_text("class 0x10 A : 0x99\n{\n}\n")
        self.assertEqual((d.rule, d.key, d.severity), ("undeclared-parent", "0x10:0x99", "warning"))

    def test_overlap_and_duplicate_field(self):
        self.assertEqual(rules("class 0x10 A\n{\n    [0x4, u32] X;\n    [0x6, u16] Y;\n}\n"), ["overlap"])
        self.assertEqual(rules("class 0x10 A\n{\n    [0x4, u32] X;\n    [0x4, u32] Y;\n}\n"),
                         ["duplicate-field"])

    def test_field_inside_component_is_a_member(self):
        self.assertEqual(rules("class 0x10 A\n{\n    [0x8, component(0x8)] O;\n    [0xC, u32] M;\n}\n"), [])

    def test_field_crossing_component_edge(self):
        self.assertEqual(rules("class 0x10 A\n{\n    [0x8, component(0x6)] O;\n    [0xC, u32] M;\n}\n"),
                         ["component-crossing"])

    def test_parent_retype_overlap_and_repeat(self):
        base = "class 0x10 A\n{\n    [0x8, u32] X;\n}\n"
        self.assertEqual(rules(base + "class 0x11 B : 0x10\n{\n    [0x8, ref] X;\n}\n"), ["parent-retype"])
        self.assertEqual(rules(base + "class 0x11 B : 0x10\n{\n    [0xA, u16] X;\n}\n"), ["parent-overlap"])
        d, = lint_text(base + "class 0x11 B : 0x10\n{\n    [0x8, u32] Again;\n}\n")
        self.assertEqual((d.rule, d.severity), ("parent-repeat", "warning"))

    def test_grandparent_fields_count(self):
        got = rules("class 0x10 A\n{\n    [0x8, u32] X;\n}\nclass 0x11 B : 0x10\n{\n}\n"
                    "class 0x12 C : 0x11\n{\n    [0x8, float] X;\n}\n")
        self.assertEqual(got, ["parent-retype"])

    def test_alignment(self):
        self.assertEqual(rules("class 0x10 A\n{\n    [0x5, u16] X;\n    [0x8, u8] Y;\n    [0xA, u16] Z;\n}\n"),
                         ["misaligned"])
        self.assertEqual(rules("class 0x10 A\n{\n    [0x54A, float] X;\n}\n"), ["misaligned"])
        # An enum aligns on its own size; a component has no requirement.
        self.assertEqual(rules("enum E : u8\n{\n    A = 1;\n}\nclass 0x10 A\n{\n    [0x5, E] X;\n"
                               "    [0x9, component(0x3)] Y;\n}\n"), [])

    def test_class_number_and_size(self):
        self.assertEqual(rules("class 0x10 A\n{\n    [0x0, u32] X;\n}\n"), ["class-number"])
        self.assertEqual(rules("class 0x10 A\n{\n    size 0x8;\n    [0x8, u32] X;\n}\n"), ["out-of-size"])

    def test_unknown_and_undocumented_types(self):
        self.assertEqual(rules("class 0x10 A\n{\n    [0x4, Mystery] X;\n}\n"), ["unknown-type"])
        got = lint_text("class 0x10 A\n{\n    [0x4, mobyclass] X;\n    [0x8, ptr Script] Y;\n}\n")
        self.assertEqual([(d.rule, d.severity) for d in got], [("undocumented-type", "warning")] * 2)

    def test_enum_entries_and_defaults(self):
        got = rules("enum E : u8\n{\n    A = 1;\n    A = 2;\n    B = 300;\n}\n"
                    "class 0x10 C\n{\n    [0x4, E, default Nope] X;\n    [0x8, float, default abc] Y;\n}\n")
        self.assertEqual(sorted(got), ["bad-default", "bad-default", "enum-entry", "enum-entry"])

    def test_possible_bool32(self):
        d, = lint_text("class 0x10 A\n{\n    [0xB, bool] Flag;\n}\n")
        self.assertEqual((d.rule, d.severity), ("possible-bool32", "warning"))
        self.assertEqual(rules("class 0x10 A\n{\n    [0x8, u16] X;\n    [0xB, bool] Flag;\n}\n"), [])

    def test_shared_syntax_header(self):
        with tempfile.TemporaryDirectory() as tmp:
            pathlib.Path(tmp, "Ref.fields").write_text(HEADER)
            ff = F.parse("# Same syntax as Ref.fields (see its header).\n\n"
                         "class 0x10 A\n{\n    [0x4, ptr Element] X;\n}\n", "Other.fields")
            got = fieldslint.lint(ff, tmp)
        self.assertEqual([d.rule for d in got], ["undocumented-type"])


class ClassTable(unittest.TestCase):
    TABLE = {n: fieldslint.TableClass(n, p, size, 0) for n, p, size in
             [(0x10, None, 0x20), (0x11, 0x10, 0x30), (0x12, 0x10, 0x40)]}

    def lint(self, body):
        return fieldslint.lint(
            F.parse(HEADER + textwrap.dedent(body), "t.fields"), "", self.TABLE)

    def test_matching_file_is_clean(self):
        self.assertEqual(self.lint("class 0x10 A\n{\n    [0x1C, u32] X;\n}\n"
                                   "class 0x11 B : 0x10\n{\n    [0x2C, float] Y;\n}\n"), [])

    def test_parent_size_and_unknown(self):
        got = {(d.rule, d.key) for d in self.lint(
            "class 0x10 A\n{\n    [0x20, u32] X;\n}\nclass 0x11 B\n{\n}\nclass 0x12 C : 0x11\n{\n}\n"
            "class 0x99 D : 0x10\n{\n}\n")}
        self.assertEqual(got, {("table-size", "0x10+0x20"), ("table-parent", "0x11"),
                               ("table-parent", "0x12"), ("table-unknown", "0x99")})

    def test_undeclared_parent_gets_the_game_parent(self):
        d, = fieldslint.lint(F.parse(HEADER + "class 0x11 B : 0x10\n{\n}\n", "t.fields"), "",
                             {0x10: fieldslint.TableClass(0x10, 0x5, 0x20, 0),
                              0x11: fieldslint.TableClass(0x11, 0x10, 0x20, 0)})
        self.assertIn("game: parent 0x5, size 0x20", d.message)

    def test_missing_classes(self):
        ff = F.parse(HEADER + "class 0x11 B : 0x10\n{\n}\n", "t.fields")
        self.assertEqual(fieldslint.missing_classes(ff, self.TABLE),
                         ["class 0x10  # instance size 0x20", "class 0x12 : 0x10  # instance size 0x40"])

    def test_read_class_table(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp, "t.csv")
            path.write_text("# comment\nnumber,parent,size,vtable\n0x10,-1,0x20,0x0\n0x11,0x10,0x30,0xC00\n")
            table = fieldslint.read_class_table(str(path))
            self.assertEqual((table[0x10].parent, table[0x11].parent, table[0x11].vtable), (None, 0x10, 0xC00))
            path.write_text("number,parent,size,vtable\n0x10,zz,0x20,0\n")
            with self.assertRaises(ValueError):
                fieldslint.read_class_table(str(path))


class Cli(unittest.TestCase):
    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = fieldslint.main(list(args))
        return code, out.getvalue()

    def test_known_issues_and_stale_entries(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp, "G.fields")
            path.write_text(HEADER + "class 0x10 A\n{\n    [0x5, u16] X;\n}\n")
            known = pathlib.Path(tmp, "known.txt")
            code, out = self.run_cli(str(path))
            self.assertEqual(code, 1)
            self.assertIn("G.fields:9: error: class 0x10 [0x5, u16]: a 2-byte field must be 2-byte aligned [misaligned]", out)
            known.write_text("G.fields misaligned 0x10+0x5  # accepted\n")
            self.assertEqual(self.run_cli("--known", str(known), str(path))[0], 0)
            known.write_text("G.fields misaligned 0x10+0x5\nG.fields overlap 0x10+0x8\n")
            code, out = self.run_cli("--known", str(known), str(path))
            self.assertEqual(code, 1)
            self.assertIn("no longer found", out)

    def test_werror(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp, "G.fields")
            path.write_text(HEADER + "class 0x10 A\n{\n    [0xB, bool] F;\n}\n")
            self.assertEqual(self.run_cli(str(path))[0], 0)
            self.assertEqual(self.run_cli("--werror", str(path))[0], 1)


@unittest.skipUnless(CLASSES.is_dir(), "ReLunacy submodule not checked out")
class PinnedRelunacy(unittest.TestCase):
    """Phase 1 criterion: the lint finds the known issues of the pinned files."""

    def diags(self, game):
        return fieldslint.lint(F.load(str(CLASSES / f"{game}.fields")), str(CLASSES))

    def ids(self, game, severity="error"):
        return {(d.rule, d.key) for d in self.diags(game) if d.severity == severity}

    def test_errors_are_exactly_the_known_issues(self):
        table = fieldslint.read_class_table(str(ACIT_TABLE))
        found = {d.known_id() for p in sorted(CLASSES.glob("*.fields"))
                 for d in fieldslint.lint(F.load(str(p)), str(CLASSES),
                                          table if p.name == "ACrackInTime.fields" else None)
                 if d.severity == "error"}
        self.assertEqual(found, fieldslint.read_known(str(KNOWN)))

    def test_plan_known_issues(self):
        self.assertTrue({("self-inheritance", "0x66")} <= self.ids("ToolsOfDestruction"))
        self.assertTrue({("self-inheritance", "0x66"), ("duplicate-class", "0x66")} <= self.ids("QuestForBooty"))
        acit = self.ids("ACrackInTime")
        undeclared = {k.split(":")[1] for r, k in self.ids("ACrackInTime", "warning") if r == "undeclared-parent"}
        self.assertEqual(undeclared, {"0x149", "0x274", "0x44B", "0x522", "0x66C"})
        self.assertIn(("misaligned", "0x24C+0x54A"), acit)
        self.assertIn(("parent-retype", "0x198+0xD24"), acit)
        types = {d.message.split("'")[1] for d in self.diags("RFallOfMan") if d.rule == "undocumented-type"}
        self.assertEqual(types, {"mobyclass", "ptr Element", "ptr Variable", "ptr Script", "ptr String"})
        self.assertTrue(any(d.rule == "possible-bool32" for d in self.diags("ToolsOfDestruction")))


@unittest.skipUnless(CLASSES.is_dir() and shutil.which("git"), "ReLunacy submodule or git missing")
class FixedRelunacy(unittest.TestCase):
    """The lint base: the pinned files with the proposed upstream fixes applied
    (to a copy; the submodule is never edited) have no error at all."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        for p in CLASSES.glob("*.fields"):
            shutil.copy(p, cls.tmp.name)
        subprocess.run(["git", "apply", "-p1", "--unsafe-paths", str(FIXES)],
                       cwd=cls.tmp.name, check=True, capture_output=True)
        table = fieldslint.read_class_table(str(ACIT_TABLE))
        cls.diags = {p.name: fieldslint.lint(F.load(str(p)), cls.tmp.name,
                                             table if p.name == "ACrackInTime.fields" else None)
                     for p in sorted(pathlib.Path(cls.tmp.name).glob("*.fields"))}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_no_errors(self):
        errors = [d.format() for ds in self.diags.values() for d in ds if d.severity == "error"]
        self.assertEqual(errors, [])

    def test_every_known_issue_is_fixed(self):
        found = {d.known_id() for ds in self.diags.values() for d in ds}
        self.assertEqual(found & fieldslint.read_known(str(KNOWN)), set())

    def test_acit_chains_complete(self):
        self.assertNotIn("undeclared-parent", {d.rule for d in self.diags["ACrackInTime.fields"]})


if __name__ == "__main__":
    unittest.main()
