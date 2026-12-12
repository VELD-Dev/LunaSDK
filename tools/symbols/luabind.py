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
        if m and pending_ut:
            utypes.setdefault(pending_ut[-1], set()).add(m.group(1))

    t = img.track(glue, on_call, on_const)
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
    sig = signature(calls[n], args, utypes, events, n, L)
    res.update(sig)
    return res


def _copies(copy: tuple, off: int) -> bool:
    """Whether a tolua_copy takes the buffer at stack offset off, or what was read from it."""
    if copy[1] == ("stack", off):
        return True
    return any(isinstance(x, tuple) and x[0] == "stackval" and off <= x[1] < off + (copy[2] or 0)
               for x in copy[3])


def _only(v):
    """v itself, or the one value v is a rotation/extension of (clrldi, extsw)."""
    while isinstance(v, tuple) and v[0] == "op" and v[1] in ("rot", "logic") and len(v) == 3:
        v = v[2]
    return v


def _has(v, leaf) -> bool:
    return leaf in F.leaves(v)


def _loads_of(v, idx: int) -> list[tuple[int, int]]:
    """(offset, size) of the loads from usertype argument idx that v is made of."""
    return sorted({(x[2], x[3]) for x in F.leaves(v)
                   if isinstance(x, tuple) and x[0] == "load" and x[1] == ("arg", "usertype", idx)})


def signature(call: F.Call, args: dict[int, str], utypes: dict[int, set[str]], events, n: int, L) -> dict:
    """Map the Lua arguments to the native's parameter registers, in order."""
    params: list[dict] = []
    slot, fpr = 3, 1
    ret: dict | None = None
    # A struct returned by value: r3 points into the glue's frame, and that
    # buffer is later copied and pushed as a usertype.
    r3 = _only(call.gpr[3])
    if isinstance(r3, tuple) and r3[0] == "stack":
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
        if slot > 10:
            return {"problem": "more than 8 parameter registers"}
        g = call.gpr[slot]
        if _only(g) == L:
            params.append({"lua": None, "type": "lua_State"})
            slot += 1
            continue
        j = remaining[0]
        kind = args[j]
        ref = _only(g)
        if isinstance(ref, tuple) and ref[0] == "stack" and ref[1] in call.stack \
                and _has(call.stack[ref[1]][0], ("arg", kind, j)):
            # By reference: the glue stores the argument in its frame and passes
            # the slot (tolua++ in/out parameters, pushed back after the call).
            v, size = call.stack[ref[1]]
            t = "int" if kind == "number" and any(x[:2] == ("op", "toint") for x in [v] if isinstance(x, tuple)) \
                else kind
            if kind == "usertype":
                loads = _loads_of(v, j)
                if not loads:
                    return {"problem": f"Lua argument {j} (usertype) by reference: unknown contents"}
                params.append({"lua": j, "type": "usertype&", "size": max(o + n for o, n in loads)})
            else:
                params.append({"lua": j, "type": t + "&", "size": size})
            slot += 1
            remaining.pop(0)
            continue
        if kind == "number":
            fv = call.fpr.get(fpr)
            if fpr <= 13 and fv is not None and _has(fv, ("arg", "number", j)) \
                    and not any(isinstance(x, tuple) and x[:2] == ("op", "toint") for x in [fv]):
                params.append({"lua": j, "type": "float"})
                fpr, slot = fpr + 1, slot + 1
            elif _has(g, ("arg", "number", j)):
                params.append({"lua": j, "type": "int"})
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
                if not loads:
                    return {"problem": f"Lua argument {j} (usertype) does not reach r{slot}"}
                k = slot + 1
                while k <= 10 and _loads_of(call.gpr[k], j):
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
            ret = {"kind": "int"}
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
                 "push and 'Invalid ... parameter.' strings; size: the bytes the glues copy or pass by value.")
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
            c = SCALAR[base]
            if t != base:
                c = {"int": "s32", "float": "float", "value": "s32"}[base] + "*"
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
        ret = {"void": "void", "float": "float", "int": "s32", "bool": "bool"}[kind]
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
            f'    doc: "The Lua usertype {n}, by value: {size} bytes, contents not declared."',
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
    for p in problems:
        print(f"luabind: {p}")
    print(f"luabind: {len(structs)} type(s), {len(functions)} function(s), {len(symbols)} symbol(s) to add")
    if a.check:
        return 1 if structs or functions else 0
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
