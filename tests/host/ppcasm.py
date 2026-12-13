"""A tiny PPC64 assembler for host tests: just the forms the glue tests use.

Each instruction is a function of (address, labels) -> word, so branches can
name labels defined later; assemble() resolves them in a second pass."""

from __future__ import annotations


def _d(op: int, rt: int, ra: int, imm: int) -> int:
    return (op << 26) | (rt << 21) | (ra << 16) | (imm & 0xFFFF)


def li(rt, imm): return lambda a, l: _d(14, rt, 0, imm)
def addi(rt, ra, imm): return lambda a, l: _d(14, rt, ra, imm)
def lwz(rt, off, ra): return lambda a, l: _d(32, rt, ra, off)
def stw(rs, off, ra): return lambda a, l: _d(36, rs, ra, off)
def lfs(ft, off, ra): return lambda a, l: _d(48, ft, ra, off)
def stdu(rs, off, ra): return lambda a, l: _d(62, rs, ra, off & ~3) | 1
def mr(ra, rs): return lambda a, l: (31 << 26) | (rs << 21) | (ra << 16) | (rs << 11) | (444 << 1)
def cmpdi(ra, imm): return lambda a, l: (11 << 26) | (1 << 21) | (ra << 16) | (imm & 0xFFFF)
def mflr(rt): return lambda a, l: 0x7C0802A6 | (rt << 21)
def blr(): return lambda a, l: 0x4E800020


def _target(t, l):
    return l[t] if isinstance(t, str) else t


def bl(t): return lambda a, l: (18 << 26) | ((_target(t, l) - a) & 0x03FFFFFC) | 1
def b(t): return lambda a, l: (18 << 26) | ((_target(t, l) - a) & 0x03FFFFFC)
def bne(t): return lambda a, l: (16 << 26) | (4 << 21) | (2 << 16) | ((_target(t, l) - a) & 0xFFFC)
def beq(t): return lambda a, l: (16 << 26) | (12 << 21) | (2 << 16) | ((_target(t, l) - a) & 0xFFFC)
def std(rs, off, ra): return lambda a, l: _d(62, rs, ra, off & ~3)


def assemble(base: int, items: list) -> tuple[bytes, dict[str, int]]:
    """items: instruction functions and label strings."""
    labels, addr = {}, base
    for it in items:
        if isinstance(it, str):
            labels[it] = addr
        else:
            addr += 4
    out, addr = bytearray(), base
    for it in items:
        if not isinstance(it, str):
            out += it(addr, labels).to_bytes(4, "big")
            addr += 4
    return bytes(out), labels
