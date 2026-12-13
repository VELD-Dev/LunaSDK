#!/usr/bin/env python3
"""The game's Lua functions: what tolua++ registers, and the C++ behind it.

Usage: luabind.py report --game GAME --symbols SYMBOL_FILE --elf EBOOT.elf [-o report.json]
       luabind.py decls  --game GAME --symbols SYMBOL_FILE --elf EBOOT.elf [--check]

The game binds its script functions with tolua++. Registration functions
(tolua_<package>_open, generated) call tolua_function(L, "name", glue) inside
tolua_beginmodule/tolua_endmodule pairs. Each glue is a lua_CFunction that
reads its Lua arguments with tolua_to*, calls one native C++ function with
plain arguments, and pushes the results. tolua++ binds a C++ function under its
own name, and a name registered twice is a C++ overload: the later glue checks
its argument types and falls back to the earlier one.

`report` finds every registration and, for each glue, its native function and
the native's signature, read from the glue under the PPC64 ABI (docs/luabind.md).
A signature is given only when every Lua argument the glue reads reaches exactly
one parameter register; otherwise the reason is given instead.

`decls` adds what `report` found to decls/GAME and the symbol file: the
usertypes as opaque structs, and each native as Lua_<module>_<name>[_<k>] with
`lua: <module>.<name>` (k: the overload, in registration order). A native whose
signature is not known is declared unknown (sub_<HEX>, signature raw) with its
`lua` name. Each glue is declared too, as Lua_glue_<module>_<name>[_<k>]
(`lua`, `glue: true`, signature `s32 (void* L)`: a lua_CFunction), so every
script function can be called through a Lua state even when its native is not
declared. Entries already declared are left as they are.

The tolua++ functions are found by name in the symbol file (decls: tolua_*).
"""

from __future__ import annotations

import argparse
import bisect
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ppcflow as F  # noqa: E402

API = ("tolua_function", "tolua_beginmodule", "tolua_endmodule", "tolua_tousertype", "tolua_tonumber",
       "tolua_toboolean", "tolua_tostring", "tolua_tovalue", "tolua_isusertype", "tolua_isnoobj", "tolua_error",
       "tolua_pushnumber", "tolua_pushboolean", "tolua_pushusertype", "tolua_pushusertype_and_takeownership",
       "tolua_copy", "tolua_pushvalue", "tolua_isnumber", "tolua_isboolean")
ERROR_RE = re.compile(r"Invalid (\w+) parameter\.")
MAX_FUNCTION = 0x20000


class Image:
    """The EBOOT: words, C strings, function starts (from .opd descriptors)."""

    def __init__(self, segments: list[tuple[int, bytes, bool]], toc: int):
        self.segments, self.toc = segments, toc      # (vaddr, data, executable)
        self.descriptors: dict[int, int] = {}       # code -> opd
        for base, data, x in segments:
            if x:
                continue
            for off in range(0, len(data) - 7, 4):
                code = int.from_bytes(data[off:off + 4], "big")
                if int.from_bytes(data[off + 4:off + 8], "big") == toc and self.is_code(code):
                    self.descriptors.setdefault(code, base + off)
        self.starts = sorted(self.descriptors)

    @classmethod
    def from_elf(cls, elf, toc: int) -> "Image":
        return cls([(s.vaddr, bytes(s.data), bool(s.flags & 1)) for s in elf.segments], toc)

    def is_code(self, a: int) -> bool:
        return any(x and base <= a < base + len(data) for base, data, x in self.segments)

    def read32(self, a: int) -> int | None:
        for base, data, _ in self.segments:
            if base <= a and a + 4 <= base + len(data):
                return int.from_bytes(data[a - base:a - base + 4], "big")
        return None

    def cstring(self, a: int | None, limit: int = 256) -> str | None:
        if a is None:
            return None
        for base, data, _ in self.segments:
            if base <= a < base + len(data):
                end = data.find(b"\0", a - base, a - base + limit)
                if end < 0:
                    return None
                raw = data[a - base:end]
                return raw.decode("latin-1") if all(32 <= c < 127 for c in raw) else None
        return None

    def function_end(self, start: int) -> int:
        k = bisect.bisect_right(self.starts, start)
        end = self.starts[k] if k < len(self.starts) else start + MAX_FUNCTION
        return min(end, start + MAX_FUNCTION)

    def words(self, start: int, end: int) -> list[int]:
        for base, data, _ in self.segments:
            if base <= start < base + len(data):
                end, o = min(end, base + len(data)), start - base
                return [int.from_bytes(data[o + k:o + k + 4], "big") for k in range(0, end - start, 4)]
        return []

    def callers(self, target: int) -> list[int]:
        """Addresses of the bl instructions to target."""
        out = []
        for base, data, x in self.segments:
            if not x:
                continue
            for off in range(0, len(data) - 3, 4):
                w = int.from_bytes(data[off:off + 4], "big")
                if w >> 26 == 18 and w & 3 == 1:
                    if (base + off + F.sext(w & 0x03FFFFFC, 26)) & 0xFFFFFFFF == target:
                        out.append(base + off)
        return out

    def start_of(self, address: int) -> int:
        k = bisect.bisect_right(self.starts, address)
        return self.starts[k - 1]

    def track(self, start: int, on_call=None, on_const=None) -> F.Tracker:
        t = F.Tracker(self.words(start, self.function_end(start)), start, self.read32, self.toc, on_call, on_const)
        t.run()
        return t


