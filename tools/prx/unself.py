#!/usr/bin/env python3
"""Rebuild the ELF RPCS3 extracts from a fake (debug) SELF, to check a wrapped PRX.

RPCS3 only loads a module through sys_prx_load_module if it is a SELF, unless
the game itself was booted from a .elf (`decrypt_self`, rpcs3/Crypto/unself.cpp).
LunaSDK wraps its PRXs with the toolchain's `fself` (fake SELF, se_flags 0x8000,
nothing encrypted). This module replays RPCS3's fake-SELF path so the build can
prove the SELF gives back the exact PRX, without an emulator:

  SELFDecrypter::LoadHeaders   headers, program headers, segment ext headers
  SELFDecrypter::LoadMetadata  0x8000 branch: one entry per segment ext header
                               with data (size != 0, offset >= se_hsize)
  SELFDecrypter::DecryptData   0x8000 branch: data read as-is
  SELFDecrypter::MakeElf       WriteElf (ELF header, segment data, section
                               headers), then the debug-SELF gap fill, which is
                               the only thing that restores the program headers

Layouts from rpcs3/Crypto/unself.h (SceHeader, ext_hdr, segment_ext_header),
RPCS3 master fetched 2026-12-11. Compressed segments (zlib) are refused: fself
does not produce them and LunaSDK does not need them.

Usage: unself.py <input.sprx> <expected.prx>   exit 0 if identical
"""

from __future__ import annotations

import struct
import sys

SCE_MAGIC = 0x53434500           # "SCE\0"
FAKE_SELF_FLAG = 0x8000          # se_flags: debug/fake SELF, no metadata
SCE_HEADER = ">IIHHIQQ"          # se_magic, se_hver, se_flags, se_type, se_meta, se_hsize, se_esize
EXT_HEADER = ">9Q"               # version, prog id, ehdr, phdr, shdr, seg ext, version hdr,
                                 # supplemental offset, supplemental size
SEG_EXT_HEADER = ">QQIIQ"        # offset, size, compression, unknown, encryption
ELF64_EHDR_SIZE = 0x40
ELF64_PHDR = ">IIQQQQQQ"         # type, flags, offset, vaddr, paddr, filesz, memsz, align
ELF64_SHDR_SIZE = 0x40
SHT_NOBITS = 8


class SelfError(Exception):
    pass


class _Stream:
    """fs::make_stream<std::vector<u8>>: writes past the end zero-extend."""

    def __init__(self) -> None:
        self.buf = bytearray()

    def write(self, pos: int, data: bytes) -> None:
        end = pos + len(data)
        if end > len(self.buf):
            self.buf.extend(b"\0" * (end - len(self.buf)))
        self.buf[pos:end] = data


def rpcs3_unself(data: bytes) -> bytes:
    """Return the ELF RPCS3's decrypt_self produces from a fake SELF."""
    if len(data) < 0x70:
        raise SelfError("file too small for a SELF")
    magic, _hver, flags, _type, _meta, hsize, _esize = struct.unpack_from(SCE_HEADER, data, 0)
    if magic != SCE_MAGIC:
        raise SelfError("not a SELF (no SCE\\0 magic)")
    if not flags & FAKE_SELF_FLAG:
        raise SelfError(f"not a fake SELF (se_flags 0x{flags:04x} lacks 0x8000)")
    (_ver, _prog_id, ehdr_off, phdr_off, shdr_off, seg_ext_off,
     _version_off, _supp_off, _supp_size) = struct.unpack_from(EXT_HEADER, data, 0x20)

    ehdr = data[ehdr_off:ehdr_off + ELF64_EHDR_SIZE]
    if len(ehdr) != ELF64_EHDR_SIZE or ehdr[:4] != b"\x7fELF":
        raise SelfError("no ELF header at ext_hdr.ehdr_offset")
    if ehdr[4] != 2:
        raise SelfError("only 64-bit ELFs are handled")
    e_shoff, = struct.unpack_from(">Q", ehdr, 0x28)
    e_phnum, e_shentsize, e_shnum = struct.unpack_from(">HHH", ehdr, 0x38)

    phdrs = [struct.unpack_from(ELF64_PHDR, data, phdr_off + i * 0x38) for i in range(e_phnum)]
    segs = [struct.unpack_from(SEG_EXT_HEADER, data, seg_ext_off + i * 0x20) for i in range(e_phnum)]
    shdrs = [data[shdr_off + i * ELF64_SHDR_SIZE:shdr_off + (i + 1) * ELF64_SHDR_SIZE]
             for i in range(e_shnum)]

    # LoadMetadata, 0x8000 branch.
    meta = []
    for i, (offset, size, compression, _unk, _enc) in enumerate(segs):
        if size == 0 or offset < hsize:
            continue
        if compression == 2:
            raise SelfError(f"segment {i} is zlib-compressed (not supported)")
        meta.append((i, offset, size))

    # WriteElf.
    out = _Stream()
    out.write(0, ehdr)
    for i, offset, size in meta:
        out.write(phdrs[i][2], data[offset:offset + size])
    if shdr_off != 0:
        for k, shdr in enumerate(shdrs):
            out.write(e_shoff + k * e_shentsize, shdr)

    # MakeElf, debug-SELF gap fill.
    if shdr_off != 0:
        regions = []
        for i, (offset, size, *_rest) in enumerate(segs):
            if offset < hsize:
                continue
            p_offset, p_filesz = phdrs[i][2], phdrs[i][5]
            regions.append((p_offset, p_offset + p_filesz, offset + size))
        table = e_shnum * e_shentsize
        regions.append((e_shoff, e_shoff + table, shdr_off + table))
        regions.sort(key=lambda r: r[0])

        self_size = len(data)
        elf_cursor, self_cursor = 0, hsize
        for elf_off, elf_end, self_end in regions:
            if elf_cursor < elf_off and self_cursor < self_size:
                avail = min(elf_off - elf_cursor, self_size - self_cursor)
                if avail > 0:
                    out.write(elf_cursor, data[self_cursor:self_cursor + avail])
            elf_cursor, self_cursor = elf_end, self_end

        elf_file_end = e_shoff + table
        for shdr in shdrs:
            sh_type, = struct.unpack_from(">I", shdr, 4)
            sh_offset, sh_size = struct.unpack_from(">QQ", shdr, 0x18)
            if sh_type != SHT_NOBITS and sh_size > 0:
                elf_file_end = max(elf_file_end, sh_offset + sh_size)
        if self_cursor < self_size and elf_cursor < elf_file_end:
            remaining = min(elf_file_end - elf_cursor, self_size - self_cursor)
            if remaining > 0:
                out.write(elf_cursor, data[self_cursor:self_cursor + remaining])

    return bytes(out.buf)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2:
        print(__doc__.strip().splitlines()[-1], file=sys.stderr)
        return 2
    with open(args[0], "rb") as f:
        self_data = f.read()
    with open(args[1], "rb") as f:
        expected = f.read()
    try:
        elf = rpcs3_unself(self_data)
    except SelfError as exc:
        print(f"unself: {args[0]}: {exc}", file=sys.stderr)
        return 1
    if elf != expected:
        first = next((i for i, (a, b) in enumerate(zip(elf, expected)) if a != b),
                     min(len(elf), len(expected)))
        print(f"unself: {args[0]}: RPCS3 would extract a different ELF than {args[1]} "
              f"(sizes {len(elf)} vs {len(expected)}, first difference at 0x{first:x})",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
