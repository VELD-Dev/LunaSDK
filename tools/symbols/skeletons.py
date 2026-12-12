#!/usr/bin/env python3
"""Declare the classes of the game's class table that the .fields miss.

Usage: skeletons.py classes --game GAME --symbols SYMBOL_FILE [--check]

Reads the class table next to the symbol file (<symbol file minus .yaml>-classes.csv)
and appends to decls/<game>/types.yaml, section `classes`, one skeleton per
class that has neither a .fields entry nor a skeleton yet:

  - { number: 0x1FD, status: unknown, parent: 0x47, size: 0x160 }

Existing entries are never modified: a skeleton that was given a name or a
doc keeps it. The tool reports skeletons that disagree with the table and
skeletons the .fields now describe (remove those by hand). --check changes
nothing and exits 1 if something would be added or is reported.
See docs/decls-format.md ("Skeletons of undocumented classes").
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


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("command", choices=["classes"])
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


if __name__ == "__main__":
    sys.exit(main())
