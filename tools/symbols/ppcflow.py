"""Symbolic register tracking through straight-line PPC64 code.

Enough of a PPC decoder to follow small compiler-generated functions (the
tolua++ glue of the game's Lua bindings, their registration functions) and say,
at each call, where every argument register came from. It is not a general
emulator: values are symbolic trees, branches are followed in address order,
and the state at a block that is only reached by a jump is the state saved at
that jump.

Values (all tuples, compared by equality):
  ("const", n)               a known integer (n is unsigned 64-bit)
  ("stack", off)             the address r1 + off on entry to the function
  ("reg", name)              the register's value on entry (r3, f1, ...)
  ("ret", call, "r"|"f")     r3 or f1 after call number `call`
  ("load", base, off, size)  a load from base + off (base: another value)
  ("op", kind, *sources)     anything computed; `kind` names the operation
  None                       unknown
"""

from __future__ import annotations

import dataclasses
from typing import Callable

MASK64 = (1 << 64) - 1


def sext(v: int, bits: int) -> int:
    return v - (1 << bits) if v & (1 << (bits - 1)) else v


@dataclasses.dataclass
class Insn:
    address: int
    word: int
    op: str                 # mnemonic family, see decode()
    d: int = 0              # destination register number (GPR or FPR)
    a: int = 0
    b: int = 0
    c: int = 0
    imm: int = 0
    target: int | None = None   # branch target
    link: bool = False
    update: bool = False        # load/store with update: rA = effective address
    ext: str | None = None      # an integer conversion: zext8/16/32, sext8/16/32, toint64; or a signed load


# Primary opcode 31, X/XO forms whose destination is rA (logical and shifts).
_LOGICAL31 = {28, 60, 124, 284, 316, 412, 444, 476, 24, 536, 792, 824, 954, 922, 986, 26, 58, 27, 539, 794,
              826, 827}
_ARITH31 = {266, 10, 138, 40, 8, 136, 104, 235, 233, 75, 11, 491, 459, 489, 457, 202, 234, 200, 232, 73, 9}
_LOAD31 = {23: 4, 55: 4, 87: 1, 119: 1, 279: 2, 311: 2, 343: 2, 375: 2, 21: 8, 53: 8, 341: 4, 373: 4}
_STORE31 = {151: ("g", 4), 183: ("g", 4), 215: ("g", 1), 247: ("g", 1), 407: ("g", 2), 439: ("g", 2),
            149: ("g", 8), 181: ("g", 8), 983: ("f", 4), 663: ("f", 4), 695: ("f", 4), 727: ("f", 8),
            759: ("f", 8)}


