"""Host tests for tools/headergen (names, layout, and the committed ACIT header)."""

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
sys.path.insert(0, str(ROOT / "tools" / "headergen"))

import fields as F  # noqa: E402
import headergen as H  # noqa: E402
import decls as D  # noqa: E402

CLASSES = ROOT / "external" / "relunacy" / "ReLunacy.Engine" / "Resources" / "Classes"
HEADER = """\
# Test file.
#   types: u8 u16 u32 s32 float bool bool32 text sound effect  ref  Moby Path Volume Clue Controller Scent Area Pod
#          ref list  Volume list  Controller list ...  a pointer to a list of references, read-only
#          component(size)  or the name of an enum declared below
#   enum Name : u32 { Entry = 1; }

"""


def generator(body: str) -> H.Generator:
    ff = F.parse(HEADER + textwrap.dedent(body), "test.fields")
    return H.Generator(ff, "Test", "Test game", "test.fields")


def cxx() -> str | None:
    return os.environ.get("CXX") or shutil.which("g++") or shutil.which("clang++")


class Names(unittest.TestCase):
    def test_type_names(self):
        self.assertEqual(H.type_name("swamp flyer / wasp"), "SwampFlyerWasp")
        self.assertEqual(H.type_name("zf_gear_hazard"), "ZfGearHazard")
        self.assertEqual(H.type_name("NPCBase"), "NPCBase")
        self.assertEqual(H.type_name("3d thing"), "C3dThing")

    def test_field_names(self):
        self.assertEqual(H.field_name("Far draw distance"), "farDrawDistance")
        self.assertEqual(H.field_name("NPC id"), "npcId")
        self.assertEqual(H.field_name("Prompt 3D distance"), "prompt3DDistance")
        self.assertEqual(H.field_name("Delete"), "delete_")
        self.assertEqual(H.field_name("base"), "base_")
        self.assertEqual(H.field_name("2nd timer"), "f2ndTimer")
        self.assertEqual(H.field_name("?"), "")

    def test_entry_names(self):
        self.assertEqual(H.entry_name("Great Clock A"), "Great_Clock_A")
        self.assertEqual(H.entry_name("1st"), "E1st")

    def test_struct_names(self):
        g = generator("""\
            class 0x10 Door
            {
            }
            class 0x11
            {
            }
            class 0x12 door
            {
            }
            """)
        self.assertEqual(g.struct_names, {0x10: "DoorSettings", 0x11: "Class_0x11Settings",
                                          0x12: "Door_0x12Settings"})


    def test_name_overrides(self):
        body = """\
            class 0x10 camarggravtube
            {
            }
            class 0x11 Vorselon's ship
            {
            }
            """
        ff = F.parse(HEADER + textwrap.dedent(body), "test.fields")
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "names.csv"
            path.write_text("# comment\nnumber,name\n0x10,CamArgGravTube\n0x11,VorselonsShip\n")
            names = H.load_names(str(path), ff)
            g = H.Generator(ff, "Test", "t", "s", names)
            self.assertEqual(g.struct_names, {0x10: "CamArgGravTubeSettings", 0x11: "VorselonsShipSettings"})
            self.assertIn("    CamArgGravTube = 0x10,", g.generate())
            for bad, why in (("0x10,CamArgGravTubes", "does not spell"), ("0x12,Thing", "not a named class"),
                             ("0x10,Cam-Arg", "not a valid identifier"), ("0x10", "expected")):
                path.write_text(bad + "\n")
                with self.assertRaisesRegex(ValueError, why):
                    H.load_names(str(path), ff)

    @unittest.skipUnless((CLASSES / "ACrackInTime.fields").exists(), "external/relunacy not checked out")
    def test_acit_names_file(self):
        ff = F.load(str(CLASSES / "ACrackInTime.fields"))
        names = H.load_names(str(ROOT / "tools" / "headergen" / "names" / "acit.csv"), ff)
        self.assertEqual(names[0x2E2], "CamArgGravTube")


