"""Host tests for tools/prx/prxgen.py.

The end-to-end tests load the generated PRX the way RPCS3's ppu_load_prx
does (rpcs3/Emu/Cell/PPUModule.cpp): each LOAD segment at an arbitrary
address, then every 0x700000A4 relocation applied. They then follow the
module info -> export table -> module_start descriptor chain, so a wrong
layout or a missed relocation fails here rather than in the emulator.
"""

import pathlib
import struct
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "prx"))

import prxgen  # noqa: E402

FIXTURE = ROOT / "tests" / "host" / "fixtures" / "hello.elf"
MODULE_START_NID = 0xBC9A0086
MODULE_STOP_NID = 0xAB779874


class LoadedPrx:
    """Memory image of a PRX after loading, following RPCS3's semantics."""

    def __init__(self, prx: bytes, bases: list[int]):
        self.mem: dict[int, bytearray] = {}
        assert prx[:4] == b"\x7fELF"
        e_type, e_machine = struct.unpack_from(">HH", prx, 16)
        assert (e_type, e_machine, prx[7]) == (0xFFA4, 21, 0x66)
        phoff, = struct.unpack_from(">Q", prx, 0x20)
        phnum, = struct.unpack_from(">H", prx, 0x38)
        progs = [struct.unpack_from(">IIQQQQQQ", prx, phoff + i * 0x38) for i in range(phnum)]
        loads = [p for p in progs if p[0] == prxgen.PT_LOAD]
        self.bases = bases
        for base, (_t, _f, off, _va, _pa, fsz, msz, _al) in zip(bases, loads):
            seg = bytearray(msz)
            seg[:fsz] = prx[off:off + fsz]
            self.mem[base] = seg
        for r in prxgen.parse_prx_relocs(prx):
            self._apply(r)
        # Module info: seg0 base + p_paddr - p_offset.
        _t, _f, off0, _va, paddr0, *_ = loads[0]
        self.module_info = bases[0] + paddr0 - off0

    def _locate(self, addr: int, size: int) -> tuple[bytearray, int]:
        for base, seg in self.mem.items():
            if base <= addr and addr + size <= base + len(seg):
                return seg, addr - base
        raise AssertionError(f"address 0x{addr:x} is not mapped")

    def read(self, addr: int, size: int) -> int:
        seg, off = self._locate(addr, size)
        return int.from_bytes(seg[off:off + size], "big")

    def write(self, addr: int, size: int, value: int) -> None:
        seg, off = self._locate(addr, size)
        seg[off:off + size] = (value & ((1 << (8 * size)) - 1)).to_bytes(size, "big")

    def _apply(self, r: prxgen.PrxReloc) -> None:
        raddr = self.bases[r.index_addr] + r.offset
        data = (0 if r.index_value == 0xFF else self.bases[r.index_value]) + r.value
        if r.type == 1:
            self.write(raddr, 4, data)
        elif r.type == 4:
            self.write(raddr, 2, data)
        elif r.type == 5:
            self.write(raddr, 2, data >> 16)
        elif r.type == 6:
            self.write(raddr, 2, (data >> 16) + (1 if data & 0x8000 else 0))
        elif r.type == 10:
            insn = self.read(raddr, 4)
            self.write(raddr, 4, (insn & ~0x03FFFFFC) | ((data - raddr) & 0x03FFFFFC))
        elif r.type == 38:
            self.write(raddr, 8, data)
        elif r.type == 57:
            half = self.read(raddr, 2)
            self.write(raddr, 2, (half & 3) | (data & 0xFFFC))
        else:
            raise AssertionError(f"relocation type {r.type} not applied by RPCS3")

    def specials(self) -> dict[int, int]:
        """NID -> address, from the module-management export entry."""
        start = self.read(self.module_info + 0x24, 4)
        end = self.read(self.module_info + 0x28, 4)
        out = {}
        addr = start
        while addr < end:
            size = self.read(addr, 1) or 0x2C
            attributes = self.read(addr + 4, 2)
            num_func = self.read(addr + 6, 2)
            num_var = self.read(addr + 8, 2)
            nids, addrs = self.read(addr + 0x14, 4), self.read(addr + 0x18, 4)
            if not attributes & 1 and attributes & 0x8000:
                for i in range(num_func + num_var):
                    out[self.read(nids + 4 * i, 4)] = self.read(addrs + 4 * i, 4)
            addr += size
        return out


