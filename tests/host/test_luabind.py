"""Host tests for tools/symbols/luabind.py on a hand-assembled image.

The image holds stub tolua++ functions, two glues shaped like the game's
(a usertype argument with a struct result through r3; a number argument with a
boolean result), one overload pair, a glue whose two usertype arguments share
one error block, one with a ninth argument on the stack, a constructor
(allocation, then the constructor on the new object), and a registration
function. Each function has an .opd descriptor, as in the EBOOT."""

import pathlib
import sys
import unittest

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "symbols"))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import luabind as LB  # noqa: E402
from ppcasm import addi, assemble, b, beq, bl, blr, bne, cmpdi, li, lwz, mflr, mr, std, stdu  # noqa: E402

CODE, DATA, TOC = 0x10000, 0x40000, 0x48000


class Image:
    """Lays out code, descriptors, strings and the TOC."""

    def __init__(self):
        self.data = bytearray(0x10000)
        self.cursor = 0x100
        self.functions: list[tuple[str, list]] = []
        self.toc_slots: dict[int, int] = {}

    def string(self, s: str) -> int:
        a = DATA + self.cursor
        self.data[self.cursor:self.cursor + len(s) + 1] = s.encode() + b"\0"
        self.cursor = (self.cursor + len(s) + 4) & ~3
        return a

    def toc_word(self, off: int, value: int) -> None:
        o = TOC - DATA + off
        self.data[o:o + 4] = value.to_bytes(4, "big")

    def build(self, functions: list[tuple[str, list]]):
        """functions: (name, items); items may use the callables below, which
        see every function's address."""
        sizes = {}
        for name, items in functions:
            sizes[name] = 4 * sum(1 for it in items if not isinstance(it, str))
        addr, where = CODE, {}
        for name, _ in functions:
            where[name] = addr
            addr += sizes[name] + 0x20
        code = bytearray(addr - CODE)
        opd = {}
        for k, (name, items) in enumerate(functions):
            items = [it(where) if getattr(it, "needs_addresses", False) else it for it in items]
            words, _ = assemble(where[name], items)
            o = where[name] - CODE
            code[o:o + len(words)] = words
            d = 0x8000 + 8 * k
            self.data[d:d + 8] = where[name].to_bytes(4, "big") + TOC.to_bytes(4, "big")
            opd[name] = DATA + d
        return LB.Image([(CODE, bytes(code), True), (DATA, bytes(self.data), False)], TOC), where, opd


def at(fn):
    """An instruction that needs the function addresses: fn(where) -> insn."""
    def wrap(where):
        return fn(where)
    wrap.needs_addresses = True
    return wrap


def hi(v): return (v + 0x8000) >> 16
def lo(v): return v - (hi(v) << 16)


def lis_addi(r, v):
    from ppcasm import _d
    return [lambda a, l: _d(15, r, 0, hi(v)), addi(r, r, lo(v))]