class Layout(unittest.TestCase):
    def test_parent_padding_and_types(self):
        g = generator("""\
            class 0x10 Base
            {
                [0x4, u32, runtime] Class number
            }
            class 0x11 Child : 0x10
            {
                [0x10, float] Speed
                [0x14, Volume] Zone
                [0x18, bool] Visible
                [0x19, bool] Visible
            }
            """)
        child = g.layout(0x11)
        self.assertEqual(child.parent, "BaseSettings")
        self.assertEqual(child.parent_size, 8)
        self.assertEqual([(m.offset, m.cpp_type, m.name) for m in child.members], [
            (0x10, "float", "speed"),
            (0x14, "Luna::Handle<Luna::Ref::Volume>", "zone"),
            (0x18, "std::uint8_t", "visible"),
            (0x19, "std::uint8_t", "visible_0x19")])
        self.assertEqual(g.layout(0x10).members[0].cpp_type, "Luna::ReadOnly<std::uint32_t>")
        text = g.generate()
        self.assertIn("struct ChildSettings : BaseSettings {\n", text)
        self.assertIn("    using Parent = BaseSettings;\n\n    std::uint8_t _pad_0x8[0x8];\n", text)
        self.assertNotIn(" base;", text)
        # Tail padding is explicit, so that no child can reuse it.
        self.assertIn("    std::uint8_t _pad_0x1A[0x2];  // explicit tail padding\n", text)
        self.assertIn('static_assert(sizeof(ChildSettings) == 0x1C, "ChildSettings size");', text)
        self.assertIn("static_assert(offsetof(ChildSettings, zone) == 0x14", text)

    def test_omissions(self):
        g = generator("""\
            class 0x10 Base
            {
                [0x4, u32] A
                [0x8, u16] B
            }
            class 0x11 Child : 0x10
            {
                [0x8, float] Retyped
                [0xE, u32] Misaligned
                [0x10, u32] C
                [0x12, u16] Overlap
            }
            """)
        lay = g.layout(0x11)
        self.assertEqual([m.name for m in lay.members], ["c"])
        reasons = {o.field.name: o.reason for o in lay.omitted}
        self.assertIn("parent's bytes", reasons["Retyped"])
        self.assertIn("misaligned", reasons["Misaligned"])
        self.assertIn("overlaps", reasons["Overlap"])

    def test_component(self):
        g = generator("""\
            class 0x10 Thing
            {
                [0x10, component(0x10)] Prompt
                [0x14, text] Prompt text
                [0x18, u8] Prompt shown
                [0x28, component(0x6)] Raw
                [0x2C, u32] Crossing
            }
            """)
        lay = g.layout(0x10)
        self.assertEqual([(m.offset, m.cpp_type) for m in lay.members],
                         [(0x10, "Component_0x10"), (0x28, "std::uint8_t[0x6]")])
        (cpp, size, ms, omitted), = lay.components   # the raw one has no struct
        self.assertEqual((cpp, size), ("Component_0x10", 0x10))
        self.assertEqual([(m.offset, m.name) for m in ms], [(0x4, "promptText"), (0x8, "promptShown")])
        self.assertEqual(omitted, [])
        self.assertEqual([(o.field.name, o.reason[:7]) for o in lay.omitted], [("Crossing", "crosses")])
        self.assertEqual(lay.size, 0x30)

    def test_classinfo(self):
        g = generator("""\
            class 0x10 Thing
            {
                [0x10, component(0x10)] Prompt
                [0x14, text] Prompt text
                [0x18, u8] Prompt shown
                [0x28, component(0x6)] Raw
            }
            class 0x11 Child : 0x10
            {
                [0x30, float] Speed
                [0x34, u32] Target
            }
            """)
        self.assertEqual(H.reflect_fields(g.layout(0x10)), [
            (0x14, 4, "Id", "prompt.promptText", "text"),
            (0x18, 1, "U8", "prompt.promptShown", "u8"),
            (0x28, 6, "Bytes", "raw", "component(0x6)")])
        self.assertEqual([f[3] for f in H.reflect_fields(g.layout(0x11))], ["speed", "target"])   # own fields only
        text = H.classinfo_h(g, "test")
        self.assertIn('{0x14, 0x4, K::Id, "prompt.promptText", "text"},', text)
        self.assertIn('{0x10, ::Luna::Reflect::kNoClass, 0x30, "Thing", 0, 3},', text)
        self.assertIn('{0x11, 0x10, 0x38, "Child", 3, 2},', text)

    def test_undeclared_parent_and_empty(self):
        g = generator("""\
            class 0x11 Orphan : 0x99
            {
                [0x8, u32] A
            }
            class 0x12 Empty
            {
            }
            """)
        self.assertIn("not in the .fields", g.layout(0x11).note)
        self.assertIsNone(g.layout(0x11).parent)
        self.assertEqual(g.layout(0x12).size, 1)

    def test_enum(self):
        text = generator("""\
            flags Mask : u8
            {
                A = 1;
                B = 2;
            }
            class 0x10 Thing
            {
                [0x4, Mask] Mask
            }
            """).generate()
        self.assertIn("enum class Mask : std::uint8_t {\n    A = 0x1,\n    B = 0x2,\n};\nLUNA_FLAGS(Mask)", text)
        self.assertIn("    Mask mask;", text)

    @unittest.skipUnless(cxx(), "no C++ compiler")
    def test_compiles(self):
        text = generator("""\
            flags Mask : u8
            {
                A = 1;
                B = 2;
            }
            class 0x10 Base
            {
                [0x4, u32, runtime] Class number
                [0x8, Mask] Mask
            }
            class 0x11 Child : 0x10
            {
                [0x10, component(0x8)] Prompt
                [0x10, text] Prompt text
                [0x14, float] Prompt range
                [0x18, Volume list] Zones
                [0x1C, ptr u32] Data
                [0x20, bool32] On
            }
            """).generate()
        with tempfile.TemporaryDirectory() as tmp:
            inc = pathlib.Path(tmp) / "luna" / "games" / "test"
            inc.mkdir(parents=True)
            (inc / "classes.h").write_text(text)
            src = pathlib.Path(tmp) / "t.cpp"
            src.write_text("#include <luna/games/test/classes.h>\n"
                           "static_assert(sizeof(Luna::Games::Test::ChildSettings) == 0x24, \"size\");\n")
            r = subprocess.run([cxx(), "-std=c++17", "-fsyntax-only", "-Wall", "-Wextra", "-Werror",
                                "-I", str(ROOT / "sdk" / "include"), "-I", tmp, str(src)],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)


