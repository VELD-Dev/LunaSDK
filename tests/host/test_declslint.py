"""Host tests for tools/declslint (decls/ reader and lint) and the headers
headergen makes from decls/ (tools/headergen/declsgen.py)."""

import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "declslint"))
sys.path.insert(0, str(ROOT / "tools" / "headergen"))

import decls as D  # noqa: E402
import declsgen  # noqa: E402
import declslint  # noqa: E402
import headergen as H  # noqa: E402

CLASSES = ROOT / "external" / "relunacy" / "ReLunacy.Engine" / "Resources" / "Classes"
HAVE_FIELDS = (CLASSES / "ACrackInTime.fields").exists()

KNOWN = D.Known(enums={"Level": 4}, classes={"HeroSettings": (0x10, 4), "AphelionShipHeroSettings": (0x110, 4)},
                class_names={"Hero", "AphelionShipHero"})

# A fixture using every feature: free and class functions, unknown and alias,
# globals, an enum and structs (nested, pointer, array, padding).
FUNCTIONS = """\
game: acit
functions:
  - name: Class_SizeOf
    status: verified
    signature: "u32 (u32 classNumber)"
    hookable: true
    doc: "Size of a class."
    evidence: "test"
    aliases: [sub_3DF54C]
  - name: LiftOff
    class: AphelionShipHero
    status: named
    signature: "bool (AphelionShipHeroSettings* self, float height, CameraState* camera)"
    doc: "Takes off."
    evidence: "test"
  - name: sub_1234
    status: unknown
    signature: raw
    hookable: true
"""
GLOBALS = """\
game: acit
globals:
  - name: ClassTable_Sizes
    status: verified
    type: "u32[0x8BF]"
    doc: "Sizes."
    evidence: "test"
  - name: sub_EE5000
    status: unknown
    type: "Level*"
"""
TYPES = """\
game: acit
enums:
  - name: MenuState
    status: named
    size: 4
    flags: true
    entries: { Closed: 0, Open: 1 }
    doc: "Menu."
    evidence: "test"
structs:
  - name: CameraState
    status: named
    size: 0x20
    fields:
      - { offset: 0x0, type: float, name: fov }
      - { offset: 0x4, type: "CameraState*", name: next }
      - { offset: 0x8, type: Vec2, name: pos }
      - { offset: 0x10, type: "u16[3]", name: ids }
      - { offset: 0x18, type: s64, name: stamp }
    doc: "Camera."
    evidence: "test"
  - name: Vec2
    status: named
    size: 8
    fields:
      - { offset: 0, type: float, name: x }
      - { offset: 4, type: float, name: y }
    doc: "Pair."
    evidence: "test"
"""
SYMBOLS = """\
game: acit
symbols:
  - { name: Class_SizeOf, kind: function, opd: 0x10, code: 0x3DF54C, toc: 0x20, first_insn: 0x1, status: verified }
  - { name: "AphelionShipHero::LiftOff", kind: function, opd: 0x30, code: 0x40, toc: 0x20, status: named }
  - { name: sub_1234, kind: function, opd: 0x50, code: 0x1234, toc: 0x20, first_insn: 0x2, status: named }
  - { name: ClassTable_Sizes, kind: global, address: 0x100, status: verified }
  - { name: sub_EE5000, kind: global, address: 0xEE5000, status: named }
"""


def write_game(tmp: str, functions=FUNCTIONS, globals_=GLOBALS, types=TYPES) -> str:
    directory = os.path.join(tmp, "decls", "acit")
    os.makedirs(directory)
    for name, text in (("functions.yaml", functions), ("globals.yaml", globals_), ("types.yaml", types)):
        with open(os.path.join(directory, name), "w") as fh:
            fh.write(textwrap.dedent(text))
    return directory


def load(functions=FUNCTIONS, globals_=GLOBALS, types=TYPES, known=KNOWN):
    with tempfile.TemporaryDirectory() as tmp:
        d, issues = D.load(write_game(tmp, functions, globals_, types))
    return d, issues + D.check(d, known)


def rules(issues) -> list[str]:
    return sorted(i.rule for i in issues)