def decode(address: int, w: int) -> Insn:
    """The fields that matter for tracking. `op` is one of:
    addi addis ori oris andi xori logical arith rot load store lfs lfd stfs stfd
    fmr frsp fctiw fcfid fpu b bc bclr bcctr mfspr mtspr cmp nop other."""
    po = w >> 26
    rd, ra, rb = (w >> 21) & 31, (w >> 16) & 31, (w >> 11) & 31
    simm = sext(w & 0xFFFF, 16)
    i = Insn(address, w, "other", rd, ra, rb)
    if po == 14:
        i.op, i.imm = "addi", simm
    elif po == 15:
        i.op, i.imm = "addis", simm << 16
    elif po in (24, 25, 26, 27, 28, 29):    # ori oris xori xoris andi. andis.: rA = rS op UIMM
        i.op = {24: "ori", 25: "oris"}.get(po, "logimm")
        i.d, i.a, i.imm = ra, rd, w & 0xFFFF
        if w == 0x60000000:
            i.op = "nop"
    elif po in (7, 8, 12, 13):              # mulli subfic addic addic.
        i.op, i.imm = "arithimm", simm
    elif po in (20, 21, 23, 30):            # rlwimi rlwinm rlwnm rld*: rA = f(rS)
        i.op, i.d, i.a = "rot", ra, rd
        i.c = 1 if po == 20 or (po == 30 and ((w >> 2) & 7) == 3) else 0   # inserts keep rA
        # A pure zero extension: clrldi rA,rS,64-n (rldicl sh=0) or clrlwi rA,rS,32-n (rlwinm sh=0, me=31).
        if po == 30 and (w >> 2) & 7 == 0 and ((w >> 11) & 31) | (((w >> 1) & 1) << 5) == 0:
            width = 64 - (((w >> 6) & 31) | (((w >> 5) & 1) << 5))
            i.ext = f"zext{width}" if width in (8, 16, 32) else None
        elif po == 21 and (w >> 11) & 31 == 0 and (w >> 1) & 31 == 31:
            width = 32 - ((w >> 6) & 31)
            i.ext = f"zext{width}" if width in (8, 16) else None
    elif po in (32, 33, 34, 35, 40, 41, 42, 43, 58):
        size = {32: 4, 33: 4, 34: 1, 35: 1, 40: 2, 41: 2, 42: 2, 43: 2}.get(po, 8)
        if po == 58:
            simm = sext(w & 0xFFFC, 16)
            if w & 3 == 2:          # lwa
                size = 4
        i.op, i.imm, i.c = "load", simm, size
        i.update = po in (33, 35, 41, 43) or (po == 58 and w & 3 == 1)
        i.ext = "signed" if po in (42, 43) or (po == 58 and w & 3 == 2) else None    # lha lhau lwa
    elif po in (36, 37, 38, 39, 44, 45, 62):
        size = {36: 4, 37: 4, 38: 1, 39: 1, 44: 2, 45: 2}.get(po, 8)
        if po == 62:
            simm = sext(w & 0xFFFC, 16)
        i.op, i.imm, i.c = "store", simm, size
        i.update = po in (37, 39, 45) or (po == 62 and w & 3 == 1)
    elif po in (48, 49, 50, 51, 52, 53, 54, 55):
        i.op, i.imm = {48: "lfs", 49: "lfs", 50: "lfd", 51: "lfd", 52: "stfs", 53: "stfs", 54: "stfd", 55: "stfd"}[po], simm
        i.update = bool(po & 1)
    elif po == 18:
        li = sext(w & 0x03FFFFFC, 26)
        i.op, i.link = "b", bool(w & 1)
        i.target = (li if w & 2 else address + li) & 0xFFFFFFFF
    elif po == 16:
        bd = sext(w & 0xFFFC, 16)
        i.op, i.link = "bc", bool(w & 1)
        i.target = (bd if w & 2 else address + bd) & 0xFFFFFFFF
        i.c = rd                       # BO
    elif po == 19:
        xo = (w >> 1) & 0x3FF
        i.op = {16: "bclr", 528: "bcctr"}.get(xo, "other")
        i.link, i.c = bool(w & 1), rd
    elif po in (10, 11):
        i.op = "cmp"
    elif po == 31:
        xo = (w >> 1) & 0x3FF
        if xo in (0, 32):
            i.op = "cmp"
        elif xo == 444 and rd == rb:
            i.op, i.d, i.a = "mr", ra, rd
        elif xo in _LOGICAL31 or (w >> 2) & 0x1FF == 413:     # sradi is XS-form
            i.op, i.d, i.a = "logical", ra, rd
            i.ext = {954: "sext8", 922: "sext16", 986: "sext32"}.get(xo)
        elif xo & 0x1FF in _ARITH31:
            i.op = "arith"
        elif xo in _LOAD31:
            i.op, i.c = "loadx", _LOAD31[xo]
        elif xo in _STORE31:
            i.op = "storexf" if _STORE31[xo][0] == "f" else "storex"
            i.c = _STORE31[xo][1]
        elif xo == 339:
            i.op = "mfspr"
        elif xo == 467:
            i.op = "mtspr"
        elif xo in (19, 83):       # mfcr mfmsr
            i.op = "mfspr"
        elif xo in (144, 146, 598, 854, 86, 278, 1014, 982):   # mtcrf, sync, dcbf, ...
            i.op = "nop"
    elif po in (59, 63):
        xo10, xo5 = (w >> 1) & 0x3FF, (w >> 1) & 31
        if po == 63 and xo10 == 72:
            i.op = "fmr"
        elif po == 63 and xo10 == 12:
            i.op = "frsp"
        elif po == 63 and xo10 in (14, 15, 814, 815, 142, 143, 942, 943):
            i.op = "fctiw"
            i.ext = "toint64" if xo10 in (814, 815) else None
        elif po == 63 and xo10 in (846, 974):
            i.op = "fcfid"
        elif po == 63 and xo10 in (0, 32):
            i.op = "cmp"
        elif po == 63 and xo10 in (583, 711, 70, 38, 134, 64):   # mffs mtfsf mtfsb...
            i.op = "nop"
        else:
            i.op = "fpu"
            i.c = (w >> 6) & 31 if xo5 >= 18 else 0
    return i


@dataclasses.dataclass
class Call:
    number: int
    address: int            # of the bl
    target: int
    gpr: dict[int, object]   # r3..r10 at the call
    fpr: dict[int, object]   # f1..f13 at the call
    stack: dict = dataclasses.field(default_factory=dict)   # stack slots at the call: off -> (value, size)