# ---------------------------------------------------------------- registrations

def registrations(img: Image, api: dict[str, int]) -> list[dict]:
    """Every tolua_function call: {opener, module, name, glue}."""
    by_addr = {v: k for k, v in api.items()}
    openers = sorted({img.start_of(a) for a in img.callers(api["tolua_function"])})
    out = []
    for opener in openers:
        modules: list[str] = []

        def on_call(st, c, opener=opener, modules=modules):
            what = by_addr.get(c.target)
            name = img.cstring(F.const(c.gpr[4])) if F.const(c.gpr[4]) else None
            if what == "tolua_beginmodule":
                modules.append(name if name is not None else ("" if F.const(c.gpr[4]) == 0 else "?"))
            elif what == "tolua_endmodule" and modules:
                modules.pop()
            elif what == "tolua_function":
                opd = F.const(c.gpr[5])
                code = img.read32(opd) if opd is not None else None
                path = ".".join(m for m in modules if m)
                out.append({"opener": opener, "module": path, "name": name or "?", "glue": code,
                            "glue_opd": opd, "at": c.address})
        img.track(opener, on_call)
    return out


# ---------------------------------------------------------------- glue analysis

def analyse_glue(img: Image, api: dict[str, int], glue: int, glues: set[int], cls: str | None = None) -> dict:
    """The native function a glue calls and its signature (see the module doc)."""
    by_addr = {v: k for k, v in api.items()}
    L = ("reg", "r3")
    args: dict[int, str] = {}           # Lua index -> number | bool | string | value | usertype
    utypes: dict[int, set[str]] = {}    # Lua index -> tolua type names seen
    events: list[tuple] = []            # (kind, call number, data)
    pending_ut: list[int] = []
    messages: dict[int, str] = {}       # address of the load -> usertype named by an error message
    reads: dict[int, int] = {}          # Lua index -> address of its tolua_tousertype call
    holder: list = []

    def on_call(st, c):
        what = by_addr.get(c.target)
        idx = F.const(c.gpr[4])
        if what in ("tolua_tousertype", "tolua_toboolean", "tolua_tostring", "tolua_tovalue", "tolua_tonumber"):
            kind = {"tolua_tousertype": "usertype", "tolua_toboolean": "bool", "tolua_tostring": "string",
                    "tolua_tovalue": "value", "tolua_tonumber": "number"}[what]
            if idx is None:
                events.append(("bad", c.number, f"{what} with an unknown index"))
                return
            args[idx] = kind
            v = ("arg", kind, idx)
            st.gpr[3], st.fpr[1] = (None, v) if kind == "number" else (v, None)
            if kind == "usertype":
                pending_ut.append(idx)
                reads.setdefault(idx, c.address)
        elif what == "tolua_isusertype" and idx is not None:
            t = img.cstring(F.const(c.gpr[5]))
            if t:
                utypes.setdefault(idx, set()).add(t)
        elif what == "tolua_copy":
            src, size = _only(c.gpr[4]), F.const(c.gpr[5])
            seen = {src}
            if isinstance(src, tuple) and src[0] == "stack" and size:
                for o, (v, n) in st.stack.items():
                    if o < src[1] + size and src[1] < o + n:
                        seen |= F.leaves(v)
            st.gpr[3] = ("copy", src, size, frozenset(x for x in seen if x is not None))
        elif what in ("tolua_pushnumber", "tolua_pushboolean", "tolua_pushusertype",
                      "tolua_pushusertype_and_takeownership", "tolua_pushvalue"):
            r4 = c.gpr[4]
            copies = [x for x in F.leaves(r4) if isinstance(x, tuple) and x[0] == "copy"]
            if len(copies) == 1 and len(F.leaves(r4)) == 1:
                r4 = copies[0]          # the copy, seen through a zero extension
            events.append(("push", c.number, (what, r4, c.fpr[1], img.cstring(F.const(c.gpr[5])))))
        elif what is None:
            events.append(("call", c.number, c.target))

    def on_const(address, value):
        # "Invalid <type> parameter.": the message for the last usertype argument
        # read on this path (the glue loads it right after the null check).
        m = ERROR_RE.fullmatch(img.cstring(value) or "")
        if m and holder:
            messages[holder[0].pc] = m.group(1)
        if m and pending_ut:
            utypes.setdefault(pending_ut[-1], set()).add(m.group(1))

    t = F.Tracker(img.words(glue, img.function_end(glue)), glue, img.read32, img.toc, on_call, on_const)
    holder.append(t)
    t.run()
    # The compiler merges identical error tails, so one block can serve the
    # null checks of several arguments; only the first path to reach it is
    # followed above. Each usertype argument's null check is the first
    # conditional branch after its read; its error block is the target or the
    # fall-through, whichever loads an "Invalid <type> parameter." message.
    for idx, at in reads.items():
        after = sorted(b for b in t.branches if b[0] > at)
        if not after:
            continue
        b, target = after[0]
        for block in (target, b + 4):
            names = {n for pc, n in messages.items() if block <= pc <= block + 8}
            if len(names) == 1:
                utypes.setdefault(idx, set()).update(names)
                break
    calls = {c.number: c for c in t.calls}
    others = [(n, tgt) for kind, n, tgt in events if kind == "call"]
    natives = [(n, tgt) for n, tgt in others if tgt not in glues]
    fallback = sorted({tgt for n, tgt in others if tgt in glues})
    res = {"glue": glue, "args": {str(k): v for k, v in sorted(args.items())},
           "types": {str(k): sorted(v) for k, v in sorted(utypes.items())}, "fallback": fallback}
    bad = [d for kind, _, d in events if kind == "bad"]
    if bad:
        res["problem"] = bad[0]
        return res
    if not natives:
        res["problem"] = "no native call (the glue does the work)"
        return res
    new = _constructor(natives, calls, events)
    if new is not None:
        natives = [x for x in natives if x[0] != new["alloc_call"]]
        res["new"] = {"type": new["type"], "size": new["size"], "alloc": new["alloc"]}
    if len({tgt for _, tgt in natives}) > 1:
        res["natives"] = sorted({tgt for _, tgt in natives})
        res["problem"] = "calls more than one non-tolua function"
        return res
    n, native = natives[0]
    res["native"] = native
    if len(natives) > 1:
        res["problem"] = "calls its native more than once"
        return res
    if cls and args.get(1) == "usertype" and 1 not in utypes:
        utypes[1] = {cls}           # a method of class `cls`: argument 1 is the object
    sig = signature(calls[n], args, utypes, events, n, L, new)
    res.update(sig)
    return res