def cxx() -> str | None:
    return os.environ.get("CXX") or shutil.which("g++") or shutil.which("clang++")


class Parse(unittest.TestCase):
    def test_types(self):
        self.assertEqual(D.parse_type("u32"), D.TypeRef("u32"))
        self.assertEqual(D.parse_type("Moby **"), D.TypeRef("Moby", 2))
        self.assertEqual(D.parse_type("u32[0x8BF]"), D.TypeRef("u32", 0, 0x8BF))
        self.assertIsNone(D.parse_type("u32[]"))
        self.assertIsNone(D.parse_type("unsigned int"))

    def test_signatures(self):
        s = D.parse_signature("bool (u32 a, Hero* self)")
        self.assertEqual(s.ret, D.TypeRef("bool"))
        self.assertEqual([(p.type, p.name) for p in s.params], [(D.TypeRef("u32"), "a"), (D.TypeRef("Hero", 1), "self")])
        self.assertEqual(D.parse_signature("void ()").params, [])
        self.assertIsNone(D.parse_signature("u32 (u32)"))     # parameter names are required
        self.assertIsNone(D.parse_signature("u32"))


class Check(unittest.TestCase):
    def test_fixture_is_clean(self):
        d, issues = load()
        self.assertEqual(issues, [])
        self.assertEqual([f.symbol for f in d.functions], ["Class_SizeOf", "AphelionShipHero::LiftOff", "sub_1234"])
        self.assertEqual({s.name: s.align for s in d.structs}, {"CameraState": 8, "Vec2": 4})

    def test_status_rules(self):
        _, issues = load(functions="""\
            game: acit
            functions:
              - { name: A, status: named, signature: raw }
              - { name: B, status: verified, signature: "void ()", doc: "x" }
              - { name: C, status: unknown, signature: raw }
              - { name: sub_10, status: unknown, signature: "void ()" }
              - { name: sub_20, status: named, signature: "void ()", doc: x, evidence: y }
              - { name: D, status: maybe, signature: "void ()", colour: red }
            """)
        # D's invalid status counts as unknown, so its name and signature are reported too.
        self.assertEqual(rules(issues), ["doc", "evidence", "evidence", "name", "name", "name", "signature",
                                         "signature", "signature", "status", "unknown-key"])

    def test_types_and_signatures(self):
        _, issues = load(functions="""\
            game: acit
            functions:
              - { name: A, status: named, doc: x, evidence: y, signature: "Moby* (u32 a)" }
              - { name: B, status: named, doc: x, evidence: y, signature: "void (u32[4] a)" }
              - { name: C, status: named, doc: x, evidence: y, signature: "void (void a)" }
              - { name: D, status: named, doc: x, evidence: y, signature: "void (u32 a, u32 a)" }
              - { name: E, status: named, doc: x, evidence: y, signature: "Level (HeroSettings* h, void* p)" }
            """, globals_="""\
            game: acit
            globals:
              - { name: G, status: named, doc: x, evidence: y, type: bool }
            """)
        self.assertEqual(rules(issues), ["name", "type", "type", "type", "unknown-type"])

    def test_class_functions(self):
        _, issues = load(functions="""\
            game: acit
            functions:
              - { name: Jump, class: Hero, status: named, doc: x, evidence: y, signature: "void (HeroSettings* self)" }
              - { name: Jump, class: Nope, status: named, doc: x, evidence: y, signature: "void (HeroSettings* self)" }
              - { name: Run, class: Hero, status: named, doc: x, evidence: y, signature: "void (HeroSettings* hero)" }
              - { name: Hop, class: Hero, status: named, doc: x, evidence: y, signature: "void ()" }
              - { name: Hero, status: named, doc: x, evidence: y, signature: "void ()" }
            """)
        self.assertEqual(rules(issues), ["clash", "class", "self", "self"])

    def test_names(self):
        _, issues = load(functions="""\
            game: acit
            functions:
              - { name: X, status: named, doc: x, evidence: y, signature: "void ()", aliases: [sub_1] }
              - { name: X, status: named, doc: x, evidence: y, signature: "void ()", aliases: [old] }
              - { name: HeroSettings, status: named, doc: x, evidence: y, signature: "void ()" }
              - { name: class, status: named, doc: x, evidence: y, signature: "void ()" }
            """, globals_="""\
            game: acit
            globals:
              - { name: sub_1, status: unknown, type: u32 }
            """, types="""\
            game: acit
            enums:
              - { name: Level, status: named, size: 4, entries: { A: 1 }, doc: x, evidence: y }
              - { name: E, status: named, size: 1, entries: { A: 256 }, doc: x, evidence: y }
            """)
        self.assertEqual(rules(issues), ["alias", "clash", "clash", "duplicate", "duplicate", "enum-entry", "name"])

    def test_lua_names(self):
        d, issues = load(functions="""\
            game: acit
            functions:
              - { name: Lua_a, status: named, doc: x, evidence: y, signature: "void ()", lua: on_enter }
              - { name: Lua_b, status: named, doc: x, evidence: y, signature: "void ()", lua: ProcGen.spawn_moby }
              - { name: Lua_c, status: named, doc: x, evidence: y, signature: "void ()", lua: lua_vector..add }
              - { name: Lua_d, status: named, doc: x, evidence: y, signature: "void ()", lua: "not a name" }
              - { name: Lua_e, status: named, doc: x, evidence: y, signature: "s32 (void* L)", lua: a, glue: true }
              - { name: Lua_f, status: named, doc: x, evidence: y, signature: "s32 (void* L)", glue: true }
              - { name: Lua_g, status: named, doc: x, evidence: y, signature: "s32 (void* L)", lua: a, glue: 1 }
            """)
        self.assertEqual(rules(issues), ["lua", "lua", "syntax"])

    def test_struct_layout(self):
        _, issues = load(functions="game: acit", types="""\
            game: acit
            structs:
              - name: S
                status: named
                size: 0xA
                doc: x
                evidence: y
                fields:
                  - { offset: 0, type: u32, name: a }
                  - { offset: 2, type: u16, name: b }
                  - { offset: 6, type: u32, name: c }
                  - { offset: 8, type: u32, name: d }
                  - { offset: 0, type: u8, name: a }
              - { name: T, status: named, size: 4, doc: x, evidence: y, fields: [{ offset: 0, type: T, name: t }] }
            """)
        self.assertEqual(rules(issues), ["duplicate", "misaligned", "out-of-size", "overlap", "overlap", "size",
                                         "struct-cycle"])