def build_fixture_prx() -> tuple[prxgen.Elf, bytes]:
    elf = prxgen.Elf(FIXTURE.read_bytes())
    return elf, prxgen.build_prx(prxgen.Elf(FIXTURE.read_bytes()))


class EndToEnd(unittest.TestCase):
    BASES = [[0x10000000, 0x10010000], [0x30A70000, 0x00500000], [0x00010000, 0x7FFF0000]]

    def setUp(self):
        self.elf, self.prx = build_fixture_prx()

    def test_header(self):
        self.assertEqual(self.prx[:4], b"\x7fELF")
        self.assertEqual(self.prx[7], 0x66)
        self.assertEqual(struct.unpack_from(">HH", self.prx, 16), (0xFFA4, 21))

    def test_module_info(self):
        for bases in self.BASES:
            m = LoadedPrx(self.prx, bases)
            name = bytes(m.read(m.module_info + 4 + i, 1) for i in range(28)).rstrip(b"\0")
            self.assertEqual(name, b"LunaHello")
            toc = m.read(m.module_info + 0x20, 4)
            self.assertEqual(toc, bases[1] + prxgen.toc_base(self.elf) - self.elf.segments[1].vaddr)

    def test_module_start_and_stop_descriptors(self):
        start_code = self.elf.segments[0].vaddr  # .module_start is the first function
        for bases in self.BASES:
            m = LoadedPrx(self.prx, bases)
            sp = m.specials()
            self.assertEqual(set(sp), {MODULE_START_NID, MODULE_STOP_NID})
            toc = bases[1] + prxgen.toc_base(self.elf) - self.elf.segments[1].vaddr
            for nid in sp:
                code, opd_toc = m.read(sp[nid], 4), m.read(sp[nid] + 4, 4)
                self.assertEqual(opd_toc, toc)
                self.assertTrue(bases[0] <= code < bases[0] + len(m.mem[bases[0]]))
            self.assertEqual(m.read(sp[MODULE_START_NID], 4), bases[0] + start_code)

    def test_toc_entry_points_at_message(self):
        # module_start does `ld r4, -0x8000(r2)`: the first .got slot must hold
        # the address of the message string once loaded.
        message = self.elf.symbol("message").value - self.elf.segments[1].vaddr
        for bases in self.BASES:
            m = LoadedPrx(self.prx, bases)
            toc = m.read(m.module_info + 0x20, 4)
            ptr = m.read(toc - 0x8000, 8)
            self.assertEqual(ptr, bases[1] + message)
            text = bytes(m.read(ptr + i, 1) for i in range(37))
            self.assertEqual(text, b"[LunaSDK] hello from a GCC-built PRX\n")

    def test_relocations_sorted_and_unique(self):
        relocs = prxgen.parse_prx_relocs(self.prx)
        keys = [(r.index_addr, r.offset) for r in relocs]
        self.assertEqual(keys, sorted(set(keys)))


# ------------------------------------------------------------ unit tests


class FakeElf:
    """Just enough of prxgen.Elf for convert_relocations."""

    def __init__(self, relocs, got=0x10000):
        self.segments = [
            prxgen.Segment(0, 0, 0x0, 0x100, 0x100, 5, bytearray(0x100)),
            prxgen.Segment(1, 0, 0x10000, 0x100, 0x200, 6, bytearray(0x100)),
        ]
        self.sections = [
            prxgen.Section(1, ".text", 1, prxgen.SHF_ALLOC, 0, 0, 0x100, 0, 0, 0),
            prxgen.Section(2, ".got", 1, prxgen.SHF_ALLOC, got, 0, 8, 0, 0, 0),
            prxgen.Section(3, ".note", 1, 0, 0, 0, 0, 0, 0, 0),
            prxgen.Section(4, ".opd", 1, prxgen.SHF_ALLOC, 0x10080, 0, 0x30, 0, 0, 0),
        ]
        self._relocs = relocs

    def section(self, name):
        return next((s for s in self.sections if s.name == name), None)

    def relocations(self):
        return self._relocs