class State:
    def __init__(self):
        self.gpr: dict[int, object] = {n: ("reg", f"r{n}") for n in range(32)}
        self.fpr: dict[int, object] = {n: ("reg", f"f{n}") for n in range(32)}
        self.gpr[1] = ("stack", 0)
        self.stack: dict[int, tuple[object, int]] = {}

    def copy(self) -> "State":
        s = State.__new__(State)
        s.gpr, s.fpr, s.stack = dict(self.gpr), dict(self.fpr), dict(self.stack)
        return s


def const(v) -> int | None:
    return v[1] if isinstance(v, tuple) and v[0] == "const" else None


def leaves(v, out: set | None = None) -> set:
    """The non-op values a value is computed from."""
    out = set() if out is None else out
    if isinstance(v, tuple) and v[0] == "op":
        for s in v[2:]:
            leaves(s, out)
    elif v is not None:
        out.add(v)
    return out


class Tracker:
    """Follows one function from `start` to `end` (exclusive).

    read32(address) -> int | None reads the image (TOC, rodata).
    on_call(state, call) may set the results of a call itself (state.gpr[3],
    state.fpr[1]); by default they become ("ret", n, ...)."""

    def __init__(self, words: list[int], start: int, read32: Callable[[int], int | None],
                 toc: int, on_call: Callable[[State, Call], None] | None = None,
                 on_const: Callable[[int, int], None] | None = None):
        """on_const(address, value) is told each word loaded from the image."""
        self.words, self.start, self.read32, self.toc, self.on_call = words, start, read32, toc, on_call
        self.on_const = on_const
        self.calls: list[Call] = []
        self.stores: list[tuple[int, object, int, object]] = []   # (address, base, off, value)
        self.branches: list[tuple[int, int]] = []   # conditional branches: (address, target)
        self.pc = start                             # the instruction being stepped (for on_const)

    def run(self) -> list[Call]:
        """Depth first from the entry: a conditional branch continues with the
        fall-through and comes back to its target later; each instruction is
        visited once, with the first state that reaches it."""
        st = State()
        st.gpr[2] = ("const", self.toc)
        end = self.start + 4 * len(self.words)
        todo: list[tuple[int, State]] = [(self.start, st)]
        seen: set[int] = set()
        while todo:
            addr, st = todo.pop()
            while self.start <= addr < end and addr not in seen:
                seen.add(addr)
                i = decode(addr, self.words[(addr - self.start) // 4])
                addr += 4
                if i.op == "b" and not i.link:
                    addr = i.target
                    continue
                if i.op == "bc" and not i.link:
                    if i.c & 0x14 == 0x14:      # branch always
                        addr = i.target
                    else:
                        self.branches.append((i.address, i.target))
                        todo.append((i.target, st.copy()))
                    continue
                if i.op in ("bclr", "bcctr") and not i.link:
                    if i.c & 0x14 == 0x14:
                        break
                    continue
                if i.op in ("b", "bc") and i.link:
                    self.call(st, i.address, i.target)
                    continue
                if i.op == "bcctr" and i.link:
                    self.call(st, i.address, -1)
                    continue
                self.pc = i.address
                self.step(st, i)
        return self.calls

    def call(self, st: State, addr: int, target: int) -> None:
        c = Call(len(self.calls), addr, target, {n: st.gpr[n] for n in range(3, 11)},
                 {n: st.fpr[n] for n in range(1, 14)}, dict(st.stack))
        self.calls.append(c)
        for n in [0] + list(range(3, 13)):
            st.gpr[n] = None
        for n in range(0, 14):
            st.fpr[n] = None
        st.gpr[3], st.fpr[1] = ("ret", c.number, "r"), ("ret", c.number, "f")
        if self.on_call:
            self.on_call(st, c)

    def address_of(self, base, off: int):
        b = const(base)
        if b is not None:
            return ("const", (b + off) & MASK64)
        if isinstance(base, tuple) and base[0] == "stack":
            return ("stack", base[1] + off)
        return None

    def load(self, st: State, base, off: int, size: int, signed: bool = False):
        a = self.address_of(base, off)
        if a is not None and a[0] == "stack":
            for (o, (v, n)) in st.stack.items():
                if o == a[1] and n == size:
                    return v
                if o <= a[1] and a[1] + size <= o + n and v is not None:
                    # Part of a wider slot (lbz of a stfiwx word): its width and signedness.
                    return ("op", f"part{8 * size}{'s' if signed else ''}", v)
            # Narrower slots that tile the range exactly (stfs, stfs, then ld).
            parts, cur = [], a[1]
            while cur < a[1] + size and cur in st.stack:
                v, n = st.stack[cur]
                parts.append(v)
                cur += n
            if cur == a[1] + size and len(parts) > 1:
                return ("op", "pack", *parts)
            if not any(o < a[1] + size and a[1] < o + n for o, (_, n) in st.stack.items()):
                return ("stackval", a[1], size)     # written by a callee (an out parameter)
            return None
        if a is not None and size == 4:
            v = self.read32(a[1] & 0xFFFFFFFF)
            if v is not None and self.on_const:
                self.on_const(a[1], v)
            return None if v is None else ("const", v)
        return ("load", base, off, size) if base is not None else None

    def store(self, st: State, base, off: int, value, size: int) -> None:
        a = self.address_of(base, off)
        if a is not None and a[0] == "stack":
            for o in [o for o, (_, n) in st.stack.items() if o < a[1] + size and a[1] < o + n]:
                del st.stack[o]
            st.stack[a[1]] = (value, size)
        else:
            self.stores.append((0, base, off, value))

    def step(self, st: State, i: Insn) -> None:
        g, f = st.gpr, st.fpr
        ea = self.address_of(g[i.a], i.imm) if i.update else None
        self.step1(st, i)
        if i.update:
            g[i.a] = ea

    def step1(self, st: State, i: Insn) -> None:
        g, f = st.gpr, st.fpr
        op = i.op
        if op == "addi":
            if i.a == 0:
                g[i.d] = ("const", i.imm & MASK64)
            else:
                base = g[i.a]
                a = self.address_of(base, i.imm)
                g[i.d] = a if a is not None else (("op", "add", base, ("const", i.imm & MASK64))
                                                  if base is not None else None)
        elif op == "addis":
            if i.a == 0:
                g[i.d] = ("const", i.imm & MASK64)
            else:
                a = self.address_of(g[i.a], i.imm)
                g[i.d] = a if a is not None else None
        elif op in ("ori", "oris"):
            s, v = g[i.a], const(g[i.a])
            imm = i.imm << (16 if op == "oris" else 0)
            g[i.d] = ("const", v | imm) if v is not None else (s if imm == 0 else ("op", "or", s))
        elif op == "logimm":
            g[i.d] = ("op", "logic", g[i.a])
        elif op == "mr":
            g[i.d] = g[i.a]
        elif op == "logical":
            g[i.d] = ("op", i.ext, g[i.a]) if i.ext else ("op", "logic", g[i.a], g[i.b])
        elif op == "rot":
            g[i.d] = ("op", "insert", g[i.d], g[i.a]) if i.c else ("op", i.ext or "rot", g[i.a])
        elif op in ("arith", "arithimm"):
            g[i.d] = ("op", "arith", g[i.a]) if op == "arithimm" else ("op", "arith", g[i.a], g[i.b])
        elif op == "load":
            g[i.d] = self.load(st, g[i.a] if i.a else ("const", 0), i.imm, i.c, i.ext == "signed")
        elif op == "loadx":
            g[i.d] = None
        elif op in ("storex", "storexf"):
            if i.a == 0:
                base, off = g[i.b], 0
            else:
                base, off = g[i.a], const(g[i.b])
            value = (f if op == "storexf" else g)[i.d]
            if off is not None and base is not None:
                self.store(st, base, off, value, i.c)
        elif op == "store":
            self.store(st, g[i.a] if i.a else ("const", 0), i.imm, g[i.d], i.c)
        elif op in ("lfs", "lfd"):
            size = 4 if op == "lfs" else 8
            base = g[i.a] if i.a else ("const", 0)
            a = self.address_of(base, i.imm)
            if a is not None and a[0] == "const":
                f[i.d] = ("fconst", a[1], size)
            else:
                f[i.d] = self.load(st, base, i.imm, size)
        elif op in ("stfs", "stfd"):
            self.store(st, g[i.a] if i.a else ("const", 0), i.imm, f[i.d], 4 if op == "stfs" else 8)
        elif op == "fmr":
            f[i.d] = f[i.b]
        elif op == "frsp":
            f[i.d] = f[i.b]
        elif op == "fctiw":
            f[i.d] = ("op", i.ext or "toint", f[i.b])
        elif op == "fcfid":
            f[i.d] = ("op", "tofloat", f[i.b])
        elif op == "fpu":
            f[i.d] = ("op", "fpu", f[i.a], f[i.b]) + ((f[i.c],) if i.c else ())
        elif op == "mfspr":
            g[i.d] = None
        elif op in ("cmp", "nop", "mtspr"):
            pass
        else:
            g[i.d] = None