class Skeletons(unittest.TestCase):
    def test_parse_and_lint(self):
        known = D.Known(enums={}, classes={}, class_names=set(), class_numbers={0x10})
        types = TYPES + textwrap.dedent("""\
            classes:
              - { number: 0x11, status: unknown, parent: 0x10, size: 0x20 }
              - { number: 0x12, status: unknown, parent: 0x11, size: 0x30 }
              - { number: 0x13, status: unknown, size: 0x8 }
            """)
        d, issues = load(types=types, known=known)
        issues = [i for i in issues if i.rule not in ("unknown-type",)]
        self.assertEqual([i for i in issues if "class" in i.where], [])
        self.assertEqual([(k.number, k.name, k.parent) for k in d.classes],
                         [(0x11, "Class_0x11", 0x10), (0x12, "Class_0x12", 0x11), (0x13, "Class_0x13", None)])

    def test_errors(self):
        known = D.Known(enums={}, classes={}, class_names=set(), class_numbers={0x10})
        types = TYPES + textwrap.dedent("""\
            classes:
              - { number: 0x10, status: unknown, size: 0x20 }
              - { number: 0x14, status: unknown, parent: 0x99, size: 0x20 }
              - { number: 0x14, status: unknown, size: 0x20 }
              - { number: 0x15, status: named, size: 0 }
            """)
        _, issues = load(types=types, known=known)
        got = sorted((i.where.split(": ")[-1], i.rule) for i in issues if "class" in i.where)
        self.assertEqual(got, [("class 0x10", "clash"), ("class 0x14", "duplicate"), ("class 0x14", "parent"),
                               ("class 0x15", "doc"), ("class 0x15", "evidence"), ("class 0x15", "name"),
                               ("class 0x15", "size")])


