#!/usr/bin/env python3
"""Declare the classes of the game's class table that the .fields miss.

Usage: skeletons.py classes --game GAME --symbols SYMBOL_FILE [--check]
       skeletons.py vtables --game GAME --symbols SYMBOL_FILE --elf EBOOT.elf [--check]

Reads the class table next to the symbol file (<symbol file minus .yaml>-classes.csv)
and appends to decls/<game>/types.yaml, section `classes`, one skeleton per
class that has neither a .fields entry nor a skeleton yet:

  - { number: 0x1FD, status: unknown, parent: 0x47, size: 0x160 }

Existing entries are never modified: a skeleton that was given a name or a
doc keeps it. The tool reports skeletons that disagree with the table and
skeletons the .fields now describe (remove those by hand). --check changes
nothing and exits 1 if something would be added or is reported.
See docs/decls-format.md ("Skeletons of undocumented classes").

`vtables` measures the vtable of every class of the table (docs/decls-format.md,
"Vtables": entries are function descriptors {code, game TOC}, up to the first
word that is not one, with two corrections) and appends what is missing:
- types.yaml, `vtables`: `{ class: 0x337, status: named, slots: 58, ... }`;
- functions.yaml: each function a class has in its vtable without inheriting
  it, as `{ name: sub_<code>, status: unknown, signature: raw, slot: N,
  classes: [...] }`;
- the symbol file: their opd, code, toc, first_insn and shortest unique
  signature (tools/symbols/ppcsig.py), status named.
"""

from __future__ import annotations

import argparse
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "tools", "declslint"))
sys.path.insert(0, os.path.join(ROOT, "tools", "headergen"))
import decls as D  # noqa: E402
import lunasync as S  # noqa: E402


def hx(n: int) -> str:
    return f"0x{n:X}"


def class_table_path(symbols: str) -> str:
    return symbols[:-len(".yaml")] + "-classes.csv"


def insert_entries(text: str, key: str, lines: list[str]) -> str:
    """Add list items at the end of the top-level section `key`, creating it
    at the end of the file if missing. Other sections are left as they are."""
    if not lines:
        return text
    text = re.sub(rf"^{key}: *\[\] *$", f"{key}:", text, flags=re.M)
    m = re.search(rf"^{key}:[^\n]*\n", text, flags=re.M)
    if not m:
        return text.rstrip("\n") + f"\n\n{key}:\n" + "\n".join(lines) + "\n"
    nxt = re.search(r"^\S", text[m.end():], flags=re.M)
    end = m.end() + nxt.start() if nxt else len(text)
    head, tail = text[:end].rstrip("\n"), text[end:]
    return head + "\n" + "\n".join(lines) + "\n" + ("\n" + tail if tail else "")


def skeleton_line(number: int, parent: int, size: int) -> str:
    p = f", parent: {hx(parent)}" if parent >= 0 else ""
    return f"  - {{ number: {hx(number)}, status: unknown{p}, size: {hx(size)} }}"


def plan_classes(table: dict[int, tuple[int, int, int]], fields: set[int], declared: list[D.Skeleton]
                 ) -> tuple[list[str], list[str]]:
    """New `classes` items, and problems with the existing ones."""
    have = {k.number: k for k in declared}
    problems = []
    for k in declared:
        if k.number in fields:
            problems.append(f"class {hx(k.number)}: now in the .fields, remove its skeleton")
        elif k.number not in table:
            problems.append(f"class {hx(k.number)}: not in the class table")
        else:
            parent, size, _ = table[k.number]
            if (k.parent if k.parent is not None else -1) != parent or k.size != size:
                problems.append(f"class {hx(k.number)}: table says parent {hx(parent) if parent >= 0 else 'none'}, "
                                f"size {hx(size)}")
    new = [skeleton_line(n, p, s) for n, (p, s, _) in sorted(table.items()) if n not in fields and n not in have]
    return new, problems


VTABLE_EVIDENCE = "Slot count measured in the EBOOT by tools/symbols/skeletons.py (docs/decls-format.md, Vtables)."


class Image:
    """Read-only view of the EBOOT for vtable measurement."""

    def __init__(self, elf, toc: int):
        import lunasym
        self.elf, self.toc, self.read = elf, toc, lambda a: lunasym.read_word(elf, a)
        self.refs: set[int] = set()
        for seg in elf.segments:
            if seg.flags & 1:          # PF_X: code holds no data words
                continue
            data = seg.data
            for off in range(0, len(data) - 3, 4):
                self.refs.add(int.from_bytes(data[off:off + 4], "big"))

    def is_code(self, a: int | None) -> bool:
        return a is not None and any(seg.flags & 1 and seg.contains(a) for seg in self.elf.segments)

    def is_descriptor(self, a: int | None) -> bool:
        return a is not None and a % 8 == 0 and self.is_code(self.read(a)) and self.read(a + 4) == self.toc


