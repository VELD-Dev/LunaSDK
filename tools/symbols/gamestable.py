#!/usr/bin/env python3
"""The loader's table of supported game versions, from symbol files.

Usage: gamestable.py -o games.gen.cpp SYMBOL_FILE...

For each symbol file (one EBOOT), the loader gets the game's key, title,
title ID, version and check words: the first instruction of some functions,
which `lunasym.py check` has already matched against the EBOOT. The words are
every `verified` function, then `named` functions evenly spread over the code,
up to CHECKS in all, sorted by address. A version is detected when all of its
words match (loader/core/detect.h).

Each version also gets, for the hook engine (loader/hook, docs/hooks.md):
- its functions by name: every `verified` or `named` function, as the 64-bit
  FNV-1a hash of its name, sorted by hash (a collision is an error);
- its vtables: class number, static address (the classes CSV next to the
  symbol file) and slot count (decls/<game>/types.yaml).
"""

from __future__ import annotations

import argparse
import os
import re
import sys

CHECKS = 32
FNV_OFFSET, FNV_PRIME = 0xCBF29CE484222325, 0x100000001B3


def fnv1a64(name: str) -> int:
    """Same as luna::hash_name (loader/core/detect.h)."""
    h = FNV_OFFSET
    for b in name.encode("utf-8"):
        h = ((h ^ b) * FNV_PRIME) & 0xFFFFFFFFFFFFFFFF
    return h


def functions(symbols: list[dict], path: str = "") -> list[tuple[int, int, int, str]]:
    """(hash, code, opd, name) of every verified or named function, by hash."""
    out, seen = [], {}
    for e in symbols:
        if e.get("kind") != "function" or e.get("code") is None or e.get("status") not in ("verified", "named"):
            continue
        h = fnv1a64(e["name"])
        if h in seen and seen[h] != e["name"]:
            raise SystemExit(f"gamestable: {path}: names '{seen[h]}' and '{e['name']}' have the same hash")
        if h in seen:
            raise SystemExit(f"gamestable: {path}: function '{e['name']}' is declared twice")
        seen[h] = e["name"]
        out.append((h, int(e["code"]), int(e.get("opd") or 0), e["name"]))
    return sorted(out)


def globals_(symbols: list[dict], path: str = "") -> list[tuple[int, int, str]]:
    """(hash, address, name) of every verified or named global, by hash."""
    out, seen = [], {}
    for e in symbols:
        if e.get("kind") != "global" or e.get("address") is None or e.get("status") not in ("verified", "named"):
            continue
        h = fnv1a64(e["name"])
        if h in seen:
            raise SystemExit(f"gamestable: {path}: globals '{seen[h]}' and '{e['name']}' have the same hash")
        seen[h] = e["name"]
        out.append((h, int(e["address"]), e["name"]))
    return sorted(out)


def game_toc(symbols: list[dict]) -> int:
    """The TOC most functions use (the game's r2)."""
    import collections
    c = collections.Counter(int(e["toc"]) for e in symbols if e.get("kind") == "function" and e.get("toc"))
    return c.most_common(1)[0][0] if c else 0


def vtables(symbols_path: str, game: str, decls_root: str | None) -> list[tuple[int, int, int]]:
    """(class, vtable address, slots) of every class with a vtable and a slot count."""
    import csv
    csv_path = symbols_path[:-len(".yaml")] + "-classes.csv"
    if decls_root is None:
        decls_root = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(symbols_path)))), "decls")
    types_path = os.path.join(decls_root, game, "types.yaml")
    if not os.path.exists(csv_path) or not os.path.exists(types_path):
        return []
    addr = {}
    with open(csv_path, encoding="utf-8") as fh:
        for row in csv.reader(line for line in fh if not line.startswith("#")):
            if len(row) >= 4 and row[0].startswith("0x") and row[3].startswith("0x") and int(row[3], 16):
                addr[int(row[0], 16)] = int(row[3], 16)
    slots = {int(v["class"]): int(v["slots"]) for v in (load(types_path).get("vtables") or [])
             if v.get("slots")}
    return sorted((c, addr[c], n) for c, n in slots.items() if c in addr)


def load(path: str) -> dict:
    import yaml
    with open(path, encoding="utf-8") as fh:
        return yaml.load(fh, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader)) or {}