def _constructor(natives, calls, events) -> dict | None:
    """A usertype constructor (tolua++ `new`): the glue allocates the object
    with one call (r6: its size), passes it as r3 to the other call (the
    constructor) and pushes it with tolua_pushusertype_and_takeownership."""
    if len(natives) != 2:
        return None
    for (na, ta), (nc, _) in (tuple(natives), tuple(reversed(natives))):
        obj = ("ret", na, "r")
        if _only(calls[nc].gpr[3]) != obj or nc < na:
            continue
        size = F.const(calls[na].gpr[6])
        for kind, m, data in events:
            if kind == "push" and m > nc and data[0] == "tolua_pushusertype_and_takeownership" \
                    and obj in F.leaves(data[1]) and data[3] and size:
                return {"alloc_call": na, "alloc": ta, "type": data[3], "size": size}
    return None


def _copies(copy: tuple, off: int) -> bool:
    """Whether a tolua_copy takes the buffer at stack offset off, or what was read from it."""
    if copy[1] == ("stack", off):
        return True
    return any(isinstance(x, tuple) and x[0] == "stackval" and off <= x[1] < off + (copy[2] or 0)
               for x in copy[3])


def _only(v):
    """v itself, or the one value v is a rotation/extension of (clrldi, extsw)."""
    while isinstance(v, tuple) and v[0] == "op" and len(v) == 3 and \
            (v[1] in ("rot", "logic") or v[1].startswith(("zext", "sext"))):
        v = v[2]
    return v


def _ops(v) -> list:
    """The op nodes a value is computed through, outermost first."""
    out, todo = [], [v]
    while todo:
        x = todo.pop()
        if isinstance(x, tuple) and x[0] == "op":
            out.append(x)
            todo.extend(x[2:])
    return out


def int_type(v) -> str:
    """The C type of an integer the glue converts, from the outermost
    conversion: a zero or sign extension (clrldi/clrlwi, extsb/h/w), a
    narrow load from a wider slot (lbz of a stfiwx word), fctiw (s32) or
    fctid (the 64-bit conversion compilers use for an unsigned 32-bit
    value, then truncated). s32 when nothing says otherwise."""
    while isinstance(v, tuple) and v[0] == "op":
        op = v[1]
        m = re.fullmatch(r"(zext|sext)(8|16|32)", op) or re.fullmatch(r"part(8|16)(s?)", op)
        if m and op.startswith("part"):
            return ("s" if m.group(2) else "u") + m.group(1)
        if m:
            return ("u" if m.group(1) == "zext" else "s") + m.group(2)
        if op == "toint":
            return "s32"
        if op == "toint64":
            return "u32"
        if len(v) != 3:
            return "s32"
        v = v[2]
    return "s32"


def _has(v, leaf) -> bool:
    return leaf in F.leaves(v)


def _loads_of(v, idx: int) -> list[tuple[int, int]]:
    """(offset, size) of the loads from usertype argument idx that v is made of."""
    return sorted({(x[2], x[3]) for x in F.leaves(v)
                   if isinstance(x, tuple) and x[0] == "load" and x[1] == ("arg", "usertype", idx)})


