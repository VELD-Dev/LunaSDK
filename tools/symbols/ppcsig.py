"""Byte signatures for PPC64 functions (symbols/<game>/*.yaml, `signature`).

A signature is a list of 32-bit instruction words, written
"F821FF81 48000001/FC000003 ...": a plain word must match exactly; a
VALUE/MASK word matches when (insn & MASK) == VALUE. Masks hide what moves
between builds of a game:

- branch offsets: `b`/`bl` (opcode 18) keep only opcode and AA/LK; `bc`
  (opcode 16) keeps BO/BI and AA/LK;
- TOC-relative displacements: a D/DS-form access with base r2;
- absolute addresses: the immediate of `addis`/`lis` (opcode 15), and the
  displacement or low half of any instruction based on a register that holds
  an address (set by `lis`/`addis` or loaded through r2).

Registers holding addresses are tracked forward only and never cleared, so a
mask may hide more than needed; that only makes the signature longer.

make() grows a signature from a function's first instruction until it matches
exactly once in the given code; find() searches code for a signature.
"""

from __future__ import annotations

import re
import struct

FULL = 0xFFFFFFFF

# D-form opcodes whose RA field (bits 11-15) is a base register: loads,
# stores, addi/addis (RA = 0 means the literal 0 for those two).
D_BASED = {14, 15, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47,
           48, 49, 50, 51, 52, 53, 54, 55}
# Loads whose result register is RT (bits 6-10): an address loaded from the
# TOC stays an address.
D_LOADS = {32, 33, 34, 35, 40, 41, 42, 43, 48, 49, 50, 51}
DS_FORM = {58, 62}          # ld/ldu/lwa, std/stdu: 14-bit displacement << 2
ORI_LIKE = {24, 25, 26, 27, 28, 29}   # ori, oris, xori, xoris, andi., andis.: RA <- RS op UI


def fields(insn: int) -> tuple[int, int, int]:
    """(primary opcode, RT/RS, RA)."""
    return insn >> 26, (insn >> 21) & 31, (insn >> 16) & 31


def masks(words: list[int]) -> list[int]:
    """The mask of each instruction of a sequence starting at a function entry."""
    addr_regs = {2}             # r2 = TOC: its offsets move between builds
    out = []
    for insn in words:
        op, rt, ra = fields(insn)
        mask = FULL
        if op == 18:
            mask = 0xFC000003
        elif op == 16:
            mask = 0xFFFF0003
        elif op == 15:                              # addis / lis
            mask = 0xFFFF0000
            addr_regs.add(rt)
        elif op in D_BASED and ra in addr_regs:
            mask = 0xFFFF0000
            if op in D_LOADS or op == 14:
                addr_regs.add(rt)
        elif op in DS_FORM and ra in addr_regs:
            mask = 0xFFFF0003
            if op == 58:
                addr_regs.add(rt)
        elif op in ORI_LIKE and rt in addr_regs:    # ori rA, rS, lo(addr)
            mask = 0xFFFF0000
            addr_regs.add(ra)
        out.append(mask)
    return out


def format_sig(words: list[int], ms: list[int]) -> str:
    return " ".join(f"{w & m:08X}" if m == FULL else f"{w & m:08X}/{m:08X}" for w, m in zip(words, ms))


def parse_sig(text: str) -> list[tuple[int, int]]:
    """'F821FF81 48000001/FC000003' -> [(value, mask), ...]; ValueError if malformed."""
    out = []
    for tok in text.split():
        m = re.fullmatch(r"([0-9A-Fa-f]{8})(?:/([0-9A-Fa-f]{8}))?", tok)
        if not m:
            raise ValueError(f"bad signature word {tok!r}")
        value, mask = int(m.group(1), 16), int(m.group(2) or "FFFFFFFF", 16)
        if value & ~mask:
            raise ValueError(f"{tok}: value has bits outside the mask")
        out.append((value, mask))
    if not out:
        raise ValueError("empty signature")
    return out


def _byte_class(value: int, mask: int) -> bytes:
    if mask == 0xFF:
        return re.escape(bytes([value]))
    if mask == 0:
        return b"."
    return b"[" + b"".join(re.escape(bytes([b])) for b in range(256) if b & mask == value) + b"]"


def _regex(sig: list[tuple[int, int]]) -> re.Pattern:
    parts = []
    for value, mask in sig:
        for shift in (24, 16, 8, 0):
            parts.append(_byte_class((value >> shift) & 0xFF, (mask >> shift) & 0xFF))
    return re.compile(b"".join(parts), re.DOTALL)


class Code:
    """Executable bytes to search: a list of (base address, bytes)."""

    def __init__(self, regions: list[tuple[int, bytes]]):
        self.regions = regions

    @classmethod
    def from_elf(cls, elf) -> "Code":
        return cls([(s.vaddr, bytes(s.data)) for s in elf.segments if s.flags & 1])   # PF_X

    def available(self, address: int) -> int:
        """Number of whole words from address to the end of its region."""
        for base, data in self.regions:
            if 0 <= address - base < len(data):
                return (len(data) - (address - base)) // 4
        return 0

    def words(self, address: int, count: int) -> list[int]:
        for base, data in self.regions:
            off = address - base
            if 0 <= off and off + 4 * count <= len(data):
                return list(struct.unpack_from(f">{count}I", data, off))
        raise ValueError(f"{address:#x}+{4 * count}: not in the code")

    def find(self, sig: list[tuple[int, int]], limit: int = 0) -> list[int]:
        """Word-aligned addresses where sig matches (at most `limit` if > 0)."""
        rx = _regex(sig)
        hits = []
        for base, data in self.regions:
            pos = 0
            while True:
                m = rx.search(data, pos)
                if not m:
                    break
                if (base + m.start()) % 4 == 0:
                    hits.append(base + m.start())
                    if limit and len(hits) >= limit:
                        return hits
                pos = m.start() + 1
        return hits


def make(code: Code, address: int, min_words: int = 4, max_words: int = 64) -> str | None:
    """Shortest signature (>= min_words) starting at address that matches only
    there; None if none up to max_words."""
    max_words = min(max_words, code.available(address))
    if max_words < 1:
        raise ValueError(f"{address:#x}: not in the code")
    words = code.words(address, max_words)
    ms = masks(words)
    n = min(min_words, max_words)
    while n <= max_words:
        sig = list(zip((w & m for w, m in zip(words[:n], ms[:n])), ms[:n]))
        if code.find(sig, limit=2) == [address]:
            return format_sig(words[:n], ms[:n])
        n += 1 if n < 16 else 4
    return None


def matches(code: Code, address: int, text: str) -> bool:
    sig = parse_sig(text)
    words = code.words(address, len(sig))
    return all(w & m == v for w, (v, m) in zip(words, sig))
