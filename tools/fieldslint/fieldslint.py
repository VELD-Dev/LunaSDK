#!/usr/bin/env python3
"""Lint ReLunacy .fields files.

Usage: fieldslint.py [--known FILE] [--werror] [-q] FILE.fields...

Reports, GCC style (path:line: severity: message [rule]):

errors    syntax, unknown-type, duplicate-class, duplicate-enum, duplicate-field,
          self-inheritance, cyclic-inheritance, overlap, component-crossing,
          parent-overlap, parent-retype, misaligned, class-number, out-of-size,
          enum-entry, bad-default
warnings  undeclared-parent, parent-repeat, undocumented-type, possible-bool32

With --class-table FILE.fields=TABLE.csv (the game's class table, dumped from
the EBOOT by tools/ghidra/LunaClassTable.java), that file is also checked
against the game:

errors    table-parent (the parent differs from the game's), table-unknown (the
          class number is not registered), table-size (a field ends past the
          instance size)

--missing-classes prints, for each table, the registered classes the .fields
do not declare, as empty declarations to report to ReLunacy.

The .fields are incomplete by design: they describe the classes ReLunacy has
documented, not every class of the game. A parent missing from the file is
therefore a gap to fill from the EBOOT's class table (phase 3 skeletons in
decls/), not a mistake in the file; it is a warning, and the inherited-field
checks stop at it.

A field inside a component is that embedded object's member, as in ReLunacy
(ClassFields.KeyOf: "both are kept, the object first"); only a field crossing
the component's edge is reported. A child redeclaring an inherited field with
another type is an error, because the generated headers embed the parent as
the first member and cannot retype its bytes; an identical redeclaration is a
warning.

--known FILE lists issues accepted until they are fixed upstream (one
"<file> <rule> <key>" per line, # comments). Known errors do not fail the run;
a known issue no longer found does, so the list is kept current. Exit status:
0 clean, 1 new errors (or warnings with --werror) or stale known issues,
2 usage error.
"""

from __future__ import annotations

import argparse
import dataclasses
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fields as F  # noqa: E402

ERROR, WARNING = "error", "warning"


@dataclasses.dataclass
class Diagnostic:
    path: str
    line: int
    severity: str
    rule: str
    key: str        # stable identity for --known (no line numbers)
    message: str

    def format(self) -> str:
        return f"{self.path}:{self.line}: {self.severity}: {self.message} [{self.rule}]"

    def known_id(self) -> tuple[str, str, str]:
        return os.path.basename(self.path), self.rule, self.key


def hx(n: int) -> str:
    return f"0x{n:X}"


def alignment(ftype: F.FieldType) -> int:
    """u16 on 2, u32/float/reference on 4 (plan, PPC64 constraints); an enum by
    its size; components and bytes have no requirement."""
    if ftype.kind == "component":
        return 1
    return ftype.length if ftype.length in (2, 4) else 1


def documented_types(ff: F.FieldsFile, directory: str) -> set[str] | None:
    """Type words the syntax header documents: the file's own "types:" block, or
    the one of the file its header says it shares the syntax with."""
    header = ff.header
    if not any("types:" in h for h in header):
        ref = next((m.group(1) for h in header
                    if (m := re.search(r"Same syntax as (\S+\.fields)", h))), None)
        if ref is None:
            return None
        path = os.path.join(directory, ref)
        if not os.path.exists(path):
            return None
        header = F.load(path).header
    words: set[str] = set()
    inside = False
    for h in header:
        body = h.lstrip("#").strip()
        if "types:" in body:
            inside = True
            body = body.split("types:", 1)[1]
        elif inside and (body.startswith("enum ") or body.startswith("class ") or not body):
            break
        if inside:
            words.update(re.findall(r"[A-Za-z_][A-Za-z0-9_]*\(?", body))
    return words or None


def type_documented(ftype: F.FieldType, words: set[str]) -> bool:
    if ftype.kind == "component":
        return "component(" in words
    if ftype.kind == "enum":
        return "enum" in words
    if ftype.kind == "ptr":
        return "ptr" in words
    if ftype.kind == "reflist":
        return "list" in words
    base = ftype.spelling
    return base in words


@dataclasses.dataclass
class TableClass:
    number: int
    parent: int | None
    size: int
    vtable: int