def signature(call: F.Call, args: dict[int, str], utypes: dict[int, set[str]], events, n: int, L,
              new: dict | None = None) -> dict:
    """Map the Lua arguments to the native's parameter registers, in order.
    new: the glue is a constructor; r3 is the object it allocated."""
    params: list[dict] = []
    slot, fpr = 3, 1
    ret: dict | None = None
    if new is not None:
        params.append({"lua": None, "type": "self", "name": new["type"]})
        slot = 4
    # Parameter doubleword i (r3 is 0) is at 48 + 8*i in the caller's frame;
    # past r10 it is only there. Stack keys are relative to r1 at entry, and
    # the frame starts where stdu stored the back chain.
    frame = next((o for o, (v, _) in call.stack.items() if v == ("stack", 0)), None)

    def reg(k: int):
        """What parameter doubleword k (counted as r3..r10, then on) holds."""
        if k <= 10:
            return call.gpr[k]
        if frame is None:
            return None
        at = frame + 48 + 8 * (k - 3)
        for o, n in ((at, 8), (at + 4, 4)):       # std of the doubleword, or stw/stfs of its low word
            if o in call.stack and call.stack[o][1] == n:
                return call.stack[o][0]
        return None
    # A struct returned by value: r3 points into the glue's frame, and that
    # buffer is later copied and pushed as a usertype.
    r3 = _only(call.gpr[3])
    if new is None and isinstance(r3, tuple) and r3[0] == "stack":
        for kind, m, data in events:
            if kind == "push" and m > n and isinstance(data[1], tuple) and data[1][0] == "copy" \
                    and data[0] != "tolua_pushvalue" and _copies(data[1], r3[1]):
                ret = {"kind": "struct", "type": data[3], "size": data[1][2]}
                break
        if ret is None:
            return {"problem": "r3 points to the glue's frame but no copy of it is pushed"}
        slot = 4
    remaining = sorted(args)
    while remaining:
        g = reg(slot)
        if _only(g) == L:
            params.append({"lua": None, "type": "lua_State"})
            slot += 1
            continue
        j = remaining[0]
        kind = args[j]
        ref = _only(g)
        if slot <= 10 and isinstance(ref, tuple) and ref[0] == "stack" and ref[1] in call.stack \
                and _has(call.stack[ref[1]][0], ("arg", kind, j)):
            # By reference: the glue stores the argument in its frame and passes
            # the slot (tolua++ in/out parameters, pushed back after the call).
            v, size = call.stack[ref[1]]
            t = "int" if kind == "number" and any(x[1] in ("toint", "toint64") for x in [_only(v)]
                                                  if isinstance(x, tuple) and x[0] == "op") \
                else kind
            if kind == "usertype":
                loads = _loads_of(v, j)
                if not loads:
                    return {"problem": f"Lua argument {j} (usertype) by reference: unknown contents"}
                params.append({"lua": j, "type": "usertype&", "size": max(o + n for o, n in loads)})
            else:
                params.append({"lua": j, "type": t + "&", "size": size, **({"int": int_type(v)} if t == "int" else {})})
            slot += 1
            remaining.pop(0)
            continue
        if kind == "number":
            fv = call.fpr.get(fpr)
            # An integer conversion of the argument in its GPR slot makes it an
            # integer parameter, even when the FPR still holds the argument
            # (tolua_tonumber returns it in f1, so it often stays there): a
            # float parameter's GPR slot is skipped, never computed.
            converted = _has(g, ("arg", "number", j)) and any(
                isinstance(x, tuple) and x[0] == "op" and x[1] in ("toint", "toint64") for x in _ops(g))
            if not converted and fpr <= 13 and fv is not None and _has(fv, ("arg", "number", j)) \
                    and not (isinstance(fv, tuple) and fv[0] == "op" and fv[1] in ("toint", "toint64")):
                params.append({"lua": j, "type": "float"})
                fpr, slot = fpr + 1, slot + 1
            elif fpr > 13 and slot > 10 and _only(g) == ("arg", "number", j):
                params.append({"lua": j, "type": "float"})       # past f13: stfs in its doubleword
                fpr, slot = fpr + 1, slot + 1
            elif _has(g, ("arg", "number", j)):
                params.append({"lua": j, "type": "int", "int": int_type(g)})
                slot += 1
            else:
                return {"problem": f"Lua argument {j} (number) reaches neither f{fpr} nor r{slot}"}
        elif kind in ("bool", "string", "value"):
            if not _has(g, ("arg", kind, j)):
                return {"problem": f"Lua argument {j} ({kind}) does not reach r{slot}"}
            params.append({"lua": j, "type": kind})
            slot += 1
        else:   # usertype
            if _only(g) == ("arg", "usertype", j):
                params.append({"lua": j, "type": "usertype*"})
                slot += 1
            else:
                loads = _loads_of(g, j)
                if not loads or slot > 10:
                    return {"problem": f"Lua argument {j} (usertype) does not reach r{slot}"}
                # By value: consecutive doublewords, the k-th holding bytes
                # 8k.. (a register that only holds a leftover load is not one).
                k = slot + 1
                while k <= 10 and _loads_of(call.gpr[k], j) \
                        and min(o for o, _ in _loads_of(call.gpr[k], j)) >= 8 * (k - slot):
                    loads += _loads_of(call.gpr[k], j)
                    k += 1
                end = max(o + s for o, s in loads)
                params.append({"lua": j, "type": "usertype", "size": end, "loads": sorted(set(loads))})
                slot = k
        remaining.pop(0)
    # What the glue does with the native's result.
    R, Fr = ("ret", n, "r"), ("ret", n, "f")
    for kind, m, data in events:
        if kind != "push" or m <= n or ret is not None:
            continue
        what, r4, f1, tname = data
        if what == "tolua_pushnumber" and _has(f1, Fr):
            ret = {"kind": "float"}
        elif what == "tolua_pushnumber" and _has(f1, R):
            ret = {"kind": "int", "int": int_type(f1)}
        elif what == "tolua_pushboolean" and _has(r4, R):
            ret = {"kind": "bool"}
        elif what in ("tolua_pushusertype", "tolua_pushusertype_and_takeownership") and F.leaves(r4) == {R}:
            ret = {"kind": "pointer", "type": tname}
    for p in params:
        if p["lua"] is not None and p["type"].startswith("usertype"):
            names = utypes.get(p["lua"], set())
            if len(names) == 1:
                p["name"] = next(iter(names))
            elif names:
                p["names"] = sorted(names)
    return {"params": params, "ret": ret or {"kind": "void"}}