def link_branch(elf, site, target, opcode=0x48000001):
    """Writes the linked branch at `site` (default: bl) to `target`."""
    elf.segments[0].data[site:site + 4] = (opcode | ((target - site) & 0x03FFFFFC)).to_bytes(4, "big")


def sym(value, shndx=1):
    return prxgen.Symbol("s", value, shndx)


class Conversion(unittest.TestCase):
    def test_pack_layout(self):
        r = prxgen.PrxReloc(0x1234, 1, 0, 38, 0x8068)
        self.assertEqual(r.pack().hex(), "0000000000001234" "0000" "01" "00" "00000026"
                                         "0000000000008068")

    def test_segment_of_end_symbol(self):
        segs = FakeElf([]).segments
        self.assertIs(prxgen.segment_of(segs, 0x10200), segs[1])
        self.assertIsNone(prxgen.segment_of(segs, 0x10200, allow_end=False))
        self.assertIsNone(prxgen.segment_of(segs, 0x5000))

    def test_toc_relative_inside_toc_segment_needs_nothing(self):
        elf = FakeElf([prxgen.Reloc(".text", 0x10, prxgen.R_PPC64_TOC16_DS, sym(0x10008), 0)])
        self.assertEqual(prxgen.convert_relocations(elf), [])

    def test_toc_relative_across_segments_is_rejected(self):
        elf = FakeElf([prxgen.Reloc(".text", 0x10, prxgen.R_PPC64_TOC16_HA, sym(0x80), 0)])
        with self.assertRaisesRegex(prxgen.PrxError, "outside the TOC's segment"):
            prxgen.convert_relocations(elf)

    def test_rel24_same_segment_needs_nothing(self):
        elf = FakeElf([prxgen.Reloc(".text", 0x10, prxgen.R_PPC64_REL24, sym(0x40), 0)])
        link_branch(elf, 0x10, 0x40)
        self.assertEqual(prxgen.convert_relocations(elf), [])

    def test_call_through_descriptor_uses_linked_target(self):
        # ELFv1: the symbol is the .opd descriptor (0x10080, in the data
        # segment); ld points the bl at the code it names (0x40). S+A would
        # send the call into data (RPCS3 access violation, 2026-12-12).
        elf = FakeElf([prxgen.Reloc(".text", 0x10, prxgen.R_PPC64_REL24, sym(0x10080, 4), 0)])
        elf.segments[1].data[0x80:0x88] = (0x40).to_bytes(8, "big")
        link_branch(elf, 0x10, 0x40)
        self.assertEqual(prxgen.convert_relocations(elf), [])

    def test_branch_elsewhere_than_symbol_is_rejected(self):
        elf = FakeElf([prxgen.Reloc(".text", 0x10, prxgen.R_PPC64_REL24, sym(0x10080, 4), 0)])
        elf.segments[1].data[0x80:0x88] = (0x40).to_bytes(8, "big")
        link_branch(elf, 0x10, 0x44)
        with self.assertRaisesRegex(prxgen.PrxError, "branch goes to 0x44"):
            prxgen.convert_relocations(elf)

    def test_absolute_branch_is_rejected(self):
        elf = FakeElf([prxgen.Reloc(".text", 0x10, prxgen.R_PPC64_REL24, sym(0x40), 0)])
        link_branch(elf, 0x10, 0x40, opcode=0x48000003)
        with self.assertRaisesRegex(prxgen.PrxError, "absolute branch"):
            prxgen.convert_relocations(elf)

    def test_rel14_backward(self):
        elf = FakeElf([prxgen.Reloc(".text", 0x40, prxgen.R_PPC64_REL14, sym(0x10), 0)])
        elf.segments[0].data[0x40:0x44] = (0x40820000 | ((0x10 - 0x40) & 0xFFFC)).to_bytes(4, "big")
        self.assertEqual(prxgen.convert_relocations(elf), [])
        self.assertEqual(prxgen.branch_displacement(0x4082FFD0, prxgen.R_PPC64_REL14), -0x30)
        self.assertEqual(prxgen.branch_displacement(0x4BFFFFF1, prxgen.R_PPC64_REL24), -0x10)

    def test_rel32_across_segments_is_rejected(self):
        elf = FakeElf([prxgen.Reloc(".text", 0x10, prxgen.R_PPC64_REL32, sym(0x10010), 0)])
        with self.assertRaisesRegex(prxgen.PrxError, "across segments"):
            prxgen.convert_relocations(elf)

    def test_rel24_across_segments_is_kept(self):
        elf = FakeElf([prxgen.Reloc(".text", 0x10, prxgen.R_PPC64_REL24, sym(0x10010), 0)])
        link_branch(elf, 0x10, 0x10010)
        self.assertEqual(prxgen.convert_relocations(elf),
                         [prxgen.PrxReloc(0x10, 1, 0, prxgen.R_PPC64_REL24, 0x10)])

    def test_addr16_ha_uses_s_plus_a(self):
        elf = FakeElf([prxgen.Reloc(".text", 0x12, prxgen.R_PPC64_ADDR16_HA, sym(0x10000), 0x20)])
        self.assertEqual(prxgen.convert_relocations(elf),
                         [prxgen.PrxReloc(0x12, 1, 0, prxgen.R_PPC64_ADDR16_HA, 0x20)])

    def test_addr64_must_match_linked_value(self):
        elf = FakeElf([prxgen.Reloc(".got", 0x10000, prxgen.R_PPC64_ADDR64, sym(0x40), 0)])
        with self.assertRaisesRegex(prxgen.PrxError, "linked value"):
            prxgen.convert_relocations(elf)
        elf.segments[1].data[0:8] = (0x40).to_bytes(8, "big")
        self.assertEqual(prxgen.convert_relocations(elf),
                         [prxgen.PrxReloc(0, 0, 1, prxgen.R_PPC64_ADDR64, 0x40)])

    def test_address_zero_is_not_null(self):
        # Segment 0 starts at 0: a pointer to it must stay relative.
        elf = FakeElf([prxgen.Reloc(".got", 0x10000, prxgen.R_PPC64_ADDR64, sym(0x0), 0)])
        self.assertEqual(prxgen.convert_relocations(elf),
                         [prxgen.PrxReloc(0, 0, 1, prxgen.R_PPC64_ADDR64, 0)])

    def test_undefined_weak_is_absolute_null(self):
        elf = FakeElf([prxgen.Reloc(".got", 0x10000, prxgen.R_PPC64_ADDR64, sym(0, shndx=0), 0)])
        self.assertEqual(prxgen.convert_relocations(elf),
                         [prxgen.PrxReloc(0, 0xFF, 1, prxgen.R_PPC64_ADDR64, 0)])

    def test_toc_value_past_segment_end(self):
        elf = FakeElf([prxgen.Reloc(".got", 0x10000, prxgen.R_PPC64_TOC, None, 0)])
        elf.segments[1].data[0:8] = (0x18000).to_bytes(8, "big")
        self.assertEqual(prxgen.convert_relocations(elf),
                         [prxgen.PrxReloc(0, 1, 1, prxgen.R_PPC64_ADDR64, 0x8000)])

    def test_unknown_type_is_rejected(self):
        elf = FakeElf([prxgen.Reloc(".text", 0x10, 39, sym(0x10), 0)])  # ADDR16_HIGHER
        with self.assertRaisesRegex(prxgen.PrxError, "unsupported"):
            prxgen.convert_relocations(elf)

    def test_non_alloc_sections_are_ignored(self):
        elf = FakeElf([prxgen.Reloc(".note", 0x0, 39, sym(0x10), 0)])
        self.assertEqual(prxgen.convert_relocations(elf), [])

    def test_duplicate_relocations_are_rejected(self):
        r = prxgen.PrxReloc(0, 0, 1, 38, 0)
        with self.assertRaisesRegex(prxgen.PrxError, "two relocations"):
            prxgen.check_relocs([r, r])


if __name__ == "__main__":
    unittest.main()
