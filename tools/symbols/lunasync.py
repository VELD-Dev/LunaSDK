#!/usr/bin/env python3
"""Ghidra <-> decls/ + symbols/ synchronisation.

Usage:
  lunasync.py merge --game GAME --symbols SYMBOLS.yaml EXPORT.json
      Add what a Ghidra export (tools/ghidra/LunaExport.java) has and the
      repository lacks: declarations to decls/<game>/ (status named) and
      addresses to the symbol file. Existing declarations are never changed;
      an address that differs from the symbol file is reported, not
      overwritten. A function or global that cannot be translated (a type
      with no decls equivalent, no doc or evidence) is reported and skipped.
  lunasync.py plan --game GAME --symbols SYMBOLS.yaml -o PLAN.json
      What tools/ghidra/LunaImport.java applies to Ghidra: the name, address
      and comment of every named or verified declaration, and the vtable of
      every .fields class from the class table (SYMBOLS with -classes.csv).

Ghidra side conventions (docs/ghidra-sync.md):
  - exported: functions tagged LUNA, data with a bookmark of category LUNA;
  - a function in namespace N becomes `class: N` if N is a ClassNumber class
    (its first parameter, `this`, becomes `self`), else `N_Name`;
  - the plate comment holds the doc; paragraphs starting with `Evidence:`,
    `Status:` and `Hookable:` are the evidence, ignored, and `Hookable: no`.

Exit status: 0 ok, 1 something was skipped or conflicts, 2 usage.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass, field

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "tools", "declslint"))
sys.path.insert(0, os.path.join(ROOT, "tools", "headergen"))
import decls as D  # noqa: E402
import yaml  # noqa: E402

# Ghidra built-in type names -> decls scalars. `long`/`ulong` are left out:
# their size depends on the data organisation of the Ghidra language. Plain
# `undefined` (a type Ghidra has not worked out) has no equivalent either.
GHIDRA_SCALARS = {
    "void": "void", "bool": "bool8",
    "uchar": "u8", "byte": "u8", "undefined1": "u8", "char": "s8", "schar": "s8",
    "ushort": "u16", "word": "u16", "undefined2": "u16", "short": "s16",
    "uint": "u32", "dword": "u32", "undefined4": "u32", "int": "s32",
    "ulonglong": "u64", "qword": "u64", "undefined8": "u64", "longlong": "s64",
    "float": "float", "double": "double",
}
IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


@dataclass
class Report:
    added: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)


class Types:
    """Translates Ghidra type names to decls type spellings."""

    def __init__(self, d: D.Decls, known: D.Known):
        self.names = set(known.enums) | set(known.classes)
        self.names |= {s.name for s in d.structs} | {e.name for e in d.enums}
        self.class_names = known.class_names

    def base(self, name: str) -> str | None:
        if name in GHIDRA_SCALARS:
            return GHIDRA_SCALARS[name]
        if name in self.class_names:            # Ghidra namespace type of a class
            return name + "Settings"
        if name in self.names:
            return name
        return None

    def translate(self, text: str) -> str | None:
        """'MobyInstance *' -> 'MobyInstance*'; None if there is no equivalent.
        A pointer to an unknown type becomes void* (one level only)."""
        t = text.replace(" ", "")
        stars = len(t) - len(t.rstrip("*"))
        base = self.base(t.rstrip("*"))
        if base is None:
            return "void*" if stars == 1 else None
        if base == "void" and stars > 1:
            return None
        return base + "*" * stars


def parse_comment(text: str | None) -> tuple[str, str, bool]:
    """(doc, evidence, hookable) from a plate comment."""
    doc, evidence, hookable = [], [], True
    for para in re.split(r"\n\s*\n", (text or "").strip()):
        flat = " ".join(para.split())
        if not flat:
            continue
        key, _, rest = flat.partition(":")
        if key == "Evidence":
            evidence.append(rest.strip())
        elif key == "Hookable":
            hookable = rest.strip().lower() not in ("no", "false")
        elif key != "Status":
            doc.append(flat)
    return " ".join(doc), " ".join(evidence), hookable


def comment_for(doc: str, evidence: str, status: str, hookable: bool | None) -> str:
    parts = [doc, f"Evidence: {evidence}", f"Status: {status}"]
    if hookable is False:
        parts.append("Hookable: no")
    return "\n\n".join(p for p in parts if p)


def decls_name(name: str, namespace: str, class_names: set[str]) -> tuple[str | None, str]:
    """(class or None, decls name) for a Ghidra symbol."""
    ns = namespace.replace("::", "_") if namespace else ""
    if namespace in class_names:
        return namespace, name
    return None, f"{ns}_{name}" if ns else name


def q(s: str) -> str:
    """A YAML double-quoted scalar (JSON strings are valid YAML)."""
    return json.dumps(s, ensure_ascii=False)


def function_yaml(name: str, cls: str | None, sig: str, hookable: bool, doc: str, evidence: str) -> str:
    lines = [f"  - name: {name}"]
    if cls:
        lines.append(f"    class: {cls}")
    lines += [f"    status: named", f"    signature: {q(sig)}", f"    hookable: {str(hookable).lower()}",
              f"    doc: {q(doc)}", f"    evidence: {q(evidence)}"]
    return "\n".join(lines)


def global_yaml(name: str, type_: str, doc: str, evidence: str) -> str:
    return "\n".join([f"  - name: {name}", "    status: named", f"    type: {q(type_)}",
                      f"    doc: {q(doc)}", f"    evidence: {q(evidence)}"])


def symbol_yaml(e: dict) -> str:
    lines = [f"  - name: {e['name']}", f"    kind: {e['kind']}"]
    for k in ("opd", "code", "toc", "address"):
        if k in e:
            lines.append(f"    {k}: 0x{e[k]:08X}")
    if "first_insn" in e:
        lines.append(f"    first_insn: 0x{e['first_insn']:08X}")
    lines += ["    status: named", f"    evidence: {q(e['evidence'])}"]
    return "\n".join(lines)


def append_entries(text: str, key: str, blocks: list[str]) -> str:
    """Append list items to `key:`, the last top-level key of the file."""
    if not blocks:
        return text
    text = re.sub(rf"^{key}: *\[\] *$", f"{key}:", text, flags=re.M)
    if not re.search(rf"^{key}:", text, flags=re.M):
        text = text.rstrip("\n") + f"\n\n{key}:\n"
    return text.rstrip("\n") + "\n\n" + "\n\n".join(blocks) + "\n"


SYMBOL_KEYS = ("opd", "code", "toc", "first_insn")


def merge(export: dict, d: D.Decls, known: D.Known, symbols: dict
          ) -> tuple[list[str], list[str], list[str], Report]:
    """New functions.yaml items, globals.yaml items and symbol file items."""
    rep = Report()
    types = Types(d, known)
    funcs = {f.symbol: f for f in d.functions}
    globs = {g.name: g for g in d.globals}
    syms = {e.get("name"): e for e in symbols.get("symbols") or []}
    taken = set(funcs) | set(globs)
    new_f, new_g, new_s = [], [], []
    source = export.get("program", "Ghidra")

    for e in export.get("functions", []):
        cls, name = decls_name(e["name"], e.get("namespace", ""), types.class_names)
        symbol = f"{cls}::{name}" if cls else name
        where = f"function {symbol} ({e['code']:#x})"
        entry = {"name": symbol, "kind": "function", **{k: e[k] for k in SYMBOL_KEYS if k in e},
                 "evidence": f"Ghidra export of {source}: .opd descriptor {{{e['code']:#x}, TOC}}"}
        if not IDENT.fullmatch(name):
            rep.skipped.append(f"{where}: {name!r} is not a C++ identifier")
            continue
        if any(k not in e for k in ("opd", "code", "toc")):
            rep.skipped.append(f"{where}: no .opd descriptor found")
            continue
        if symbol not in funcs:
            if symbol in taken:
                rep.skipped.append(f"{where}: the name is already a global")
                continue
            doc, evidence, hookable = parse_comment(e.get("comment"))
            if not doc or not evidence:
                rep.skipped.append(f"{where}: the plate comment needs a doc and an 'Evidence:' paragraph")
                continue
            ret = types.translate(e.get("return", ""))
            params: list[str] = []
            bad = [] if ret else [f"return {e.get('return')!r}"]
            for i, p in enumerate(e.get("params", [])):
                t = types.translate(p["type"])
                pname = "self" if cls and i == 0 else p["name"]
                if t is None:
                    bad.append(f"{p['name']} {p['type']!r}")
                elif not IDENT.fullmatch(pname):
                    bad.append(f"parameter name {pname!r}")
                params.append(f"{t} {pname}")
            if cls and not (params and params[0].split()[0].endswith("*")):
                bad.append("a class function takes `this` (a pointer) first")
            if bad:
                rep.skipped.append(f"{where}: no decls equivalent for {', '.join(bad)}")
                continue
            if hookable and "first_insn" not in e:
                rep.skipped.append(f"{where}: hookable but no first instruction")
                continue
            new_f.append(function_yaml(name, cls, f"{ret} ({', '.join(params)})", hookable, doc, evidence))
            taken.add(symbol)
            rep.added.append(f"decls: {symbol}")
        old = syms.get(symbol)
        if old is None:
            new_s.append(symbol_yaml(entry))
            rep.added.append(f"symbols: {symbol}")
        else:
            diff = [k for k in SYMBOL_KEYS if k in old and k in e and old[k] != e[k]]
            if diff:
                rep.conflicts.append(f"{where}: {', '.join(f'{k} {old[k]:#x} in the symbol file' for k in diff)}")

    for e in export.get("globals", []):
        _, name = decls_name(e["name"], e.get("namespace", ""), set())
        where = f"global {name} ({e['address']:#x})"
        if not IDENT.fullmatch(name):
            rep.skipped.append(f"{where}: {name!r} is not a C++ identifier")
            continue
        if name not in globs:
            if name in taken:
                rep.skipped.append(f"{where}: the name is already a function")
                continue
            doc, evidence, _ = parse_comment(e.get("comment"))
            t = types.translate(e.get("type", ""))
            if not doc or not evidence:
                rep.skipped.append(f"{where}: the comment needs a doc and an 'Evidence:' paragraph")
                continue
            if t is None or t == "void":
                rep.skipped.append(f"{where}: no decls equivalent for type {e.get('type')!r}")
                continue
            new_g.append(global_yaml(name, t, doc, evidence))
            taken.add(name)
            rep.added.append(f"decls: {name}")
        old = syms.get(name)
        if old is None:
            new_s.append(symbol_yaml({"name": name, "kind": "global", "address": e["address"],
                                      "evidence": f"Ghidra export of {source}"}))
            rep.added.append(f"symbols: {name}")
        elif old.get("address") != e["address"]:
            rep.conflicts.append(f"{where}: address {old.get('address'):#x} in the symbol file")
    return new_f, new_g, new_s, rep


def plan(d: D.Decls, symbols: dict) -> dict:
    """Names, addresses and comments for LunaImport.java."""
    syms = {e.get("name"): e for e in symbols.get("symbols") or []}
    out = {"functions": [], "globals": []}
    for f in d.functions:
        s = syms.get(f.symbol)
        if f.status == "unknown" or not s or "code" not in s:
            continue
        out["functions"].append({"name": f.symbol, "code": s["code"],
                                 "comment": comment_for(f.doc, f.evidence, f.status, f.hookable)})
    for g in d.globals:
        s = syms.get(g.name)
        if g.status == "unknown" or not s or "address" not in s:
            continue
        out["globals"].append({"name": g.name, "address": s["address"],
                               "comment": comment_for(g.doc, g.evidence, g.status, None)})
    return out


def read_class_table(path: str) -> dict[int, tuple[int, int, int]]:
    """number -> (parent or -1, size, vtable) from a <version>-classes.csv."""
    table = {}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if line.startswith("#") or line.startswith("number") or not line.strip():
                continue
            number, parent, size, vtable = (int(x, 0) for x in line.strip().split(","))
            table[number] = (parent, size, vtable)
    return table


def class_plan(table: dict[int, tuple[int, int, int]], names: dict[int, str],
               slots: dict[int, int] | None = None) -> list[dict]:
    """The classes with a name and a vtable, with their parent's vtable (0 if
    none) and their slot count (0 if not declared)."""
    out = []
    for number, (parent, size, vtable) in sorted(table.items()):
        if number not in names or not vtable:
            continue
        pv = table.get(parent, (0, 0, 0))[2] if parent >= 0 else 0
        out.append({"number": number, "name": names[number], "size": size, "vtable": vtable,
                    "parent": parent, "parent_name": names.get(parent, ""), "parent_vtable": pv,
                    "slots": (slots or {}).get(number, 0)})
    return out


def slot_plan(d: D.Decls, symbols: dict, table: dict[int, tuple[int, int, int]],
              names: dict[int, str]) -> list[dict]:
    """Every vtable slot function of decls/ with its code address, slot, the
    classes that have it, and the slot's name when one of their ancestors
    names it (types.yaml `vtables`, `names`) and they all agree."""
    vt = {v.cls: v for v in d.vtables}
    syms = {e.get("name"): e for e in symbols.get("symbols") or []}

    def slot_name(c: int, slot: int) -> str:
        while c >= 0:
            if c in vt and slot in vt[c].names:
                return vt[c].names[slot]
            c = table.get(c, (-1,))[0]
        return ""

    out = []
    for f in d.functions:
        s = syms.get(f.symbol)
        if f.slot is None or not s or "code" not in s:
            continue
        found = {slot_name(c, f.slot) for c in f.classes}
        out.append({"code": s["code"], "decl": f.symbol, "status": f.status, "slot": f.slot,
                    "classes": [names.get(c, f"Class_0x{c:X}") for c in f.classes],
                    "name": found.pop() if len(found) == 1 else ""})
    return out


def class_names_for(game: str) -> dict[int, str]:
    """number -> ClassNumber name (classes.h), for the .fields classes."""
    import headergen as H
    gen = H.class_generator(game)
    gen.generate()
    return {lay.cls.number: lay.struct[:-len("Settings")] for lay in gen.layouts.values()}


def known_for(game: str) -> D.Known:
    import headergen as H
    gen = H.class_generator(game)
    gen.generate()
    return H.known_from(gen)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("merge", "plan"):
        p = sub.add_parser(name)
        p.add_argument("--game", required=True)
        p.add_argument("--symbols", required=True)
        if name == "merge":
            p.add_argument("export")
        else:
            p.add_argument("-o", "--output", required=True)
    args = ap.parse_args(argv)

    directory = os.path.join(ROOT, "decls", args.game)
    d, issues = D.load(directory)
    if issues:
        for i in issues:
            print(i, file=sys.stderr)
        print("lunasync: fix decls/ first (tools/declslint)", file=sys.stderr)
        return 1
    with open(args.symbols, encoding="utf-8") as fh:
        sym_text = fh.read()
    symbols = yaml.load(sym_text, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader)) or {}

    if args.cmd == "plan":
        out = plan(d, symbols)
        table_path = args.symbols[:-len(".yaml")] + "-classes.csv"
        if os.path.exists(table_path):
            table, names = read_class_table(table_path), class_names_for(args.game)
            out["classes"] = class_plan(table, names, {v.cls: v.slots for v in d.vtables})
            out["slots"] = slot_plan(d, symbols, table, names)
        with open(args.output, "w", encoding="utf-8") as fh:
            json.dump(out, fh, indent=1)
            fh.write("\n")
        return 0

    with open(args.export, encoding="utf-8") as fh:
        export = json.load(fh)
    new_f, new_g, new_s, rep = merge(export, d, known_for(args.game), symbols)
    for name, key, blocks in (("functions.yaml", "functions", new_f), ("globals.yaml", "globals", new_g)):
        if blocks:
            path = os.path.join(directory, name)
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(append_entries(text, key, blocks))
    if new_s:
        with open(args.symbols, "w", encoding="utf-8") as fh:
            fh.write(append_entries(sym_text, "symbols", new_s))
    for line in rep.added:
        print(f"added     {line}")
    for line in rep.skipped:
        print(f"skipped   {line}")
    for line in rep.conflicts:
        print(f"conflict  {line}")
    print(f"lunasync: {len(rep.added)} added, {len(rep.skipped)} skipped, {len(rep.conflicts)} conflict(s); "
          "run tools/declslint/declslint.py and tools/headergen/headergen.py next", file=sys.stderr)
    return 1 if rep.skipped or rep.conflicts else 0


if __name__ == "__main__":
    sys.exit(main())