class SlotFunctions(unittest.TestCase):
    def test_lint(self):
        known = D.Known(enums={}, classes={}, class_names=set(), class_numbers={0x10, 0x11})
        types = TYPES + textwrap.dedent("""\
            vtables:
              - { class: 0x10, status: named, slots: 7, names: { 6: Update }, evidence: "test" }
              - { class: 0x99, status: unknown, slots: 2 }
              - { class: 0x11, status: unknown, slots: 2, names: { 5: Bad } }
            """)
        functions = FUNCTIONS + "".join(f"  - {{ name: {n}, status: unknown, signature: raw, {rest} }}\n" for n, rest in (
            ("sub_10", "slot: 6, classes: [0x10]"), ("sub_20", "slot: 7, classes: [0x10]"),
            ("sub_30", "slot: 1, classes: [0x12]"), ("sub_40", "slot: 1")))
        d, issues = load(functions=functions, types=types, known=known)
        self.assertEqual(d.vtables[0].names, {6: "Update"})
        self.assertEqual((d.functions[-4].slot, d.functions[-4].classes), (6, [0x10]))
        got = sorted((i.where.split(": ")[-1], i.rule) for i in issues if i.rule == "slot")
        self.assertEqual(got, [("sub_20", "slot"), ("sub_30", "slot"), ("sub_40", "slot"),
                               ("vtable 0x11", "slot"), ("vtable 0x99", "slot")])


class SlotSignatures(unittest.TestCase):
    def test_lint(self):
        known = D.Known(enums={}, classes={"BaseSettings": (8, 4)}, class_names={"Base"}, class_numbers={0x10})
        types = TYPES + textwrap.dedent("""\
            vtables:
              - class: 0x10
                status: named
                slots: 9
                names: { 6: Update, 7: Hit, 8: Bad }
                signatures:
                  6: "void (BaseSettings* self)"
                  7: "bool (BaseSettings* self, float damage)"
                  5: "void (BaseSettings* self)"
                  8: "void (float damage)"
                evidence: "test"
            """)
        d, issues = load(types=types, known=known)
        v = d.vtables[0]
        self.assertEqual(sorted(v.signatures), [6, 7])
        self.assertEqual(v.signatures[7].params[1].name, "damage")
        self.assertEqual(sorted(i.rule for i in issues if "vtable" in i.where), ["self", "slot"])


class Symbols(unittest.TestCase):
    def check(self, symbols: str):
        with tempfile.TemporaryDirectory() as tmp:
            d, issues = D.load(write_game(tmp))
            path = os.path.join(tmp, "v.yaml")
            with open(path, "w") as fh:
                fh.write(textwrap.dedent(symbols))
            found, verified = D.check_symbols(d, path, "v.yaml")
            return d, issues + found, verified

    def test_fixture_symbols(self):
        d, issues, verified = self.check(SYMBOLS)
        self.assertEqual(issues, [])
        self.assertEqual(verified, {"Class_SizeOf", "ClassTable_Sizes"})
        self.assertEqual(D.check_verified(d, verified), [])
        self.assertEqual(rules(D.check_verified(d, {"Class_SizeOf"})), ["verified"])

    def test_callable_and_hookable(self):
        _, issues, _ = self.check("""\
            symbols:
              - { name: Class_SizeOf, kind: function, opd: 0x10, code: 0x3DF54C, toc: 0x20 }
              - { name: "AphelionShipHero::LiftOff", kind: function, opd: 0x30, code: 0x40 }
              - { name: sub_1234, kind: function, opd: 0x50, code: 0x1235, toc: 0x20, first_insn: 0x2 }
              - { name: ClassTable_Sizes, kind: function }
            """)
        # first_insn (hookable), toc (to call it), code vs sub_ name, wrong kind, missing global.
        self.assertEqual(rules(issues), ["missing-symbol", "symbol-field", "symbol-field", "symbol-kind",
                                         "unknown-name"])