def read_class_table(path: str) -> dict[int, TableClass]:
    """number,parent,size,vtable rows (hex), # comments; parent -1 = none."""
    table: dict[int, TableClass] = {}
    with open(path, encoding="utf-8") as fh:
        rows = [line for line in fh if line.strip() and not line.lstrip().startswith("#")]
    if not rows or rows[0].strip() != "number,parent,size,vtable":
        raise ValueError(f"{path}: expected the header 'number,parent,size,vtable'")
    for n, line in enumerate(rows[1:], start=2):
        cols = [c.strip() for c in line.split(",")]
        values = [F.parse_number(c) for c in cols] if len(cols) == 4 else []
        if len(values) != 4 or any(v is None for v in values):
            raise ValueError(f"{path}: unreadable row '{line.rstrip()}'")
        number, parent, size, vtable = values
        table[number] = TableClass(number, None if parent == -1 else parent, size, vtable)
    return table


def lint(ff: F.FieldsFile, directory: str,
         table: dict[int, TableClass] | None = None) -> list[Diagnostic]:
    out: list[Diagnostic] = []

    def report(line, severity, rule, key, message):
        out.append(Diagnostic(ff.path, line, severity, rule, key, message))

    for p in ff.problems:
        report(p.line, ERROR, p.rule, f"text:{p.message.replace(' ', '_')}", p.message)
    # Stable keys for parser problems that name a class or enum.
    for d in out:
        if d.rule == "duplicate-class":
            d.key = re.search(r"class (0x[0-9A-F]+)", d.message).group(1)
        elif d.rule == "duplicate-enum":
            d.key = re.search(r"enum (\S+)", d.message).group(1)

    # Enums.
    for e in ff.enums.values():
        seen: dict[str, int] = {}
        limit = 1 << (8 * e.size)
        for name, value, line in e.entries:
            if name in seen:
                report(line, ERROR, "enum-entry", f"{e.name}.{name}",
                       f"enum {e.name}: entry {name} repeated (first at line {seen[name]})")
            seen.setdefault(name, line)
            if not 0 <= value < limit and not (value < 0 and value >= -(limit >> 1)):
                report(line, ERROR, "enum-entry", f"{e.name}.{name}",
                       f"enum {e.name}: value {value} of {name} does not fit {e.size_spelling}")

    words = documented_types(ff, directory)

    for cls in ff.class_decls:
        c = hx(cls.number)
        # Inheritance.
        if cls.parent is not None:
            if cls.parent == cls.number:
                report(cls.line, ERROR, "self-inheritance", c, f"class {c} inherits from itself")
            elif cls.parent not in ff.classes:
                game = table.get(cls.parent) if table else None
                hint = (f"; game: parent {hx(game.parent) if game.parent is not None else 'none'}, "
                        f"size {hx(game.size)}") if game else ""
                report(cls.line, WARNING, "undeclared-parent", f"{c}:{hx(cls.parent)}",
                       f"class {c}: parent {hx(cls.parent)} is not in the .fields "
                       f"(to fill from the class table; inherited fields not checked{hint})")
            else:
                seen_chain = [cls.number]
                current = cls.parent
                while current is not None and current in ff.classes:
                    if current in seen_chain:
                        report(cls.line, ERROR, "cyclic-inheritance", c,
                               f"class {c}: inheritance loops ({' -> '.join(hx(x) for x in seen_chain + [current])})")
                        break
                    seen_chain.append(current)
                    nxt = ff.classes[current].parent
                    current = None if nxt == current else nxt

        own = sorted(cls.fields, key=lambda f: (f.offset, not f.is_component))
        comps = [f for f in own if f.is_component]
        plain = [f for f in own if not f.is_component]

        # Per-field checks.
        for f in own:
            where = f"class {c} [{hx(f.offset)}, {f.type.spelling}]"
            key = f"{c}+{hx(f.offset)}"
            if f.type.kind == "enum" and f.type.name not in ff.enums:
                report(f.line, ERROR, "unknown-type", key,
                       f"{where}: '{f.type.name}' is neither a type nor a declared enum "
                       f"(ReLunacy reads it as a 4-byte enum)")
            elif words is not None and not type_documented(f.type, words):
                report(f.line, WARNING, "undocumented-type", key,
                       f"{where}: type '{f.type.spelling}' is accepted by ReLunacy but missing "
                       f"from the documented type list of the syntax header")
            if f.offset < 4:
                report(f.line, ERROR, "class-number", key,
                       f"{where}: bytes 0x0-0x3 hold the class number")
            if f.offset % alignment(f.type):
                report(f.line, ERROR, "misaligned", key,
                       f"{where}: a {f.type.length}-byte field must be {alignment(f.type)}-byte aligned")
            if cls.size is not None and f.end > cls.size:
                report(f.line, ERROR, "out-of-size", key,
                       f"{where}: ends at {hx(f.end)}, past the class size {hx(cls.size)}")
            if f.default is not None:
                if f.type.kind == "enum" and f.type.name in ff.enums:
                    names = {n for n, _, _ in ff.enums[f.type.name].entries}
                    if f.default not in names and F.parse_number(f.default) is None:
                        report(f.line, ERROR, "bad-default", key,
                               f"{where}: default '{f.default}' is not an entry of {f.type.name}")
                elif f.type.kind in ("u8", "u16", "u32", "s32", "bool", "text", "sound", "effect",
                                     "mobyclass"):
                    if F.parse_number(f.default) is None:
                        report(f.line, ERROR, "bad-default", key, f"{where}: default '{f.default}' is not a number")
                elif f.type.kind == "float":
                    try:
                        float(f.default)
                    except ValueError:
                        report(f.line, ERROR, "bad-default", key, f"{where}: default '{f.default}' is not a number")
            if (f.type.spelling == "bool" and f.offset % 4 == 3
                    and not any(g is not f and g.offset < f.offset and g.end > f.offset - 3 for g in own)):
                report(f.line, WARNING, "possible-bool32", key,
                       f"{where}: a bool alone on the last byte of a word is probably the low byte of a bool32 "
                       f"at {hx(f.offset - 3)}")

        # Duplicates and overlaps within the class.
        for i, a in enumerate(own):
            for b in own[i + 1:]:
                if b.offset >= a.end and not (b.offset == a.offset):
                    break
                if a.offset == b.offset and a.is_component == b.is_component:
                    report(b.line, ERROR, "duplicate-field", f"{c}+{hx(b.offset)}",
                           f"class {c}: field at {hx(b.offset)} declared twice (line {a.line}); "
                           f"ReLunacy keeps the later one")
                    continue
                if not (a.offset < b.end and b.offset < a.end):
                    continue
                if a.is_component or b.is_component:
                    k, m = (a, b) if a.is_component else (b, a)
                    if m.offset < k.offset or m.end > k.end:
                        report(m.line, ERROR, "component-crossing", f"{c}+{hx(m.offset)}",
                               f"class {c}: [{hx(m.offset)}, {m.type.spelling}] crosses the edge of the "
                               f"component at {hx(k.offset)} (ends at {hx(k.end)})")
                    continue
                report(b.line, ERROR, "overlap", f"{c}+{hx(a.offset)}+{hx(b.offset)}",
                       f"class {c}: [{hx(b.offset)}, {b.type.spelling}] overlaps "
                       f"[{hx(a.offset)}, {a.type.spelling}] (line {a.line})")

        # Against ancestors (first declaration of each, as ReLunacy's chain).
        if ff.classes.get(cls.number) is cls:
            for anc in F.FieldsFile.chain(ff, cls.number)[1:]:
                parent_cls = ff.classes.get(anc)
                if parent_cls is None:
                    continue
                for f in plain:
                    for g in parent_cls.fields:
                        if g.is_component or not (f.offset < g.end and g.offset < f.end):
                            continue
                        key = f"{c}+{hx(f.offset)}"
                        if f.offset == g.offset and f.type.length == g.type.length:
                            if f.type.spelling == g.type.spelling:
                                report(f.line, WARNING, "parent-repeat", key,
                                       f"class {c} redeclares [{hx(f.offset)}, {f.type.spelling}] inherited "
                                       f"from {hx(anc)} (line {g.line})")
                            else:
                                report(f.line, ERROR, "parent-retype", key,
                                       f"class {c} retypes [{hx(g.offset)}, {g.type.spelling}] inherited from "
                                       f"{hx(anc)} (line {g.line}) as {f.type.spelling}")
                        else:
                            report(f.line, ERROR, "parent-overlap", key,
                                   f"class {c}: [{hx(f.offset)}, {f.type.spelling}] overlaps "
                                   f"[{hx(g.offset)}, {g.type.spelling}] inherited from {hx(anc)} (line {g.line})")
    if table is not None:
        for cls in ff.class_decls:
            c = hx(cls.number)
            game = table.get(cls.number)
            if game is None:
                report(cls.line, ERROR, "table-unknown", c,
                       f"class {c} is not registered in the game's class table")
                continue
            if cls.parent != game.parent and cls.parent != cls.number:
                want = hx(game.parent) if game.parent is not None else "no parent"
                have = hx(cls.parent) if cls.parent is not None else "no parent"
                report(cls.line, ERROR, "table-parent", c,
                       f"class {c} has {have}; the game's class table gives {want}")
            for f in cls.fields:
                if f.end > game.size:
                    report(f.line, ERROR, "table-size", f"{c}+{hx(f.offset)}",
                           f"class {c} [{hx(f.offset)}, {f.type.spelling}]: ends at {hx(f.end)}, "
                           f"past the instance size {hx(game.size)} in the game's class table")
    out.sort(key=lambda d: (d.line, d.rule))
    return out