# ---------------------------------------------------------------- CLI

def load(args):
    import yaml
    import lunasym
    elf, sha1 = lunasym.load_elf(args.elf)
    with open(args.symbols, encoding="utf-8") as fh:
        symbols = yaml.load(fh, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader)) or {}
    if str(symbols.get("eboot_sha1", "")).lower() != sha1:
        raise SystemExit(f"luabind: {args.elf} is not the EBOOT of {args.symbols}")
    by_name = {e["name"]: e for e in symbols["symbols"] if e.get("kind") == "function"}
    missing = [n for n in API if n not in by_name]
    if missing:
        raise SystemExit(f"luabind: not in the symbol file: {', '.join(missing)}")
    api = {n: by_name[n]["code"] for n in API}
    toc = by_name["tolua_function"]["toc"]
    return Image.from_elf(elf, toc), api


def report(img: Image, api: dict[str, int]) -> dict:
    regs = registrations(img, api)
    glues = {r["glue"] for r in regs if r["glue"]}
    classes = set()
    for r in regs:
        if r["name"] == "new" or r["name"].startswith("."):
            classes.add(r["module"])
    owner = {r["glue"]: r["module"] for r in regs if r["module"] in classes}
    analysed = {g: analyse_glue(img, api, g, glues, owner.get(g)) for g in sorted(glues)}
    return {"registrations": regs, "glues": {f"{g:#x}": a for g, a in analysed.items()}}


# ---------------------------------------------------------------- decls

EVIDENCE = ("Static analysis {date} (tools/symbols/luabind.py): called by the tolua++ glue {glue:#x}, "
            "registered as the Lua function '{lua}'; signature read from the glue's argument registers.")
TYPE_EVIDENCE = ("Static analysis {date} (tools/symbols/luabind.py): tolua++ usertype name in the glues' "
                 "push and 'Invalid ... parameter.' strings; size: the bytes the glues copy or pass by value, "
                 "or allocate in its `new` constructor.")
GLUE_EVIDENCE = ("Static analysis {date} (tools/symbols/luabind.py): passed as a lua_CFunction to "
                 "tolua_function by {opener:#x}, registering the Lua function '{lua}'.")
SCALAR = {"float": "float", "int": "s32", "bool": "bool", "string": "char*", "value": "s32"}


def lua_name(module: str, name: str) -> str:
    return f"{module}.{name}" if module else name


def decl_name(lua: str, k: int | None, glue: bool = False) -> str:
    return ("Lua_glue_" if glue else "Lua_") + re.sub(r"[^A-Za-z0-9_]", "_", lua) + (f"_{k}" if k else "")


def usertype_sizes(glues: dict) -> tuple[dict[str, int], list[str]]:
    """Each usertype's size, from every by-value use; problems if they disagree."""
    seen: dict[str, set[int]] = {}
    for a in glues.values():
        for p in a.get("params", []):
            if p["type"] in ("usertype", "usertype&") and "name" in p:
                seen.setdefault(p["name"], set()).add(p["size"])
        r = a.get("ret") or {}
        if r.get("kind") == "struct":
            seen.setdefault(r["type"], set()).add(r["size"])
        if "new" in a:
            seen.setdefault(a["new"]["type"], set()).add(a["new"]["size"])
    sizes, problems = {}, []
    for n, v in sorted(seen.items()):
        if len(v) == 1:
            sizes[n] = next(iter(v))
        else:
            problems.append(f"usertype {n}: sizes {sorted(v)} disagree; not declared")
    return sizes, problems


