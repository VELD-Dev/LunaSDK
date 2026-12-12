#!/usr/bin/env python3
"""prxgen: turn a ppu-ld output into a PS3 PRX module.

Input: an ELF64 big-endian PowerPC executable linked with
``sdk/prx/prx.ld`` and ``--emit-relocs`` (``ppu-ld -q``), from objects that
include ``sdk/prx/prx_module.S``.

Output: a PRX as RPCS3's loader reads it (see docs/prx-format.md):
ELF type 0xFFA4, OS ABI 0x66, the two LOAD segments unchanged, and one
0x700000A4 segment holding the relocations the module needs once its
segments are placed at arbitrary addresses.

Every relocation of the link is classified. Anything that cannot be made
position-independent is an error: prxgen never emits a module that would
be silently wrong.

Standard library only, so it runs on any host Python 3.9+.
"""

from __future__ import annotations

import argparse
import struct
import sys
from dataclasses import dataclass, field

# ---------------------------------------------------------------- constants

EM_PPC64 = 21
ET_PRX = 0xFFA4
ELFOSABI_LV2 = 0x66
PT_LOAD = 1
PT_SCE_PPURELA = 0x700000A4
SHT_SYMTAB = 2
SHT_RELA = 4
SHF_ALLOC = 0x2

PRX_RELOC_SIZE = 0x18
MODULE_INFO_SIZE = 0x34
ABSOLUTE_INDEX = 0xFF

# PowerPC64 ELF relocation types (binutils include/elf/ppc64.h numbering;
# 1, 38, 51 and 63 also confirmed against ppu-readelf output).
R_PPC64_NONE = 0
R_PPC64_ADDR32 = 1
R_PPC64_ADDR16_LO = 4
R_PPC64_ADDR16_HI = 5
R_PPC64_ADDR16_HA = 6
R_PPC64_REL24 = 10
R_PPC64_REL14 = 11
R_PPC64_REL14_BRTAKEN = 12
R_PPC64_REL14_BRNTAKEN = 13
R_PPC64_REL32 = 26
R_PPC64_ADDR64 = 38
R_PPC64_REL64 = 44
R_PPC64_TOC16 = 47
R_PPC64_TOC16_LO = 48
R_PPC64_TOC16_HI = 49
R_PPC64_TOC16_HA = 50
R_PPC64_TOC = 51
R_PPC64_ADDR16_LO_DS = 57
R_PPC64_TOC16_DS = 63
R_PPC64_TOC16_LO_DS = 64

# Absolute relocations: input type -> PRX relocation type. The PRX types are
# the ones RPCS3's ppu_load_prx applies (1, 4, 5, 6, 38, 57).
ABSOLUTE = {
    R_PPC64_ADDR32: R_PPC64_ADDR32,
    R_PPC64_ADDR16_LO: R_PPC64_ADDR16_LO,
    R_PPC64_ADDR16_HI: R_PPC64_ADDR16_HI,
    R_PPC64_ADDR16_HA: R_PPC64_ADDR16_HA,
    R_PPC64_ADDR64: R_PPC64_ADDR64,
    R_PPC64_ADDR16_LO_DS: R_PPC64_ADDR16_LO_DS,
    R_PPC64_TOC: R_PPC64_ADDR64,  # the value is the TOC base, an address
}
# PC-relative: fine inside one segment. Across segments only the types RPCS3
# can re-apply (10, 11, 44) are kept, as PRX relocations.
PC_RELATIVE = {
    R_PPC64_REL24: R_PPC64_REL24,
    R_PPC64_REL14: R_PPC64_REL14,
    R_PPC64_REL14_BRTAKEN: R_PPC64_REL14,
    R_PPC64_REL14_BRNTAKEN: R_PPC64_REL14,
    R_PPC64_REL32: None,
    R_PPC64_REL64: R_PPC64_REL64,
}
# TOC-relative: fine as long as the target is in the TOC's segment.
TOC_RELATIVE = {
    R_PPC64_TOC16, R_PPC64_TOC16_LO, R_PPC64_TOC16_HI, R_PPC64_TOC16_HA,
    R_PPC64_TOC16_DS, R_PPC64_TOC16_LO_DS,
}