class Generate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        d, issues = D.load(write_game(self.tmp))
        self.assertEqual(issues, [])
        self.d = d

    def generator(self, known=KNOWN):
        return declsgen.DeclsGenerator(self.d, known, "ACIT", "Test game")

    def test_descriptors(self):
        out = self.generator().generate()
        f = out["functions.h"]
        self.assertIn("namespace AphelionShipHero {", f)
        self.assertIn("struct LUNA_NAMED LiftOff {", f)
        self.assertIn('kName = "AphelionShipHero::LiftOff"', f)
        self.assertIn("kClass = ClassNumber::AphelionShipHero", f)
        self.assertIn("using Signature = bool(Luna::Ptr32<AphelionShipHeroSettings> self, float height, "
                      "Luna::Ptr32<CameraState> camera);", f)
        self.assertIn("Callable, not hookable.", f)
        self.assertNotIn("sub_1234", f)
        u = out["unsafe.h"]
        self.assertIn("using Signature = Luna::RawSignature;", u)
        self.assertIn("using Type = Luna::Ptr32<::Luna::Games::ACIT::Level>;", u)
        self.assertIn('using sub_3DF54C [[deprecated("promoted: use Functions::Class_SizeOf")]] = '
                      "::Luna::Games::ACIT::Functions::Class_SizeOf;", u)
        t = out["types.h"]
        self.assertLess(t.index("struct Vec2 {"), t.index("struct CameraState {"))   # by-value dependency first
        self.assertIn("std::uint8_t _pad_0x16[0x2];", t)
        self.assertIn("std::uint16_t ids[0x3];", t)
        self.assertIn("LUNA_FLAGS(MenuState)", t)

    def lua_native(self, name: str, lua: str, sig: str, status: str = "named", glue: bool = False):
        self.d.functions.append(D.Function(name, None, status, D.parse_signature(sig), False, "", "Test.",
                                           [], lua=lua, glue=glue))

    def test_lua_wrappers(self):
        self.d.structs += [D.Struct("moby_handle", "named", 4, [], "", "Test."),
                           D.Struct("pod_handle", "named", 8, [], "", "Test."),
                           D.Struct("lua_vector", "named", 0xC, [], "", "Test."),
                           D.Struct("odd", "named", 0x6, [], "", "Test.")]
        self.lua_native("Lua_get_hero", "get_hero", "moby_handle ()")
        self.lua_native("Lua_glue_get_hero", "get_hero", "s32 (void* L)", glue=True)
        self.lua_native("Lua_hide_1", "hide", "void (moby_handle arg1)", status="verified")
        self.lua_native("Lua_hide_2", "hide", "void (pod_handle arg1)")
        self.lua_native("Lua_say_1", "say", "void (char* arg1)")
        self.lua_native("Lua_say_2", "say", "void (char* arg1)")
        self.lua_native("Lua_delete_1", "delete", "void (moby_handle arg1)")
        self.lua_native("Lua_push", "push", "void (lua_vector arg1)")
        self.lua_native("Lua_poke", "poke", "void (odd arg1)")
        self.lua_native("Lua_len", "lua_vector.len", "float (lua_vector* self)")
        self.lua_native("Lua_vadd", "lua_vector..add", "void (lua_vector* self)")
        self.lua_native("Lua_ui_open", "Ui.Menu.open", "bool (s32 id)")
        lua = self.generator().generate()["lua.h"]
        self.assertIn("LUNA_NAMED inline ::Luna::Games::ACIT::moby_handle get_hero() {\n"
                      "    return ::Luna::Call<::Luna::Games::ACIT::Functions::Lua_get_hero>();", lua)
        self.assertNotIn("Lua_glue_get_hero", lua)                     # glues stay in functions.h
        self.assertIn("\ninline void hide(::Luna::Games::ACIT::moby_handle arg1) {", lua)   # verified: no warning
        self.assertIn("LUNA_NAMED inline void hide(::Luna::Games::ACIT::pod_handle arg1) {", lua)
        self.assertIn("namespace lua_vector {\n\n/// Calls Functions::Lua_len.", lua)
        self.assertIn("inline float len(Luna::Ptr32<::Luna::Games::ACIT::lua_vector> self)", lua)
        self.assertIn("namespace Ui {\n\nnamespace Menu {\n\n", lua)
        self.assertIn("inline bool open(std::int32_t id)", lua)
        for skipped in ["say (Lua_say_1): same parameters as Lua_say_2",
                        "say (Lua_say_2): same parameters as Lua_say_1",
                        "delete (Lua_delete_1): 'delete' is a C++ keyword",
                        "poke (Lua_poke): takes odd (0x6 bytes) by value",
                        "lua_vector..add (Lua_vadd): not a C++ name"]:
            self.assertIn(f"//   {skipped}", lua)
        self.assertNotIn(" say(", lua)
        self.assertIn("LUNA_NAMED inline void push(::Luna::Games::ACIT::lua_vector arg1) {", lua)   # 12 bytes: as itself
        self.assertEqual(lua.count("inline "), 6)

    def test_invalid_decls_raise(self):
        self.d.functions[0].signature = D.parse_signature("Nope (u32 a)")
        with self.assertRaises(D.DeclsError):
            self.generator()

    @unittest.skipUnless(HAVE_FIELDS and cxx(), "needs the .fields and a host C++ compiler")
    def test_compiles(self):
        gen = H.class_generator("acit")
        gen.functions = self.d.functions                     # members from this test's decls
        gen.global_names = {g.name for g in self.d.globals}
        classes = gen.generate()
        out = self.generator(H.known_from(gen)).generate()
        inc = os.path.join(self.tmp, "include", "luna", "games", "acit")
        os.makedirs(inc)
        out["classes.h"] = classes
        out["members.h"] = gen.members_h()
        for name, text in out.items():
            with open(os.path.join(inc, name), "w") as fh:
                fh.write(text)
        src = os.path.join(self.tmp, "use.cpp")
        with open(src, "w") as fh:
            fh.write(textwrap.dedent("""\
                #include <luna/games/acit/unsafe.h>
                #include <type_traits>
                namespace F = Luna::Games::ACIT::Functions;
                namespace U = Luna::Unsafe::Games::ACIT;
                static_assert(F::Class_SizeOf::kHookable, "hookable");
                static_assert(std::is_same<F::Class_SizeOf::Signature, std::uint32_t(std::uint32_t)>::value, "sig");
                #ifdef USE_NAMED
                static_assert(!F::AphelionShipHero::LiftOff::kHookable, "callable only");
                #endif
                static_assert(std::is_same<U::Functions::sub_1234::Signature, Luna::RawSignature>::value, "raw");
                static_assert(sizeof(Luna::Games::ACIT::CameraState) == 0x20, "size");
                static_assert(sizeof(Luna::Games::ACIT::Globals::ClassTable_Sizes::Type) == 0x8BF * 4, "global");
                int main() { return 0; }
                """))
        base = [cxx(), "-std=c++17", "-fsyntax-only", "-Wall", "-Wextra", "-Werror",
                "-I", os.path.join(self.tmp, "include"), "-I", str(ROOT / "sdk" / "include"), src]
        ok = subprocess.run(base, capture_output=True, text=True)
        self.assertEqual(ok.returncode, 0, ok.stderr)
        ok = subprocess.run(base + ["-DUSE_NAMED", "-DLUNA_ALLOW_NAMED"], capture_output=True, text=True)
        self.assertEqual(ok.returncode, 0, ok.stderr)
        warned = subprocess.run(base + ["-DUSE_NAMED"], capture_output=True, text=True)
        self.assertNotEqual(warned.returncode, 0)
        self.assertIn("named: not verified in game", warned.stderr)


@unittest.skipUnless(HAVE_FIELDS, "external/relunacy is not checked out")
class Repository(unittest.TestCase):
    def test_acit_decls_lint_clean(self):
        self.assertEqual([str(i) for i in declslint.lint_game("acit")], [])

    def test_committed_headers_are_current(self):
        for name, text in H.generate_game("acit").items():
            committed = ROOT / "sdk" / "include" / "luna" / "games" / "acit" / name
            self.assertEqual(committed.read_text(), text, f"{name}: run tools/headergen/headergen.py")


if __name__ == "__main__":
    unittest.main()
