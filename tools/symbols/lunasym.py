#!/usr/bin/env python3
"""Symbol file tools: byte signatures and checks against the game's EBOOT.

Usage:
  lunasym.py check --elf EBOOT.elf SYMBOLS.yaml
      Every function entry: the OPD at `opd` holds {code, toc}, the word at
      `code` is `first_insn`, and `signature` (if any) matches there and
      nowhere else. Every global: `address` is inside a segment. The ELF's
      SHA-1 must be the file's `eboot_sha1`.
  lunasym.py sign --elf EBOOT.elf SYMBOLS.yaml [NAME...]
      Write a `signature` for every function entry (or only NAMEs): the
      shortest unique one from its first instruction (tools/symbols/ppcsig.py).
  lunasym.py find --elf EBOOT.elf SIGNATURE
      Addresses where a signature matches (to port a symbol to another version).

The EBOOT is the decrypted ELF of the exact version the symbol file names; it
is never committed (rule 7). Exit status: 0 ok, 1 problems found, 2 usage.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
import ppcsig  # noqa: E402
import yaml  # noqa: E402

PT_LOAD = 1


class Segment:
    def __init__(self, vaddr: int, data: bytes, memsz: int, flags: int):
        self.vaddr, self.data, self.memsz, self.flags = vaddr, data, memsz, flags

    def contains(self, va: int) -> bool:
        return self.vaddr <= va < self.vaddr + self.memsz

    def in_file(self, va: int, size: int) -> bool:
        return self.vaddr <= va and va + size <= self.vaddr + len(self.data)


class Elf:
    """The loadable segments of a big-endian ELF64 (a stripped EBOOT is fine)."""

    def __init__(self, raw: bytes):
        if raw[:4] != b"\x7fELF" or raw[4] != 2 or raw[5] != 2:
            raise ValueError("not a big-endian ELF64 file (decrypt the EBOOT first)")
        phoff, = struct.unpack_from(">Q", raw, 32)
        phentsize, phnum = struct.unpack_from(">HH", raw, 54)
        self.segments = []
        for i in range(phnum):
            typ, flags, off, va, _pa, fsz, msz, _al = struct.unpack_from(">IIQQQQQQ", raw, phoff + i * phentsize)
            if typ == PT_LOAD:
                self.segments.append(Segment(va, raw[off:off + fsz], msz, flags))


def load_elf(path: str) -> tuple[Elf, str]:
    with open(path, "rb") as fh:
        raw = fh.read()
    return Elf(raw), hashlib.sha1(raw).hexdigest()


def read_word(elf: Elf, address: int) -> int | None:
    for s in elf.segments:
        if s.in_file(address, 4):
            return struct.unpack_from(">I", s.data, address - s.vaddr)[0]
    return None


def check(elf: Elf, sha1: str, db: dict) -> list[str]:
    problems = []
    if str(db.get("eboot_sha1", "")).lower() != sha1:
        problems.append(f"eboot_sha1 is {db.get('eboot_sha1')}, the ELF is {sha1}")
    code = ppcsig.Code.from_elf(elf)
    for e in db.get("symbols") or []:
        name = e.get("name")
        if e.get("kind") == "function":
            opd, addr, toc = e.get("opd"), e.get("code"), e.get("toc")
            if opd is not None:
                got = (read_word(elf, opd), read_word(elf, opd + 4))
                if got != (addr, toc):
                    problems.append(f"{name}: OPD {opd:#x} holds {got[0]:#x}, {got[1]:#x}, "
                                    f"not code {addr:#x}, toc {toc:#x}" if None not in got
                                    else f"{name}: OPD {opd:#x} is outside the ELF")
            first = e.get("first_insn")
            if first is not None and read_word(elf, addr) != first:
                problems.append(f"{name}: first_insn {first:#010x}, the ELF has {read_word(elf, addr)}")
            sig = e.get("signature")
            if sig:
                try:
                    if not ppcsig.matches(code, addr, sig):
                        problems.append(f"{name}: signature does not match at {addr:#x}")
                    elif (hits := code.find(ppcsig.parse_sig(sig), limit=2)) != [addr]:
                        problems.append(f"{name}: signature is not unique ({len(hits)}+ matches)")
                except ValueError as ex:
                    problems.append(f"{name}: {ex}")
        elif e.get("kind") == "global":
            a = e.get("address")
            if a is None or not any(s.contains(a) for s in elf.segments):
                problems.append(f"{name}: address {a} is not in a segment")
    return problems


ENTRY = re.compile(r"^  - name: *(\S+)")
KEY = re.compile(r"^    (\w+):")


def set_signatures(text: str, sigs: dict[str, str]) -> str:
    """Insert or replace `signature:` in the entries named in sigs, keeping
    every other line (and comment) of the file as it is."""
    lines = text.split("\n")
    out: list[str] = []
    i = 0
    while i < len(lines):
        m = ENTRY.match(lines[i])
        if not m or m.group(1).strip("\"'") not in sigs:
            out.append(lines[i])
            i += 1
            continue
        name = m.group(1).strip("\"'")
        block = [lines[i]]
        i += 1
        while i < len(lines) and KEY.match(lines[i]):
            block.append(lines[i])
            i += 1
        block = [b for b in block if not b.startswith("    signature:")]
        after = max((j for j, b in enumerate(block) if KEY.match(b) and KEY.match(b).group(1)
                     in ("opd", "code", "toc", "first_insn")), default=0)
        block.insert(after + 1, f'    signature: "{sigs[name]}"')
        out.extend(block)
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("check", "sign"):
        p = sub.add_parser(name)
        p.add_argument("--elf", required=True)
        p.add_argument("symbols")
        if name == "sign":
            p.add_argument("names", nargs="*")
    p = sub.add_parser("find")
    p.add_argument("--elf", required=True)
    p.add_argument("signature")
    args = ap.parse_args(argv)

    elf, sha1 = load_elf(args.elf)
    if args.cmd == "find":
        for a in ppcsig.Code.from_elf(elf).find(ppcsig.parse_sig(args.signature)):
            print(f"{a:#010x}")
        return 0
    with open(args.symbols, encoding="utf-8") as fh:
        text = fh.read()
    db = yaml.load(text, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
    if args.cmd == "check":
        problems = check(elf, sha1, db)
        for p in problems:
            print(f"{args.symbols}: {p}")
        print(f"lunasym: {len(problems)} problem(s)", file=sys.stderr)
        return 1 if problems else 0
    if str(db.get("eboot_sha1", "")).lower() != sha1:
        print(f"lunasym: {args.elf} is not the EBOOT of {args.symbols} (SHA-1 differs)", file=sys.stderr)
        return 1
    code = ppcsig.Code.from_elf(elf)
    sigs, failed = {}, []
    for e in db.get("symbols") or []:
        if e.get("kind") == "function" and (not args.names or e["name"] in args.names):
            sig = ppcsig.make(code, e["code"])
            if sig is None:
                failed.append(e["name"])
            else:
                sigs[e["name"]] = sig
    with open(args.symbols, "w", encoding="utf-8") as fh:
        fh.write(set_signatures(text, sigs))
    print(f"lunasym: {len(sigs)} signature(s) written" + (f"; none unique for {', '.join(failed)}" if failed else ""),
          file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