OPDFIX_SECTION = ".luna.opdfix"
OPDFIX_LV2_OPD = 1
OPDFIX_TOC = 2
MODULE_INFO_SYMBOL = "__luna_module_info"


class PrxError(Exception):
    """The input cannot be turned into a correct PRX."""


# ---------------------------------------------------------------- ELF model


@dataclass
class Segment:
    index: int
    offset: int
    vaddr: int
    filesz: int
    memsz: int
    flags: int
    data: bytearray = field(default_factory=bytearray)

    def contains(self, va: int) -> bool:
        return self.vaddr <= va < self.vaddr + self.memsz

    def in_file(self, va: int, size: int) -> bool:
        return self.vaddr <= va and va + size <= self.vaddr + self.filesz


@dataclass
class Section:
    index: int
    name: str
    type: int
    flags: int
    addr: int
    offset: int
    size: int
    link: int
    info: int
    entsize: int


@dataclass
class Symbol:
    name: str
    value: int
    shndx: int


@dataclass
class Reloc:
    section: str  # section the relocation patches
    offset: int  # virtual address of the patched location
    type: int
    symbol: Symbol | None
    addend: int


@dataclass(frozen=True)
class PrxReloc:
    offset: int  # offset inside the patched segment
    index_value: int  # segment the value is relative to, 0xFF = absolute
    index_addr: int  # patched segment
    type: int
    value: int  # offset inside index_value's segment (or absolute value)

    def pack(self) -> bytes:
        return struct.pack(
            ">QHBBIQ", self.offset, 0, self.index_value, self.index_addr, self.type, self.value
        )