def measure(img: Image, table: dict[int, tuple[int, int, int]]) -> tuple[dict[int, list[int]], list[str]]:
    """class number -> vtable entries (descriptor addresses), for every class
    with a vtable; and notes on the corrections applied."""
    starts = {v for _, _, v in table.values() if v}
    raw: dict[int, list[int]] = {}
    for n, (_, _, v) in table.items():
        if not v:
            continue
        entries = []
        while True:
            a = v + 4 * len(entries)
            if entries and a in starts:
                break
            w = img.read(a)
            if not img.is_descriptor(w):
                break
            entries.append(w)
        raw[n] = entries
    notes = []

    def ancestor(n: int) -> int | None:
        p = table[n][0]
        while p >= 0 and p in table and p not in raw:
            p = table[p][0]
        return p if p >= 0 and p in raw else None

    # A last entry that the program references on its own and that is
    # followed by a zero word starts a table of {function, 0} member-function
    # pointers placed right after the vtable.
    for n, entries in raw.items():
        a = ancestor(n)
        inherited = len(raw[a]) if a is not None else 0
        last = len(entries) - 1
        at = table[n][2] + 4 * last
        if last >= max(inherited, 1) and at in img.refs and img.read(at + 4) == 0:
            raw[n] = entries[:last]
            notes.append(f"class {hx(n)}: last entry at {hx(at)} is referenced and followed by 0: "
                         f"member-function pointer table, not a slot")
    # A child's vtable starts with all of its parent's slots.
    children: dict[int, list[int]] = {}
    for n in raw:
        a = ancestor(n)
        if a is not None:
            children.setdefault(a, []).append(n)
    done: set[int] = set()

    def bound(n: int) -> int:
        if n not in done:
            done.add(n)
            m = min([bound(c) for c in children.get(n, [])], default=len(raw[n]))
            if m < len(raw[n]):
                notes.append(f"class {hx(n)}: {len(raw[n])} entries, but a child has {m}: kept {m}")
                raw[n] = raw[n][:m]
        return len(raw[n])

    for n in sorted(raw):
        bound(n)
    for n in sorted(raw):
        a = ancestor(n)
        if a is not None and raw[n][:len(raw[a])] != raw[a][:len(raw[n])] and len(raw[n]) < len(raw[a]):
            notes.append(f"class {hx(n)}: shorter than its parent {hx(a)}")
    return raw, notes


def own_slots(raw: dict[int, list[int]], table: dict[int, tuple[int, int, int]]) -> dict[int, list[tuple[int, int]]]:
    """class -> [(slot, descriptor)] for the entries it does not inherit."""
    out = {}
    for n, entries in raw.items():
        p = table[n][0]
        while p >= 0 and p in table and p not in raw:
            p = table[p][0]
        base = raw.get(p, []) if p >= 0 else []
        out[n] = [(i, d) for i, d in enumerate(entries) if i >= len(base) or base[i] != d]
    return out


def symbol_block(name: str, opd: int, code: int, toc: int, first: int, sig: str | None, slot: int) -> str:
    lines = [f"  - name: {name}", "    kind: function", f"    opd: 0x{opd:08X}", f"    code: 0x{code:08X}",
             f"    toc: 0x{toc:08X}", f"    first_insn: 0x{first:08X}"]
    if sig:
        lines.append(f'    signature: "{sig}"')
    lines += ["    status: named", f'    evidence: "vtable slot {slot} (tools/symbols/skeletons.py vtables)"']
    return "\n".join(lines)