def c_signature(a: dict, sizes: dict[str, int]) -> tuple[str | None, str | None]:
    """('RET (T name, ...)', None), or (None, why)."""
    if "params" not in a:
        return None, a.get("problem", "no signature")
    parts = []
    for p in a["params"]:
        t, j = p["type"], p["lua"]
        if t == "self":
            if p["name"] not in sizes:
                return None, f"constructs {p['name']}, a type of no single size"
            parts.append(f"{p['name']}* self")
            continue
        if j is None:
            parts.append("void* L")
            continue
        base = t.rstrip("*&")
        if base == "usertype":
            if "name" not in p:
                return None, f"Lua argument {j}: usertype of unknown name"
            n = p["name"]
            if n not in sizes:
                return None, f"Lua argument {j}: usertype {n} has no single size"
            if t == "usertype" and p["size"] != sizes[n]:
                return None, f"Lua argument {j}: passes {p['size']} bytes of {n} ({sizes[n]})"
            parts.append(f"{n}{'*' if t != 'usertype' else ''} arg{j}")
        elif base in SCALAR and (t == base or base in ("int", "float", "value")):
            c = p.get("int", "s32") if base == "int" else SCALAR[base]
            if t != base:
                c = {"int": p.get("int", "s32"), "float": "float", "value": "s32"}[base] + "*"
            parts.append(f"{c} arg{j}")
        else:
            return None, f"Lua argument {j}: {t} parameter"
    r = a["ret"]
    kind = r["kind"]
    if kind in ("struct", "pointer"):
        if r["type"] not in sizes and kind == "struct":
            return None, f"returns usertype {r['type']} of no single size"
        if kind == "pointer" and r["type"] not in sizes:
            return None, f"returns a pointer to {r['type']}, a type of unknown size"
        ret = r["type"] + ("*" if kind == "pointer" else "")
    else:
        ret = {"void": "void", "float": "float", "int": r.get("int", "s32"), "bool": "bool"}[kind]
    return f"{ret} ({', '.join(parts)})", None


def plan_decls(r: dict, have_types: set[str], have_functions: set[str], have_symbols: set[int],
               descriptors: dict[int, int], date: str):
    """(struct items, function items, [(name, code, opd, glue)], problems).
    A symbol whose code is its own glue is a glue entry."""
    glues = r["glues"]
    sizes, problems = usertype_sizes(glues)
    structs = []
    for n, size in sorted(sizes.items()):
        if n in have_types:
            continue
        structs.append("\n".join([
            f"  - name: {n}", "    status: named", f"    size: {size:#x}",
            f'    doc: "The Lua usertype {n}: {size} bytes (copied by value or allocated by its `new`), '
            f'contents not declared."',
            "    evidence: >-", f"      {TYPE_EVIDENCE.format(date=date)}", ""]))
    # Overloads of one Lua name, in registration order.
    regs: dict[str, list[dict]] = {}
    for x in r["registrations"]:
        if x["glue"]:
            regs.setdefault(lua_name(x["module"], x["name"]), []).append(x)
    users: dict[int, set[str]] = {}
    for lua, xs in regs.items():
        for x in xs:
            n = glues[f"{x['glue']:#x}"].get("native")
            if n is not None:
                users.setdefault(n, set()).add(lua)
    functions, symbols = [], []
    for lua, xs in regs.items():
        for k, x in enumerate(xs, 1):
            if x["glue"] in have_symbols:
                continue
            name = decl_name(lua, k if len(xs) > 1 else None, glue=True)
            if name in have_functions:
                problems.append(f"{name}: already declared for another address")
                continue
            over = f" (overload {k} of {len(xs)})" if len(xs) > 1 else ""
            functions.append("\n".join([
                f"  - name: {name}", "    status: named", f"    lua: {lua}", "    glue: true",
                '    signature: "s32 (void* L)"',
                f'    doc: "tolua++ glue of the Lua function `{lua}`{over}: reads the arguments from the Lua '
                f'stack of L, calls the native, pushes the results; returns how many."',
                "    evidence: >-",
                f"      {GLUE_EVIDENCE.format(date=date, opener=x['opener'], lua=lua)}", ""]))
            symbols.append((name, x["glue"], x["glue_opd"], x["glue"]))
            have_symbols.add(x["glue"])
    for lua, xs in regs.items():
        if lua.startswith("tolua."):
            continue            # tolua++'s own library (tolua_bnd_*): the glue is the function
        for k, x in enumerate(xs, 1):
            a = glues[f"{x['glue']:#x}"]
            native = a.get("native")
            if native is None:
                continue
            if len(users[native]) > 1:
                problems.append(f"{lua}: native {native:#x} is shared by {sorted(users[native])}; not declared")
                continue
            if native in have_symbols:
                continue
            sig, why = c_signature(a, sizes)
            if sig:
                name = decl_name(lua, k if len(xs) > 1 else None)
                over = f" (overload {k} of {len(xs)})" if len(xs) > 1 else ""
                functions.append("\n".join([
                    f"  - name: {name}", "    status: named", f"    lua: {lua}", f'    signature: "{sig}"',
                    f'    doc: "Native of the Lua function `{lua}`{over}."',
                    "    evidence: >-",
                    f"      {EVIDENCE.format(date=date, glue=x['glue'], lua=lua)}", ""]))
            else:
                name = f"sub_{native:X}"
                functions.append(f"  - {{ name: {name}, status: unknown, signature: raw, lua: {lua},\n"
                                 f'      doc: "Native of the Lua function `{lua}`; signature not read: {why}." }}')
            if name in have_functions:
                problems.append(f"{name}: already declared for another address")
                functions.pop()
                continue
            symbols.append((name, native, descriptors[native], x["glue"]))
            have_symbols.add(native)
    return structs, functions, symbols, problems