class Members(unittest.TestCase):
    """Member functions: named vtable slots with a signature (virtual, with
    Impl and Super), and functions declared with a class."""

    def make(self, functions=(), globals_=("ClassTable_Vtables",)):
        ff = F.parse(HEADER + textwrap.dedent("""\
            class 0x10 Base
            {
                [0x4, u32] Number
            }
            class 0x11 Mid : 0x10
            {
                [0x8, float] Speed
            }
            class 0x12 Leaf : 0x11
            {
                [0xC, u32] Hits
            }
            """), "test.fields")
        vt = D.Vtable(0x10, "named", 8, {6: "Update", 7: "Hit"}, "", "test",
                      {6: D.parse_signature("void (BaseSettings* self)"),
                       7: D.parse_signature("bool (BaseSettings* self, float damage, MidSettings* by)")})
        gl = [D.Global(n, "named", D.parse_type("u32[0x20]"), "", "") for n in globals_]
        return H.Generator(ff, "Test", "Test game", "test.fields", vtables=[vt], functions=list(functions),
                           globals_=gl)

    def fn(self, cls, name, sig, status="named"):
        return D.Function(name, cls, status, D.parse_signature(sig), False, "Doc.", "Test.", [])

    def test_virtual_impl_super(self):
        g = self.make()
        text = g.generate()
        base = text[text.index("struct BaseSettings"):text.index("struct MidSettings")]
        self.assertIn("    LUNA_NAMED void Update();", base)
        self.assertIn("    LUNA_NAMED bool Hit(float damage, Luna::Ptr32<MidSettings> by);", base)
        self.assertIn("    struct Impl {", base)
        self.assertNotIn("Super", base.split("struct Impl")[1])          # no parent with an Impl
        leaf = text[text.index("struct LeafSettings"):]
        self.assertIn("static void Update(Luna::Ptr32<LeafSettings> self);", leaf)
        self.assertIn("static void Update(LeafSettings* self);", leaf)
        self.assertIn("using Super = MidSettings::Impl;", leaf)
        self.assertNotIn("void Update();", leaf)                          # inherited, not redeclared
        m = g.members_h()
        self.assertIn("inline void BaseSettings::Update() {", m)
        self.assertIn("SlotCall<bool(Luna::Ptr32<BaseSettings>, float, Luna::Ptr32<MidSettings>)>::at("
                      "::Luna::detail::read_word(self.address()), 7, self, damage, by);", m)
        self.assertIn("SlotCall<void(Luna::Ptr32<LeafSettings>)>::at(detail::class_vtable(0x12), 6, self);", m)
        self.assertEqual(m.count("inline void LeafSettings::Impl::Update("), 2)

    def test_no_impl_without_class_table(self):
        g = self.make(globals_=())
        text = g.generate()
        self.assertIn("void Update();", text)
        self.assertNotIn("struct Impl", text)
        self.assertNotIn("class_vtable", g.members_h())

    def test_class_functions(self):
        g = self.make([self.fn("Mid", "Boost", "float (MidSettings* self, u32 times)", "verified"),
                       self.fn("Mid", "Grab", "void (void* self)"),
                       self.fn("Mid", "Aim", "void (MidSettings* self, CameraState* cam)"),
                       self.fn("Mid", "Speed2", "void (MidSettings* self)", "unknown")])
        text = g.generate()
        mid = text[text.index("struct MidSettings"):text.index("struct LeafSettings")]
        self.assertIn("    float Boost(std::uint32_t times);", mid)        # verified: no LUNA_NAMED
        self.assertIn("// Grab: not a member: takes void* as self (call Functions::Mid::Grab).", mid)
        self.assertIn("// Aim: not a member: its signature uses a type classes.h cannot name", mid)
        self.assertNotIn("Speed2", mid)
        self.assertIn("return ::Luna::Call<Functions::Mid::Boost>(::Luna::AddressOf(*this), times);",
                      g.members_h())

    def test_name_clash(self):
        g = self.make()
        g.vtables[0x10].names[6] = "number"
        with self.assertRaises(ValueError):
            g.generate()