def make():
    im = Image()
    s_name = im.string("get_cam_pos")
    s_far = im.string("is_far")
    s_moby = im.string("moby_handle")
    s_vec = im.string("lua_vector")
    s_err = im.string("Invalid moby_handle parameter.")
    s_pair = im.string("pair")
    s_many = im.string("many")
    s_new = im.string("make_thing")
    s_thing = im.string("thing")
    im.toc_word(-0x10, s_err)                   # lwz r4,-0x10(r2) -> the message
    stub = [blr()]
    funcs = [(n, list(stub)) for n in LB.API] + [("native_cam", list(stub)), ("native_far", list(stub)),
                                                  ("native_far2", list(stub)), ("native_pair", list(stub)),
                                                  ("native_many", list(stub)), ("alloc", list(stub)),
                                                  ("thing_ctor", list(stub))]
    glue_cam = [
        mflr(0), stdu(1, -160, 1), mr(31, 3),
        li(4, 1), li(5, 0), at(lambda w: bl(w["tolua_tousertype"])),
        mr(4, 3), cmpdi(4, 0), bne("ok"),
        lwz(4, -0x10, 2), mr(3, 31), li(5, 0), at(lambda w: bl(w["tolua_error"])), li(3, 0), b("out"),
        "ok", lwz(4, 0, 4), addi(3, 1, 112), at(lambda w: bl(w["native_cam"])),
        addi(4, 1, 112), li(5, 12), mr(3, 31), at(lambda w: bl(w["tolua_copy"])),
        mr(4, 3), *lis_addi(5, s_vec), mr(3, 31), at(lambda w: bl(w["tolua_pushusertype_and_takeownership"])),
        li(3, 1), "out", addi(1, 1, 160), blr()]
    glue_far = [
        mflr(0), stdu(1, -128, 1), mr(31, 3),
        li(4, 1), at(lambda w: bl(w["tolua_tonumber"])),
        at(lambda w: bl(w["native_far"])),
        mr(4, 3), mr(3, 31), at(lambda w: bl(w["tolua_pushboolean"])),
        li(3, 1), addi(1, 1, 128), blr()]
    # Overload 2 of is_far: checks argument 1 is a moby_handle, else falls back.
    glue_far2 = [
        mflr(0), stdu(1, -128, 1), mr(31, 3),
        li(4, 1), *lis_addi(5, s_moby), li(6, 0), at(lambda w: bl(w["tolua_isusertype"])),
        cmpdi(3, 0), bne("mine"),
        mr(3, 31), at(lambda w: bl(w["glue_far"])), b("out"),
        "mine", mr(3, 31), li(4, 1), li(5, 0), at(lambda w: bl(w["tolua_tousertype"])),
        lwz(3, 0, 3), at(lambda w: bl(w["native_far2"])),
        mr(4, 3), mr(3, 31), at(lambda w: bl(w["tolua_pushboolean"])),
        li(3, 1), "out", addi(1, 1, 128), blr()]
    # Two moby_handle arguments; the compiler merged their error tails, so
    # argument 1's null check branches to the block argument 2 falls into.
    glue_pair = [
        mflr(0), stdu(1, -128, 1), mr(31, 3),
        li(4, 1), li(5, 0), at(lambda w: bl(w["tolua_tousertype"])),
        cmpdi(3, 0), beq("err"), lwz(30, 0, 3),
        mr(3, 31), li(4, 2), li(5, 0), at(lambda w: bl(w["tolua_tousertype"])),
        mr(4, 3), cmpdi(4, 0), bne("ok"),
        "err", lwz(4, -0x10, 2), mr(3, 31), at(lambda w: bl(w["tolua_error"])), b("out"),
        "ok", mr(3, 30), lwz(4, 0, 4), at(lambda w: bl(w["native_pair"])),
        "out", li(3, 0), addi(1, 1, 128), blr()]
    # Nine booleans: r3-r10, then the ninth in the first stack doubleword
    # (48 + 8*8 = 112 in the caller's frame).
    glue_many = [mflr(0), stdu(1, -160, 1), mr(31, 3)]
    for j in range(1, 10):
        glue_many += [mr(3, 31), li(4, j), li(5, 0), at(lambda w: bl(w["tolua_toboolean"])), mr(13 + j, 3)]
    glue_many += [mr(3 + k, 14 + k) for k in range(8)] + [std(22, 112, 1), at(lambda w: bl(w["native_many"])),
                                                         li(3, 0), addi(1, 1, 160), blr()]
    # A constructor: allocate 8 bytes (r6), construct them with Lua argument
    # 2, push the object (tolua++ takes ownership).
    glue_new = [
        mflr(0), stdu(1, -128, 1), mr(31, 3),
        li(4, 2), li(5, 0), at(lambda w: bl(w["tolua_toboolean"])), mr(29, 3),
        mr(3, 31), li(4, 0), li(5, 0), li(6, 8), at(lambda w: bl(w["alloc"])), mr(30, 3),
        mr(4, 29), at(lambda w: bl(w["thing_ctor"])),
        mr(4, 30), *lis_addi(5, s_thing), mr(3, 31), at(lambda w: bl(w["tolua_pushusertype_and_takeownership"])),
        li(3, 1), addi(1, 1, 128), blr()]
    funcs += [("glue_cam", glue_cam), ("glue_far", glue_far), ("glue_far2", glue_far2),
              ("glue_pair", glue_pair), ("glue_many", glue_many), ("glue_new", glue_new)]
    # Descriptors of the glues are at fixed slots: compute them like build() does.
    index = {n: k for k, (n, _) in enumerate(funcs + [("open", [])])}

    def desc(n):
        return DATA + 0x8000 + 8 * index[n]
    opener = [mflr(0), stdu(1, -128, 1), mr(31, 3),
              li(4, 0), at(lambda w: bl(w["tolua_beginmodule"]))]
    for name, glue in ((s_name, "glue_cam"), (s_far, "glue_far"), (s_far, "glue_far2"),
                       (s_pair, "glue_pair"), (s_many, "glue_many"), (s_new, "glue_new")):
        opener += [mr(3, 31), *lis_addi(4, name), *lis_addi(5, desc(glue)), at(lambda w: bl(w["tolua_function"]))]
    opener += [mr(3, 31), at(lambda w: bl(w["tolua_endmodule"])), addi(1, 1, 128), blr()]
    funcs.append(("open", opener))
    img, where, opd = im.build(funcs)
    api = {n: where[n] for n in LB.API}
    return img, api, where