def plan_upgrades(r: dict, unread: dict[int, str], have_functions: set[str], date: str):
    """Natives declared unknown because their signature was not read
    (unread: code -> sub_<HEX>) whose signature this version reads:
    [(old name, new name, function entry)], problems."""
    glues = r["glues"]
    sizes, _ = usertype_sizes(glues)
    regs: dict[str, list[dict]] = {}
    for x in r["registrations"]:
        if x["glue"]:
            regs.setdefault(lua_name(x["module"], x["name"]), []).append(x)
    out, problems = [], []
    for lua, xs in regs.items():
        for k, x in enumerate(xs, 1):
            a = glues[f"{x['glue']:#x}"]
            old = unread.get(a.get("native"))
            if old is None:
                continue
            sig, _ = c_signature(a, sizes)
            if not sig:
                continue
            name = decl_name(lua, k if len(xs) > 1 else None)
            if name in have_functions:
                problems.append(f"{name}: already declared; {old} not upgraded")
                continue
            over = f" (overload {k} of {len(xs)})" if len(xs) > 1 else ""
            out.append((old, name, "\n".join([
                f"  - name: {name}", "    status: named", f"    lua: {lua}", f'    signature: "{sig}"',
                f'    doc: "Native of the Lua function `{lua}`{over}."',
                "    evidence: >-",
                f"      {EVIDENCE.format(date=date, glue=x['glue'], lua=lua)}"])))
    return out, problems


INT_NOTE = ("Number types from the glue's conversions (fctiwz: s32, fctidz: u32, zero/sign extensions, "
            "narrow loads; an integer conversion in a parameter's GPR makes it an integer), {date}.")


def _numbers(sig: str) -> str:
    """The signature with every number type (integers, float) the same."""
    return re.sub(r"\b(?:[su](?:8|16|32)|float)\b(?!\*)", "N", sig)


def plan_resigns(r: dict, declared: dict[int, tuple[str, str]], date: str):
    """Declared natives (code -> (name, signature)) whose signature this
    version reads with other number types (integer or float, by value) and
    is otherwise the same:
    [(name, old signature, new signature)]."""
    glues = r["glues"]
    sizes, _ = usertype_sizes(glues)
    out, seen = [], set()
    for a in glues.values():
        n = a.get("native")
        if n not in declared or n in seen:
            continue
        seen.add(n)
        name, old = declared[n]
        new, _ = c_signature(a, sizes)
        if new and new != old and _numbers(new) == _numbers(old):
            out.append((name, old, new))
    return out


def apply_resigns(functions_text: str, resigns, date: str) -> str:
    """Rewrites each entry's signature line (block form) and notes why in its
    evidence."""
    for name, old, new in resigns:
        m = re.search(r"^  - name: " + re.escape(name) + r"\n(?:    .*\n|      .*\n)*", functions_text, re.M)
        if not m or f'    signature: "{old}"\n' not in m.group(0):
            raise SystemExit(f"luabind: {name}: signature not in the form luabind writes; change it by hand")
        block = m.group(0).replace(f'    signature: "{old}"\n', f'    signature: "{new}"\n', 1)
        block = re.sub(r" (?:Integer|Number) types from the glue's conversions \((?:[^()]|\([^)]*\))*\), [0-9-]+\.",
                       "", block)
        block = re.sub(r"(    evidence: >-\n      [^\n]*)", lambda e: e.group(1) + " " + INT_NOTE.format(date=date),
                       block, count=1)
        functions_text = functions_text[:m.start()] + block + functions_text[m.end():]
    return functions_text


def apply_upgrades(functions_text: str, symbols_text: str, upgrades) -> tuple[str, str]:
    """Replaces each old unknown entry (the one-line flow mapping luabind
    writes) and renames its symbol, status named."""
    for old, new, entry in upgrades:
        m = re.search(r"^  - \{ name: " + old + r", status: unknown,[^}]*\}\n", functions_text, re.M | re.S)
        if not m:
            raise SystemExit(f"luabind: {old}: entry not in the form luabind writes; upgrade it by hand")
        functions_text = functions_text[:m.start()] + entry + "\n" + functions_text[m.end():]
        m = re.search(r"^  - name: " + old + r"\n(?:    .*\n)*", symbols_text, re.M)
        if not m:
            raise SystemExit(f"luabind: {old}: not in the symbol file")
        block = m.group(0).replace(f"  - name: {old}\n", f"  - name: {new}\n", 1) \
            .replace("    status: unknown\n", "    status: named\n", 1)
        symbols_text = symbols_text[:m.start()] + block + symbols_text[m.end():]
    return functions_text, symbols_text