class Skeletons(unittest.TestCase):
    """Classes missing from the .fields come from decls/ as opaque skeletons,
    and .fields classes can inherit from them."""

    def make(self):
        ff = F.parse(HEADER + textwrap.dedent("""\
            class 0x10 Base
            {
                [0x4, u32] Number
            }
            class 0x12 Leaf : 0x11
            {
                [0x20, float] Speed
            }
            """), "test.fields")
        skel = [D.Skeleton(0x11, "Class_0x11", "unknown", 0x10, 0x1A, "", "")]
        return H.Generator(ff, "Test", "Test game", "test.fields", skeletons=skel)

    def test_layout(self):
        g = self.make()
        text = g.generate()
        self.assertIn("struct Class_0x11Settings : BaseSettings {", text)
        self.assertIn("    std::uint8_t unk[0x12];\n", text)          # 0x8 .. 0x1A
        self.assertIn('static_assert(sizeof(Class_0x11Settings) == 0x1C, "Class_0x11Settings size");', text)
        self.assertIn("struct LeafSettings : Class_0x11Settings {", text)
        self.assertIn("    Class_0x11 = 0x11,", text)
        self.assertEqual(g.layout(0x12).omitted, [])
        self.assertEqual(H.known_from(g).class_numbers, {0x10, 0x12})

    @unittest.skipUnless(cxx(), "no C++ compiler")
    def test_compiles(self):
        text = self.make().generate()
        with tempfile.TemporaryDirectory() as tmp:
            inc = pathlib.Path(tmp) / "luna" / "games" / "test"
            inc.mkdir(parents=True)
            (inc / "classes.h").write_text(text)
            src = pathlib.Path(tmp) / "t.cpp"
            src.write_text("#include <luna/games/test/classes.h>\n"
                           "using namespace Luna::Games::Test;\n"
                           "static_assert(sizeof(LeafSettings) == 0x24, \"size\");\n"
                           "static_assert(std::is_convertible<Luna::Ptr32<LeafSettings>, "
                           "Luna::Ptr32<BaseSettings>>::value, \"to base\");\n")
            r = subprocess.run([cxx(), "-std=c++17", "-fsyntax-only", "-Wall", "-Wextra", "-Werror",
                                "-I", str(ROOT / "sdk" / "include"), "-I", tmp, str(src)],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)


@unittest.skipUnless((CLASSES / "ACrackInTime.fields").exists(), "external/relunacy not checked out")
class PinnedAcit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ff = F.load(str(CLASSES / "ACrackInTime.fields"))
        cls.g = H.Generator(cls.ff, "ACIT", "t", "s")
        cls.g.generate()

    def test_every_class_has_a_struct(self):
        self.assertEqual(set(self.g.layouts), set(self.ff.classes))

    def test_omissions_are_the_lint_findings(self):
        # parent-retype 0x198, 0x553, 0x6B2; misaligned 0x24C; parent-repeat 0x35E (see
        # tools/fieldslint/known-issues.txt; fixed on ReLunacy's dev branch).
        omitted = sorted((lay.cls.number, o.field.offset) for lay in self.g.layouts.values()
                         for o in lay.omitted + [o for *_, om in lay.components for o in om])
        self.assertEqual(omitted, [(0x198, 0xD24), (0x24C, 0x54A), (0x35E, 0xC), (0x553, 0x11C),
                                   (0x6B2, 0xD24)])

    def test_committed_header_is_current(self):
        committed = ROOT / "sdk" / "include" / "luna" / "games" / "acit" / "classes.h"
        self.assertEqual(committed.read_text(), H.generate_game("acit")["classes.h"],
                         "run tools/headergen/headergen.py and commit the result")


if __name__ == "__main__":
    unittest.main()