class Luabind(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.img, cls.api, cls.where = make()
        cls.r = LB.report(cls.img, cls.api)

    def glue(self, name):
        return self.r["glues"][f"{self.where[name]:#x}"]

    def test_registrations(self):
        got = [(x["module"], x["name"], x["glue"]) for x in self.r["registrations"]]
        w = self.where
        self.assertEqual(got, [("", "get_cam_pos", w["glue_cam"]), ("", "is_far", w["glue_far"]),
                               ("", "is_far", w["glue_far2"]), ("", "pair", w["glue_pair"]),
                               ("", "many", w["glue_many"]), ("", "make_thing", w["glue_new"])])

    def test_constructor(self):
        a = self.glue("glue_new")
        self.assertEqual(a["native"], self.where["thing_ctor"])
        self.assertEqual(a["new"], {"type": "thing", "size": 8, "alloc": self.where["alloc"]})
        sizes, _ = LB.usertype_sizes(self.r["glues"])
        self.assertEqual(LB.c_signature(a, sizes), ("void (thing* self, bool arg2)", None))

    def test_shared_error_block(self):
        a = self.glue("glue_pair")
        self.assertEqual(a["types"], {"1": ["moby_handle"], "2": ["moby_handle"]})
        self.assertEqual([(p["lua"], p.get("name")) for p in a["params"]], [(1, "moby_handle"), (2, "moby_handle")])

    def test_stack_parameter(self):
        a = self.glue("glue_many")
        self.assertEqual(a["params"], [{"lua": j, "type": "bool"} for j in range(1, 10)])
        sizes, _ = LB.usertype_sizes(self.r["glues"])
        self.assertEqual(LB.c_signature(a, sizes)[0], "void (" + ", ".join(f"bool arg{j}" for j in range(1, 10)) + ")")

    def test_upgrades(self):
        unread = {self.where["native_many"]: "sub_MANY"}
        ups, problems = LB.plan_upgrades(self.r, unread, set(), "2026-12-13")
        self.assertEqual(problems, [])
        ((old, new, entry),) = ups
        self.assertEqual((old, new), ("sub_MANY", "Lua_many"))
        functions = ("functions:\n  - { name: sub_MANY, status: unknown, signature: raw, lua: many,\n"
                     '      doc: "Native; signature not read: more than 8 parameter registers." }\n'
                     "  - { name: other, status: unknown, signature: raw }\n")
        symbols = ("symbols:\n  - name: sub_MANY\n    kind: function\n    status: unknown\n    evidence: \"e\"\n\n"
                   "  - name: other\n    status: unknown\n")
        f, s = LB.apply_upgrades(functions, symbols, ups)
        fs = yaml.safe_load(f)["functions"]
        self.assertEqual([(x["name"], x["status"]) for x in fs], [("Lua_many", "named"), ("other", "unknown")])
        self.assertTrue(fs[0]["signature"].startswith("void (bool arg1, "))
        ss = yaml.safe_load(s)["symbols"]
        self.assertEqual([(x["name"], x["status"]) for x in ss], [("Lua_many", "named"), ("other", "unknown")])
        # Already declared under the new name: not upgraded.
        self.assertEqual(LB.plan_upgrades(self.r, unread, {"Lua_many"}, "d")[0], [])

    def test_struct_result(self):
        a = self.glue("glue_cam")
        self.assertEqual(a["native"], self.where["native_cam"])
        self.assertEqual(a["ret"], {"kind": "struct", "type": "lua_vector", "size": 12})
        (p,) = a["params"]
        self.assertEqual((p["lua"], p["type"], p["size"], p["name"]), (1, "usertype", 4, "moby_handle"))

    def test_number_bool(self):
        a = self.glue("glue_far")
        self.assertEqual(a["params"], [{"lua": 1, "type": "float"}])
        self.assertEqual(a["ret"], {"kind": "bool"})

    def test_overload_fallback(self):
        a = self.glue("glue_far2")
        self.assertEqual(a["native"], self.where["native_far2"])
        self.assertEqual(a["fallback"], [self.where["glue_far"]])
        self.assertEqual(a["params"][0]["name"], "moby_handle")

    def test_c_signature(self):
        sizes, problems = LB.usertype_sizes(self.r["glues"])
        self.assertEqual(problems, [])
        self.assertEqual(sizes, {"lua_vector": 12, "moby_handle": 4, "thing": 8})
        self.assertEqual(LB.c_signature(self.glue("glue_cam"), sizes), ("lua_vector (moby_handle arg1)", None))
        self.assertEqual(LB.c_signature({"problem": "x"}, sizes), (None, "x"))
        unnamed = {"params": [{"lua": 1, "type": "usertype", "size": 4}], "ret": {"kind": "void"}}
        self.assertEqual(LB.c_signature(unnamed, sizes), (None, "Lua argument 1: usertype of unknown name"))

    def test_plan_decls(self):
        structs, functions, symbols, problems = LB.plan_decls(
            self.r, set(), set(), set(), self.img.descriptors, "2026-12-12")
        self.assertEqual(problems, [])
        items = yaml.safe_load("functions:\n" + "\n".join(functions))["functions"]
        by = {f["name"]: f for f in items}
        self.assertEqual(set(by), {"Lua_get_cam_pos", "Lua_is_far_1", "Lua_is_far_2", "Lua_pair", "Lua_many",
                                   "Lua_make_thing", "Lua_glue_get_cam_pos", "Lua_glue_is_far_1",
                                   "Lua_glue_is_far_2", "Lua_glue_pair", "Lua_glue_many", "Lua_glue_make_thing"})
        self.assertEqual((by["Lua_glue_is_far_2"]["signature"], by["Lua_glue_is_far_2"]["glue"]),
                         ("s32 (void* L)", True))
        self.assertEqual(by["Lua_is_far_2"]["lua"], "is_far")
        self.assertEqual(by["Lua_is_far_2"]["signature"], "bool (moby_handle arg1)")
        self.assertEqual(by["Lua_is_far_1"]["signature"], "bool (float arg1)")
        types = yaml.safe_load("structs:\n" + "\n".join(structs))["structs"]
        self.assertEqual({t["name"]: t["size"] for t in types}, {"lua_vector": 12, "moby_handle": 4, "thing": 8})
        sym = {s[0]: s[1:] for s in symbols}
        self.assertEqual(sym["Lua_get_cam_pos"][0], self.where["native_cam"])
        w = self.where
        self.assertEqual(sym["Lua_glue_get_cam_pos"], (w["glue_cam"], self.img.descriptors[w["glue_cam"]], w["glue_cam"]))
        # Already in the symbol file: nothing new.
        again = LB.plan_decls(self.r, {"lua_vector", "moby_handle", "thing"}, set(),
                              {self.where[n] for n in ("native_cam", "native_far", "native_far2", "native_pair",
                                                       "native_many", "glue_cam", "glue_far", "glue_far2",
                                                       "glue_pair", "glue_many", "thing_ctor", "glue_new")},
                              self.img.descriptors, "2026-12-12")
        self.assertEqual(again, ([], [], [], []))



class NumberTypes(unittest.TestCase):
    def test_int_type(self):
        x = ("arg", "number", 1)
        self.assertEqual(LB.int_type(("op", "toint", x)), "s32")
        self.assertEqual(LB.int_type(("op", "sext32", ("op", "toint", x))), "s32")
        self.assertEqual(LB.int_type(("op", "zext32", ("op", "toint64", x))), "u32")
        self.assertEqual(LB.int_type(("op", "part8", ("op", "toint", x))), "u8")
        self.assertEqual(LB.int_type(("op", "part16s", ("op", "toint", x))), "s16")
        self.assertEqual(LB.int_type(("op", "tofloat", ("op", "zext16", ("ret", 3, "r")))), "u16")
        self.assertEqual(LB.int_type(("ret", 3, "r")), "s32")

    def test_resigns(self):
        r = {"registrations": [], "glues": {
            "0x100": {"native": 0x200, "params": [{"lua": 1, "type": "int", "int": "u32"}], "ret": {"kind": "int", "int": "u8"}},
            "0x110": {"native": 0x210, "params": [{"lua": 1, "type": "string"}], "ret": {"kind": "void"}}}}
        declared = {0x200: ("Lua_a", "s32 (float arg1)"), 0x210: ("Lua_b", "void (s32 arg1)")}
        got = LB.plan_resigns(r, declared, "2026-12-13")
        self.assertEqual(got, [("Lua_a", "s32 (float arg1)", "u8 (u32 arg1)")])   # Lua_b: not only numbers
        text = ("functions:\n  - name: Lua_a\n    status: named\n    signature: \"s32 (float arg1)\"\n"
                "    evidence: >-\n      Static analysis.\n\n  - name: Lua_b\n    status: named\n")
        out = LB.apply_resigns(text, got, "2026-12-13")
        a = yaml.safe_load(out)["functions"][0]
        self.assertEqual(a["signature"], "u8 (u32 arg1)")
        self.assertTrue(a["evidence"].startswith("Static analysis. Number types from the glue's conversions"))
        self.assertEqual(LB.apply_resigns(out, [("Lua_a", "u8 (u32 arg1)", "u8 (s32 arg1)")], "d").count("Number types"), 1)


if __name__ == "__main__":
    unittest.main()
