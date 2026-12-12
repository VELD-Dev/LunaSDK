"""Host tests for tools/symbols/luabind.py on a hand-assembled image.

The image holds stub tolua++ functions, two glues shaped like the game's
(a usertype argument with a struct result through r3; a number argument with a
boolean result), one overload pair, and a registration function. Each
function has an .opd descriptor, as in the EBOOT."""

import pathlib
import sys
import unittest

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "symbols"))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import luabind as LB  # noqa: E402
from ppcasm import addi, assemble, b, bl, blr, bne, cmpdi, li, lwz, mflr, mr, stdu  # noqa: E402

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
    im.toc_word(-0x10, s_err)                   # lwz r4,-0x10(r2) -> the message
    stub = [blr()]
    funcs = [(n, list(stub)) for n in LB.API] + [("native_cam", list(stub)), ("native_far", list(stub)),
                                                  ("native_far2", list(stub))]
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
    funcs += [("glue_cam", glue_cam), ("glue_far", glue_far), ("glue_far2", glue_far2)]
    # Descriptors of the glues are at fixed slots: compute them like build() does.
    index = {n: k for k, (n, _) in enumerate(funcs + [("open", [])])}

    def desc(n):
        return DATA + 0x8000 + 8 * index[n]
    opener = [mflr(0), stdu(1, -128, 1), mr(31, 3),
              li(4, 0), at(lambda w: bl(w["tolua_beginmodule"]))]
    for name, glue in ((s_name, "glue_cam"), (s_far, "glue_far"), (s_far, "glue_far2")):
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
                               ("", "is_far", w["glue_far2"])])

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
        self.assertEqual(sizes, {"lua_vector": 12, "moby_handle": 4})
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
        self.assertEqual(set(by), {"Lua_get_cam_pos", "Lua_is_far_1", "Lua_is_far_2",
                                   "Lua_glue_get_cam_pos", "Lua_glue_is_far_1", "Lua_glue_is_far_2"})
        self.assertEqual((by["Lua_glue_is_far_2"]["signature"], by["Lua_glue_is_far_2"]["glue"]),
                         ("s32 (void* L)", True))
        self.assertEqual(by["Lua_is_far_2"]["lua"], "is_far")
        self.assertEqual(by["Lua_is_far_2"]["signature"], "bool (moby_handle arg1)")
        self.assertEqual(by["Lua_is_far_1"]["signature"], "bool (float arg1)")
        types = yaml.safe_load("structs:\n" + "\n".join(structs))["structs"]
        self.assertEqual({t["name"]: t["size"] for t in types}, {"lua_vector": 12, "moby_handle": 4})
        sym = {s[0]: s[1:] for s in symbols}
        self.assertEqual(sym["Lua_get_cam_pos"][0], self.where["native_cam"])
        w = self.where
        self.assertEqual(sym["Lua_glue_get_cam_pos"], (w["glue_cam"], self.img.descriptors[w["glue_cam"]], w["glue_cam"]))
        # Already in the symbol file: nothing new.
        again = LB.plan_decls(self.r, {"lua_vector", "moby_handle"}, set(),
                              {self.where[n] for n in ("native_cam", "native_far", "native_far2",
                                                       "glue_cam", "glue_far", "glue_far2")},
                              self.img.descriptors, "2026-12-12")
        self.assertEqual(again, ([], [], [], []))


if __name__ == "__main__":
    unittest.main()