def check_words(symbols: list[dict], limit: int = CHECKS) -> list[tuple[int, int]]:
    fns = [e for e in symbols if e.get("kind") == "function" and e.get("code") is not None
           and e.get("first_insn") is not None]
    verified = sorted({(e["code"], e["first_insn"]) for e in fns if e.get("status") == "verified"})[:limit]
    named = sorted({(e["code"], e["first_insn"]) for e in fns if e.get("status") == "named"} - set(verified))
    room = limit - len(verified)
    picked = list(verified)
    if room > 0 and named:
        step = len(named) / room
        picked += [named[int(k * step)] for k in range(min(room, len(named)))]
    return sorted(set(picked))


def c_string(s: str) -> str:
    out = []
    for ch in s:
        if ch in '"\\':
            out.append("\\" + ch)
        elif 32 <= ord(ch) < 127:
            out.append(ch)
        else:
            out += [f"\\{b:03o}" for b in ch.encode("utf-8")]
    return '"' + "".join(out) + '"'


def generate(files: list[tuple[str, dict]], decls_root: str | None = None) -> str:
    out = ["// Generated by tools/symbols/gamestable.py from the symbol files. Do not edit.",
           '#include "detect.h"', "", "namespace luna {", "namespace {", ""]
    entries = []
    for k, (path, data) in enumerate(files):
        for key in ("game", "title", "title_id", "app_ver", "eboot_sha1"):
            if not data.get(key):
                raise SystemExit(f"gamestable: {path}: '{key}' is missing")
        if not re.fullmatch(r"[A-Z]{4}[0-9]{5}", str(data["title_id"])):
            raise SystemExit(f"gamestable: {path}: title_id '{data['title_id']}' is not a title ID")
        if not re.fullmatch(r"[0-9]+(\.[0-9]+){0,3}", str(data["app_ver"])):
            raise SystemExit(f"gamestable: {path}: app_ver '{data['app_ver']}' is not numbers separated by dots")
        words = check_words(data.get("symbols") or [])
        if not words:
            raise SystemExit(f"gamestable: {path}: no function with a first_insn to check")
        fns = functions(data.get("symbols") or [], path)
        vts = vtables(path, str(data["game"]), decls_root)
        gls = globals_(data.get("symbols") or [], path)
        toc = game_toc(data.get("symbols") or [])
        out.append(f"// {os.path.basename(path)}")
        out.append(f"constexpr CheckWord kChecks{k}[] = {{")
        out += [f"    {{0x{a:08X}u, 0x{w:08X}u}}," for a, w in words]
        out += ["};", ""]
        out.append(f"constexpr FunctionEntry kFunctions{k}[] = {{")
        out += [f"    {{0x{h:016X}ull, 0x{c:08X}u, 0x{o:08X}u}},  // {n}" for h, c, o, n in fns]
        out += ["};", ""]
        out.append(f"constexpr VtableEntry kVtables{k}[] = {{")
        out += [f"    {{0x{c:X}u, {n}u, 0x{a:08X}u}}," for c, a, n in vts] or ["    {0, 0, 0},"]
        out += ["};", ""]
        out.append(f"constexpr GlobalEntry kGlobals{k}[] = {{")
        out += [f"    {{0x{h:016X}ull, 0x{a:08X}u}},  // {n}" for h, a, n in gls] or ["    {0, 0},"]
        out += ["};", ""]
        entries.append(f"    {{{c_string(data['game'])}, {c_string(data['title'])}, {c_string(data['title_id'])}, "
                       f"{c_string(str(data['app_ver']))}, {c_string(str(data['eboot_sha1']))}, "
                       f"kChecks{k}, {len(words)}, kFunctions{k}, {len(fns)}, kVtables{k}, {len(vts)}, "
                       f"0x{toc:08X}u, kGlobals{k}, {len(gls)}}},")
    out += ["}  // namespace", "", "const GameVersion kGameVersions[] = {"] + entries + ["};"]
    out += [f"const std::size_t kGameVersionCount = {len(files)};", "", "}  // namespace luna", ""]
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("-o", "--output", required=True)
    ap.add_argument("--decls", help="decls/ folder (default: next to symbols/)")
    ap.add_argument("symbols", nargs="+")
    a = ap.parse_args(argv)
    text = generate([(p, load(p)) for p in a.symbols], a.decls)
    old = None
    if os.path.exists(a.output):
        with open(a.output, encoding="utf-8") as fh:
            old = fh.read()
    if old != text:     # keep the timestamp when nothing changed
        with open(a.output, "w", encoding="utf-8") as fh:
            fh.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