def plan_vtables(img: Image, table, d: D.Decls, symbols: dict, sign=None):
    """New types.yaml `vtables` items, functions.yaml items, symbol file
    blocks, and problems/notes."""
    raw, notes = measure(img, table)
    have_vt = {v.cls for v in d.vtables}
    problems = []
    for v in d.vtables:
        if v.cls in raw and v.slots != len(raw[v.cls]):
            problems.append(f"vtable {hx(v.cls)}: declared {v.slots} slots, measured {len(raw[v.cls])}")
    new_vt = [f"  - {{ class: {hx(n)}, status: named, slots: {len(e)}, evidence: \"{VTABLE_EVIDENCE}\" }}"
              for n, e in sorted(raw.items()) if e and n not in have_vt]
    by_desc: dict[int, tuple[set[int], set[int]]] = {}
    for n, own in own_slots(raw, table).items():
        for slot, desc in own:
            slots, classes = by_desc.setdefault(desc, (set(), set()))
            slots.add(slot)
            classes.add(n)
    funcs = {f.name: f for f in d.functions}
    syms = symbols.get("symbols") or []
    by_opd = {e.get("opd"): e.get("name") for e in syms if e.get("kind") == "function"}
    new_f, new_s = [], []
    for desc in sorted(by_desc, key=lambda x: img.read(x)):
        slots, classes = by_desc[desc]
        code = img.read(desc)
        name = f"sub_{code:X}"
        if len(slots) > 1:
            problems.append(f"{name}: in slots {sorted(slots)}; not declared")
            continue
        slot = next(iter(slots))
        cl = ", ".join(hx(c) for c in sorted(classes))
        if desc in by_opd and by_opd[desc] != name:
            notes.append(f"{name}: already in the symbol file as {by_opd[desc]}")
            continue
        f = funcs.get(name)
        if f is not None:
            if f.slot != slot or sorted(f.classes) != sorted(classes):
                problems.append(f"{name}: declared slot {f.slot} classes {f.classes}, measured slot {slot} [{cl}]")
            continue
        new_f.append(f"  - {{ name: {name}, status: unknown, signature: raw, slot: {slot}, classes: [{cl}] }}")
        if desc not in by_opd:
            new_s.append(symbol_block(name, desc, code, img.toc, img.read(code), sign(code) if sign else None, slot))
    return new_vt, new_f, new_s, problems, notes


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("command", choices=["classes", "vtables"])
    ap.add_argument("--elf", help="the EBOOT the symbol file describes (vtables)")
    ap.add_argument("--no-signatures", action="store_true", help="vtables: skip the signatures (faster)")
    ap.add_argument("--game", required=True)
    ap.add_argument("--symbols", required=True, help="symbol file; the class table sits next to it")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)

    table = S.read_class_table(class_table_path(a.symbols))
    directory = os.path.join(ROOT, "decls", a.game)
    d, issues = D.load(directory)
    if issues:
        for i in issues:
            print(i, file=sys.stderr)
        return 1
    if a.command == "vtables":
        return run_vtables(a, table, directory, d)
    import headergen as H
    fields = set(H.class_generator(a.game).fields_numbers)
    new, problems = plan_classes(table, fields, d.classes)
    for p in problems:
        print(f"skeletons: {p}")
    print(f"skeletons: {len(new)} class(es) to add, {len(d.classes)} already declared")
    if a.check:
        return 1 if new or problems else 0
    path = os.path.join(directory, "types.yaml")
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(insert_entries(text, "classes", new))
    return 1 if problems else 0


def run_vtables(a, table, directory: str, d: D.Decls) -> int:
    import yaml
    import lunasym
    import ppcsig
    if not a.elf:
        print("skeletons: vtables needs --elf", file=sys.stderr)
        return 2
    elf, sha1 = lunasym.load_elf(a.elf)
    with open(a.symbols, encoding="utf-8") as fh:
        sym_text = fh.read()
    symbols = yaml.load(sym_text, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader)) or {}
    if str(symbols.get("eboot_sha1", "")).lower() != sha1:
        print(f"skeletons: {a.elf} is not the EBOOT of {a.symbols}", file=sys.stderr)
        return 1
    toc = next(e["toc"] for e in symbols["symbols"] if e.get("kind") == "function" and e.get("toc"))
    img = Image(elf, toc)
    sign = None
    if not a.no_signatures and not a.check:
        code = ppcsig.Code.from_elf(elf)
        sign = lambda addr: ppcsig.make(code, addr)   # noqa: E731
    new_vt, new_f, new_s, problems, notes = plan_vtables(img, table, d, symbols, sign)
    for n in notes:
        print(f"skeletons: note: {n}")
    for p in problems:
        print(f"skeletons: {p}")
    print(f"skeletons: {len(new_vt)} vtable(s), {len(new_f)} function(s), {len(new_s)} symbol(s) to add")
    if a.check:
        return 1 if new_vt or new_f or problems else 0
    for name, key, lines in (("types.yaml", "vtables", new_vt), ("functions.yaml", "functions", new_f)):
        path = os.path.join(directory, name)
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(insert_entries(text, key, lines))
    if new_s:
        with open(a.symbols, "w", encoding="utf-8") as fh:
            fh.write(insert_entries(sym_text, "symbols", [""] + new_s[:1] + ["\n" + b for b in new_s[1:]]))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