def run_decls(a, img: Image, r: dict) -> int:
    import datetime
    import yaml
    import lunasym
    import ppcsig
    import skeletons as SK
    sys.path.insert(0, os.path.join(HERE, "..", "declslint"))
    import decls as D
    directory = os.path.join(HERE, "..", "..", "decls", a.game)
    d, issues = D.load(directory)
    if issues:
        for i in issues:
            print(i, file=sys.stderr)
        return 1
    with open(a.symbols, encoding="utf-8") as fh:
        sym_text = fh.read()
    sym = yaml.load(sym_text, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader)) or {}
    have_symbols = {e["code"] for e in sym["symbols"] if e.get("kind") == "function" and "code" in e}
    structs, functions, symbols, problems = plan_decls(
        r, {s.name for s in d.structs}, {f.symbol for f in d.functions}, have_symbols,
        img.descriptors, datetime.date.today().isoformat())
    by_name = {e["name"]: e.get("code") for e in sym["symbols"] if e.get("kind") == "function"}
    unread = {by_name[f.symbol]: f.symbol for f in d.functions
              if f.status == "unknown" and f.lua and "signature not read" in (f.doc or "") and f.symbol in by_name}
    today = datetime.date.today().isoformat()
    upgrades, more = plan_upgrades(r, unread, {f.symbol for f in d.functions}, today)
    problems += more
    with open(os.path.join(directory, "functions.yaml"), encoding="utf-8") as fh:
        raw = {e["name"]: e.get("signature") for e in
               yaml.load(fh, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))["functions"]}
    declared = {by_name[f.symbol]: (f.symbol, raw[f.symbol]) for f in d.functions
                if f.lua and not f.glue and f.signature is not None and f.symbol in by_name
                and raw.get(f.symbol) not in (None, "raw")}
    resigns = plan_resigns(r, declared, today)
    for p in problems:
        print(f"luabind: {p}")
    print(f"luabind: {len(structs)} type(s), {len(functions)} function(s), {len(symbols)} symbol(s) to add, "
          f"{len(upgrades)} unknown native(s) to name, {len(resigns)} signature(s) with new number types")
    for old, new, _ in upgrades:
        print(f"luabind:   {old} -> {new}")
    if a.check:
        return 1 if structs or functions or upgrades or resigns else 0
    if upgrades or resigns:
        path = os.path.join(directory, "functions.yaml")
        with open(path, encoding="utf-8") as fh:
            ftext = fh.read()
        ftext, sym_text = apply_upgrades(ftext, sym_text, upgrades)
        ftext = apply_resigns(ftext, resigns, today)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(ftext)
        with open(a.symbols, "w", encoding="utf-8") as fh:
            fh.write(sym_text)
    elf, _ = lunasym.load_elf(a.elf)
    code = ppcsig.Code.from_elf(elf)
    blocks = []
    for name, native, opd, glue in symbols:
        lines = [f"  - name: {name}", "    kind: function", f"    opd: 0x{opd:08X}", f"    code: 0x{native:08X}",
                 f"    toc: 0x{img.toc:08X}", f"    first_insn: 0x{img.read32(native):08X}"]
        sg = ppcsig.make(code, native)
        if sg:
            lines.append(f'    signature: "{sg}"')
        status = "unknown" if name.startswith("sub_") else "named"
        how = "passed to tolua_function as a glue" if glue == native else f"called by the tolua++ glue {glue:#x}"
        lines += [f"    status: {status}", f'    evidence: "Static analysis: .opd descriptor; {how}"']
        blocks.append("\n".join(lines))
    for name, key, lines in (("types.yaml", "structs", structs), ("functions.yaml", "functions", functions)):
        path = os.path.join(directory, name)
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(SK.insert_entries(text, key, lines))
    if blocks:
        with open(a.symbols, "w", encoding="utf-8") as fh:
            fh.write(SK.insert_entries(sym_text, "symbols", [""] + blocks[:1] + ["\n" + b for b in blocks[1:]]))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("command", choices=["report", "decls"])
    ap.add_argument("--game", required=True)
    ap.add_argument("--symbols", required=True)
    ap.add_argument("--elf", required=True)
    ap.add_argument("-o", "--output")
    ap.add_argument("--check", action="store_true", help="decls: change nothing; fail if entries are missing")
    a = ap.parse_args(argv)
    img, api = load(a)
    r = report(img, api)
    if a.command == "decls":
        return run_decls(a, img, json.loads(json.dumps(r)))
    g = r["glues"].values()
    typed = sum(1 for x in g if "params" in x)
    print(f"luabind: {len(r['registrations'])} registrations, {len(r['glues'])} glues, "
          f"{sum(1 for x in g if 'native' in x)} with a native, {typed} typed")
    if a.output:
        with open(a.output, "w", encoding="utf-8") as fh:
            json.dump(r, fh, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