class Elf:
    """Minimal reader for a big-endian ELF64 PowerPC executable."""

    def __init__(self, raw: bytes):
        self.raw = raw
        if raw[:4] != b"\x7fELF" or raw[4] != 2 or raw[5] != 2:
            raise PrxError("input is not a big-endian ELF64 file")
        (self.e_type, self.e_machine, _, self.e_entry, phoff, shoff, self.e_flags,
         _, phentsize, phnum, shentsize, shnum, shstrndx) = struct.unpack_from(
            ">HHIQQQIHHHHHH", raw, 16)
        if self.e_machine != EM_PPC64:
            raise PrxError(f"input machine is {self.e_machine}, expected PPC64 ({EM_PPC64})")

        self.segments: list[Segment] = []
        for i in range(phnum):
            p_type, p_flags, off, va, _pa, fsz, msz, _al = struct.unpack_from(
                ">IIQQQQQQ", raw, phoff + i * phentsize)
            if p_type == PT_LOAD:
                seg = Segment(len(self.segments), off, va, fsz, msz, p_flags,
                              bytearray(raw[off:off + fsz]))
                self.segments.append(seg)

        self.sections: list[Section] = []
        raw_sections = [struct.unpack_from(">IIQQQQIIQQ", raw, shoff + i * shentsize)
                        for i in range(shnum)]
        strtab_off = raw_sections[shstrndx][4] if shnum else 0
        for i, (nm, typ, flg, addr, off, size, link, info, _al, ent) in enumerate(raw_sections):
            self.sections.append(Section(i, _cstr(raw, strtab_off + nm), typ, flg, addr, off,
                                         size, link, info, ent))

        self.symbols: list[Symbol] = self._read_symbols()

    def _read_symbols(self) -> list[Symbol]:
        tabs = [s for s in self.sections if s.type == SHT_SYMTAB]
        if not tabs:
            raise PrxError("input has no symbol table (do not strip it before prxgen)")
        tab = tabs[0]
        strtab = self.sections[tab.link]
        out = []
        for i in range(tab.size // 24):
            name, _info, _other, shndx, value, _size = struct.unpack_from(
                ">IBBHQQ", self.raw, tab.offset + i * 24)
            out.append(Symbol(_cstr(self.raw, strtab.offset + name), value, shndx))
        return out

    def symbol(self, name: str) -> Symbol:
        for sym in self.symbols:
            if sym.name == name:
                return sym
        raise PrxError(f"symbol {name} not found")

    def section(self, name: str) -> Section | None:
        for sec in self.sections:
            if sec.name == name:
                return sec
        return None

    def relocations(self) -> list[Reloc]:
        out = []
        for rs in self.sections:
            if rs.type != SHT_RELA:
                continue
            target = self.sections[rs.info]
            for i in range(rs.size // 24):
                r_offset, r_info, r_addend = struct.unpack_from(
                    ">QQq", self.raw, rs.offset + i * 24)
                sym_index, rtype = r_info >> 32, r_info & 0xFFFFFFFF
                sym = self.symbols[sym_index] if sym_index else None
                out.append(Reloc(target.name, r_offset, rtype, sym, r_addend))
        return out


def _cstr(raw: bytes, off: int) -> str:
    return raw[off:raw.index(b"\0", off)].decode("ascii")


# ---------------------------------------------------------------- conversion


def segment_of(segments: list[Segment], va: int, allow_end: bool = True) -> Segment | None:
    """Segment holding ``va``. An address one past a segment's end (a linker
    ``_end``-style symbol) belongs to that segment when ``allow_end``."""
    for seg in segments:
        if seg.contains(va):
            return seg
    if allow_end:
        for seg in segments:
            if va == seg.vaddr + seg.memsz:
                return seg
    return None


def read_be(seg: Segment, va: int, size: int) -> int:
    if not seg.in_file(va, size):
        raise PrxError(f"0x{va:x} (+{size}) is outside the file data of segment {seg.index}")
    return int.from_bytes(seg.data[va - seg.vaddr:va - seg.vaddr + size], "big")


def write_be(seg: Segment, va: int, size: int, value: int) -> None:
    if not seg.in_file(va, size):
        raise PrxError(f"0x{va:x} (+{size}) is outside the file data of segment {seg.index}")
    seg.data[va - seg.vaddr:va - seg.vaddr + size] = value.to_bytes(size, "big")


def toc_base(elf: Elf) -> int:
    """TOC base (r2) of the module: ``.got`` + 0x8000 (ELFv1 convention)."""
    got = elf.section(".got")
    if got is None:
        raise PrxError("no .got section: cannot locate the TOC")
    return got.addr + 0x8000


@dataclass(frozen=True)
class Toc:
    """The TOC base can lie past the end of its segment (it is .got + 0x8000),
    yet it moves with that segment, so it is always relocated against it."""
    value: int
    segment: Segment


def module_toc(elf: Elf) -> Toc:
    got = elf.section(".got")
    seg = segment_of(elf.segments, got.addr, allow_end=False) if got else None
    if seg is None:
        raise PrxError(".got is not in a LOAD segment")
    return Toc(toc_base(elf), seg)


def absolute_reloc(segments: list[Segment], loc: Segment, va: int, prx_type: int,
                   value: int, toc: Toc | None = None, null: bool = False) -> PrxReloc:
    """``null``: the value is a real null pointer (undefined weak symbol), not
    an address inside the module. Decided by the symbol, never by the value:
    segment 0 starts at 0, so 0 is also a valid module address."""
    if null:
        if value != 0:
            raise PrxError(f"0x{va:x}: undefined symbol with non-zero value 0x{value:x}")
        return PrxReloc(va - loc.vaddr, ABSOLUTE_INDEX, loc.index, prx_type, 0)
    if toc is not None and value == toc.value:
        return PrxReloc(va - loc.vaddr, toc.segment.index, loc.index, prx_type,
                        value - toc.segment.vaddr)
    target = segment_of(segments, value)
    if target is None:
        raise PrxError(f"0x{va:x}: value 0x{value:x} points outside the module")
    return PrxReloc(va - loc.vaddr, target.index, loc.index, prx_type, value - target.vaddr)


BRANCHES = {R_PPC64_REL24, R_PPC64_REL14, R_PPC64_REL14_BRTAKEN, R_PPC64_REL14_BRNTAKEN}


def branch_displacement(insn: int, rtype: int) -> int:
    """The displacement a linked b/bl (REL24) or bc (REL14) jumps by."""
    if insn & 2:
        raise PrxError(f"absolute branch 0x{insn:08x} (AA=1) cannot be relocated")
    if rtype == R_PPC64_REL24:
        disp = insn & 0x03FFFFFC
        return disp - (1 << 26) if disp & (1 << 25) else disp
    disp = insn & 0xFFFC
    return disp - (1 << 16) if disp & (1 << 15) else disp


def branch_target(elf: Elf, loc: Segment, va: int, rtype: int, s_plus_a: int, where: str) -> int:
    """Where the linked branch at ``va`` really goes.

    ELFv1: a function symbol is its .opd descriptor, and ld points a call to
    the code the descriptor names, not to S+A. Re-applying S+A would send the
    call into data (seen in RPCS3: bl into .opd, access violation). Accept the
    linked target when it is S+A or the code of the descriptor at S+A."""
    target = va + branch_displacement(read_be(loc, va, 4), rtype)
    if target == s_plus_a:
        return target
    opd = elf.section(".opd")
    if opd is not None and opd.addr <= s_plus_a < opd.addr + opd.size:
        seg = segment_of(elf.segments, s_plus_a, allow_end=False)
        if seg is not None and read_be(seg, s_plus_a, 8) == target:
            return target
    raise PrxError(f"{where}: branch goes to 0x{target:x}, but its symbol is 0x{s_plus_a:x} "
                   f"(neither that address nor the code of a descriptor there)")


def convert_relocations(elf: Elf) -> list[PrxReloc]:
    segments = elf.segments
    mtoc = module_toc(elf)
    toc, toc_seg = mtoc.value, mtoc.segment
    out: list[PrxReloc] = []
    alloc = {s.name for s in elf.sections if s.flags & SHF_ALLOC}

    for rel in elf.relocations():
        where = f"{rel.section}+0x{rel.offset:x} (type {rel.type})"
        if rel.type == R_PPC64_NONE:
            continue
        if rel.section not in alloc:
            continue  # e.g. .luna.opdfix, consumed below
        loc = segment_of(segments, rel.offset, allow_end=False)
        if loc is None:
            raise PrxError(f"{where}: location is in no LOAD segment")
        s_plus_a = (rel.symbol.value if rel.symbol else 0) + rel.addend

        if rel.type in ABSOLUTE:
            if rel.type == R_PPC64_TOC:
                value = read_be(loc, rel.offset, 8)
                if value != toc:
                    raise PrxError(f"{where}: TOC value 0x{value:x} != .got+0x8000 (0x{toc:x})")
            elif rel.type in (R_PPC64_ADDR64, R_PPC64_ADDR32):
                size = 8 if rel.type == R_PPC64_ADDR64 else 4
                value = read_be(loc, rel.offset, size)
                if value != s_plus_a & ((1 << (8 * size)) - 1):
                    raise PrxError(f"{where}: linked value 0x{value:x} != S+A 0x{s_plus_a:x}")
            else:
                value = s_plus_a
            if value >> 32:
                raise PrxError(f"{where}: value 0x{value:x} does not fit in 32 bits")
            null = rel.type != R_PPC64_TOC and (rel.symbol is None or rel.symbol.shndx == 0) \
                and rel.addend == 0
            out.append(absolute_reloc(segments, loc, rel.offset, ABSOLUTE[rel.type], value,
                                      mtoc if rel.type == R_PPC64_TOC else None, null))

        elif rel.type in PC_RELATIVE:
            if rel.type in BRANCHES:
                s_plus_a = branch_target(elf, loc, rel.offset, rel.type, s_plus_a, where)
            target = segment_of(segments, s_plus_a)
            if target is loc:
                continue  # moves with its segment
            prx_type = PC_RELATIVE[rel.type]
            if target is None or prx_type is None:
                raise PrxError(f"{where}: PC-relative reference across segments to 0x{s_plus_a:x}")
            out.append(PrxReloc(rel.offset - loc.vaddr, target.index, loc.index, prx_type,
                                s_plus_a - target.vaddr))

        elif rel.type in TOC_RELATIVE:
            target = segment_of(segments, s_plus_a)
            if target is not toc_seg:
                raise PrxError(
                    f"{where}: TOC-relative access to 0x{s_plus_a:x}, outside the TOC's segment "
                    f"(put the target section in the data segment of prx.ld)")

        else:
            raise PrxError(f"{where}: unsupported relocation type")

    return out


def apply_opd_fixups(elf: Elf) -> list[PrxReloc]:
    """Fill the 8-byte LV2 descriptors and the module info TOC from the
    ``.luna.opdfix`` table (see sdk/prx/prx_module.S)."""
    sec = elf.section(OPDFIX_SECTION)
    if sec is None:
        raise PrxError(f"no {OPDFIX_SECTION} section: link sdk/prx/prx_module.S into the module")
    segments = elf.segments
    mtoc = module_toc(elf)
    out: list[PrxReloc] = []
    table = elf.raw[sec.offset:sec.offset + sec.size]
    if len(table) % 24:
        raise PrxError(f"{OPDFIX_SECTION} size 0x{len(table):x} is not a multiple of 24")

    for kind, target, source in struct.iter_unpack(">QQQ", table):
        src_seg = segment_of(segments, source, allow_end=False)
        dst_seg = segment_of(segments, target, allow_end=False)
        if src_seg is None or dst_seg is None:
            raise PrxError(f"opdfix 0x{target:x} <- 0x{source:x}: address outside the module")
        code = read_be(src_seg, source, 8)
        toc = read_be(src_seg, source + 8, 8)
        if toc != mtoc.value:
            raise PrxError(f"opdfix: descriptor at 0x{source:x} has TOC 0x{toc:x}, "
                           f"module TOC is 0x{mtoc.value:x}")
        if code >> 32 or toc >> 32:
            raise PrxError(f"opdfix: descriptor at 0x{source:x} has a 64-bit address")
        if kind == OPDFIX_LV2_OPD:
            write_be(dst_seg, target, 4, code)
            write_be(dst_seg, target + 4, 4, toc)
            out.append(absolute_reloc(segments, dst_seg, target, R_PPC64_ADDR32, code))
            out.append(absolute_reloc(segments, dst_seg, target + 4, R_PPC64_ADDR32, toc, mtoc))
        elif kind == OPDFIX_TOC:
            write_be(dst_seg, target, 4, toc)
            out.append(absolute_reloc(segments, dst_seg, target, R_PPC64_ADDR32, toc, mtoc))
        else:
            raise PrxError(f"opdfix: unknown kind {kind}")
    return out


def check_relocs(relocs: list[PrxReloc]) -> None:
    seen: dict[tuple[int, int], PrxReloc] = {}
    for r in relocs:
        key = (r.index_addr, r.offset)
        if key in seen:
            raise PrxError(f"two relocations patch segment {r.index_addr} offset 0x{r.offset:x}")
        seen[key] = r


def build_prx(elf: Elf) -> bytes:
    if len(elf.segments) != 2:
        raise PrxError(f"expected 2 LOAD segments (text, data), found {len(elf.segments)}")
    text = elf.segments[0]
    if not text.flags & 1:
        raise PrxError("segment 0 must be the executable one")

    relocs = convert_relocations(elf) + apply_opd_fixups(elf)
    check_relocs(relocs)
    relocs.sort(key=lambda r: (r.index_addr, r.offset))

    info = elf.symbol(MODULE_INFO_SYMBOL).value
    if not text.in_file(info, MODULE_INFO_SIZE):
        raise PrxError("module info must be in the file data of segment 0")

    ehdr_size, phdr_size, align = 0x40, 0x38, 0x80
    phnum = len(elf.segments) + 1
    offset = _align(ehdr_size + phdr_size * phnum, align)
    layout = []
    for seg in elf.segments:
        layout.append(offset)
        offset = _align(offset + seg.filesz, align)
    reloc_offset = offset
    reloc_blob = b"".join(r.pack() for r in relocs)

    out = bytearray()
    ident = b"\x7fELF" + bytes([2, 2, 1, ELFOSABI_LV2]) + bytes(8)
    out += ident + struct.pack(">HHIQQQIHHHHHH", ET_PRX, EM_PPC64, 1, 0, ehdr_size, 0,
                               elf.e_flags, ehdr_size, phdr_size, phnum, 0x40, 0, 0)
    for seg, off in zip(elf.segments, layout):
        # p_paddr of segment 0 = file offset of the module info (RPCS3 reads it there).
        paddr = off + (info - seg.vaddr) if seg.index == 0 else 0
        out += struct.pack(">IIQQQQQQ", PT_LOAD, seg.flags, off, seg.vaddr, paddr,
                           seg.filesz, seg.memsz, align)
    out += struct.pack(">IIQQQQQQ", PT_SCE_PPURELA, 0, reloc_offset, 0, 0,
                       len(reloc_blob), 0, 8)
    for seg, off in zip(elf.segments, layout):
        out += bytes(off - len(out))
        out += seg.data
    out += bytes(reloc_offset - len(out))
    out += reloc_blob
    return bytes(out)


def _align(value: int, alignment: int) -> int:
    return (value + alignment - 1) & -alignment


# ---------------------------------------------------------------- CLI


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("input", help="ELF linked with sdk/prx/prx.ld and ppu-ld -q")
    ap.add_argument("output", help="PRX to write")
    ap.add_argument("-v", "--verbose", action="store_true", help="list the PRX relocations")
    args = ap.parse_args(argv)
    try:
        with open(args.input, "rb") as f:
            elf = Elf(f.read())
        prx = build_prx(elf)
    except PrxError as exc:
        print(f"prxgen: error: {exc}", file=sys.stderr)
        return 1
    with open(args.output, "wb") as f:
        f.write(prx)
    if args.verbose:
        for r in parse_prx_relocs(prx):
            print(f"seg{r.index_addr}+0x{r.offset:x} type {r.type} <- "
                  f"{'abs' if r.index_value == ABSOLUTE_INDEX else f'seg{r.index_value}'}"
                  f"+0x{r.value:x}")
    return 0


def parse_prx_relocs(prx: bytes) -> list[PrxReloc]:
    """Read back the relocation segment of a PRX (used by tests and -v)."""
    phoff, = struct.unpack_from(">Q", prx, 0x20)
    phnum, = struct.unpack_from(">H", prx, 0x38)
    for i in range(phnum):
        p_type, _f, off, _va, _pa, fsz, _msz, _al = struct.unpack_from(">IIQQQQQQ", prx,
                                                                        phoff + i * 0x38)
        if p_type == PT_SCE_PPURELA:
            return [PrxReloc(o, iv, ia, t, v) for o, _u, iv, ia, t, v in
                    struct.iter_unpack(">QHBBIQ", prx[off:off + fsz])]
    return []


if __name__ == "__main__":
    sys.exit(main())