def missing_classes(ff: F.FieldsFile, table: dict[int, TableClass]) -> list[str]:
    """Registered classes the file does not declare, as .fields declarations."""
    lines = []
    for number in sorted(set(table) - set(ff.classes)):
        game = table[number]
        parent = f" : {hx(game.parent)}" if game.parent is not None else ""
        lines.append(f"class {hx(number)}{parent}  # instance size {hx(game.size)}")
    return lines


def read_known(path: str) -> set[tuple[str, str, str]]:
    known = set()
    with open(path, encoding="utf-8") as fh:
        for raw in fh:
            line = raw.split("#", 1)[0].strip()
            if line:
                parts = line.split(None, 2)
                if len(parts) != 3:
                    raise ValueError(f"{path}: bad line '{raw.rstrip()}'")
                known.add(tuple(parts))
    return known


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("files", nargs="+")
    ap.add_argument("--known", help="issues accepted until fixed upstream")
    ap.add_argument("--werror", action="store_true", help="warnings fail the run")
    ap.add_argument("-q", "--quiet", action="store_true", help="hide warnings and known issues")
    ap.add_argument("--print-known", action="store_true",
                    help="print the errors found in --known format (to start or refresh the list)")
    ap.add_argument("--class-table", action="append", default=[], metavar="FILE.fields=TABLE.csv",
                    help="check a .fields file against the game's class table (repeatable)")
    ap.add_argument("--missing-classes", action="store_true",
                    help="print the registered classes each --class-table file does not declare")
    args = ap.parse_args(argv)
    try:
        known = read_known(args.known) if args.known else set()
        tables = {}
        for spec in args.class_table:
            name, eq, csv_path = spec.partition("=")
            if not eq or not name or not csv_path:
                raise ValueError(f"--class-table expects FILE.fields=TABLE.csv, not '{spec}'")
            tables[os.path.basename(name)] = read_class_table(csv_path)
    except (OSError, ValueError) as exc:
        print(f"fieldslint: {exc}", file=sys.stderr)
        return 2

    failed = False
    found_ids = set()
    linted = set()
    for path in args.files:
        try:
            ff = F.load(path)
        except OSError as exc:
            print(f"fieldslint: {exc}", file=sys.stderr)
            return 2
        linted.add(os.path.basename(path))
        table = tables.get(os.path.basename(path))
        if args.missing_classes:
            if table is not None:
                missing = missing_classes(ff, table)
                print(f"# {path}: {len(missing)} registered class(es) not declared")
                print("\n".join(missing))
            continue
        diags = lint(ff, os.path.dirname(path), table)
        if args.print_known:
            for d in diags:
                if d.severity == ERROR:
                    print(" ".join(d.known_id()) + f"  # line {d.line}: {d.message}")
            continue
        counts = {ERROR: 0, WARNING: 0, "known": 0}
        for d in diags:
            is_known = d.known_id() in known
            found_ids.add(d.known_id())
            if is_known:
                counts["known"] += 1
            else:
                counts[d.severity] += 1
            if not is_known and (d.severity == ERROR or args.werror):
                failed = True
            if args.quiet and (is_known or d.severity == WARNING):
                continue
            print(d.format() + (" (known)" if is_known else ""))
        print(f"{path}: {counts[ERROR]} error(s), {counts[WARNING]} warning(s), "
              f"{counts['known']} known issue(s)", file=sys.stderr)

    if args.print_known or args.missing_classes:
        return 0
    stale = sorted(k for k in known - found_ids if k[0] in linted)
    for k in stale:
        print(f"{args.known}: known issue no longer found, remove it: {' '.join(k)}")
        failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
