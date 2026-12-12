#!/usr/bin/env python3
"""rpcs3patch: RPCS3 patch tooling for LunaModLoader.

  ppu-hash <EBOOT.elf>
      Print the RPCS3 executable hash ("PPU-<sha1>") of a decrypted EBOOT,
      computed as rpcs3/Emu/Cell/PPUModule.cpp (ppu_load_exec) does: SHA-1
      over every program header's p_type and p_flags (big-endian u32), plus
      p_vaddr, p_memsz (big-endian u64) and the file data of each non-empty
      LOAD segment.

  bootstrap --bin bootstrap.bin --symbols <symbols.yaml> [--hook NAME]... [--out patch.yml]
      Write the patch that runs the bootstrap before the game's entry code:
      a `calloc` on the entry's first instruction, then the bootstrap words,
      then the displaced instruction and the hook directory. RPCS3 ends the
      cave with a branch back to entry + 4 (Utilities/bin_patch.cpp,
      patch_type::code_alloc). With --hook, also one hook stub per named
      function and the fixed table they read (docs/hooks.md).
"""

from __future__ import annotations

import argparse
import hashlib
import struct
import sys

import yaml


def ppu_hash(elf: bytes) -> str:
    if elf[:4] != b"\x7fELF" or elf[4] != 2 or elf[5] != 2:
        raise ValueError("not a big-endian ELF64 file")
    phoff, = struct.unpack_from(">Q", elf, 0x20)
    phentsize, phnum = struct.unpack_from(">HH", elf, 0x36)
    sha = hashlib.sha1()
    for i in range(phnum):
        p_type, p_flags, off, vaddr, _pa, filesz, memsz, _al = struct.unpack_from(
            ">IIQQQQQQ", elf, phoff + i * phentsize)
        sha.update(struct.pack(">II", p_type, p_flags))
        if p_type == 1 and memsz:
            sha.update(struct.pack(">QQ", vaddr, memsz))
            sha.update(elf[off:off + filesz])
    return "PPU-" + sha.hexdigest()


def is_pc_relative(insn: int) -> bool:
    """True for instructions whose meaning depends on their address or that
    transfer control: they cannot be moved into the cave."""
    primary = insn >> 26
    if primary in (16, 18):  # bc, b
        return True
    if primary == 19:
        xo = (insn >> 1) & 0x3FF
        if xo in (16, 528):  # bclr, bcctr
            return True
    if insn & 0xFC1FFFFF == 0x7C0802A6:  # mflr: reads the caller's LR, which the cave changes
        return True
    return False


# Hook stubs (docs/hooks.md). Under RPCS3's PPU LLVM recompiler, code written
# at runtime never runs, so every code hook needs a stub placed by this patch,
# before compilation. The stub reads a pointer from a fixed table the loader
# fills: 0 = not hooked (run the function), otherwise jump to the loader.
HOOK_TABLE = 0x0FFF0000          # last 64 KiB of main memory, see docs/hooks.md
HOOK_TABLE_SIZE = 0x10000
HOOK_MAX = HOOK_TABLE_SIZE // 4
DIRECTORY_MAGIC = 0x4C484B31     # "LHK1"
DIRECTORY_VERSION = 1
R11_TO_ORIGINAL = 36             # stub word 11 (the original) - stub word 2 (where r11 points)


class HookError(ValueError):
    """A function cannot be hooked by a stub."""


def _lis(rt: int, imm: int) -> int: return (15 << 26) | (rt << 21) | (imm & 0xFFFF)
def _addi(rt: int, ra: int, imm: int) -> int: return (14 << 26) | (rt << 21) | (ra << 16) | (imm & 0xFFFF)
def _ori(ra: int, rs: int, imm: int) -> int: return (24 << 26) | (rs << 21) | (ra << 16) | (imm & 0xFFFF)


def _ha(v: int) -> int: return ((v + 0x8000) >> 16) & 0xFFFF


def relocate_entry(insn: int, pc: int) -> list[int]:
    """The words that do what `insn` did at `pc`, from anywhere.

    Only branches depend on their address on the Cell PPU. b/bl become an
    absolute jump through CTR (r12 is free at a function's entry); a relative
    bc cannot be expressed in the stub's fixed layout and is refused.
    bclr/bcctr and absolute branches move as they are."""
    primary = insn >> 26
    aa, lk = insn & 2, insn & 1
    if primary == 18 and not aa:
        disp = insn & 0x03FFFFFC
        if disp & 0x02000000:
            disp -= 0x04000000
        target = (pc + disp) & 0xFFFFFFFF
        return [_lis(12, target >> 16), _ori(12, 12, target), 0x7D8903A6,     # mtctr r12
                0x4E800421 if lk else 0x4E800420]                                # bctrl / bctr
    if primary == 16 and not aa:
        raise HookError(f"0x{pc:08X}: entry instruction 0x{insn:08X} is a relative conditional branch")
    return [insn]


def hook_stub(code: int, insn: int, slot: int) -> list[int]:
    """Cave words for a hook stub at function `code` whose first instruction
    is `insn`, reading table slot `slot`. RPCS3 appends the branch back to
    code + 4. On the way to the loader: r11 = stub + 8 (the original is at
    r11 + R11_TO_ORIGINAL), r12 = the slot's address. Only registers free at
    a function's entry are used: r0, r11, r12, CR0, CTR (LR is restored)."""
    if not 0 <= slot < HOOK_MAX:
        raise HookError(f"slot {slot} out of the table")
    addr = HOOK_TABLE + 4 * slot
    return [
        0x7C0802A6,                      # 0  mflr  r0
        0x429F0005,                      # 1  bcl   20,31,2f   (LR = stub + 8)
        0x7D6802A6,                      # 2  mflr  r11
        0x7C0803A6,                      # 3  mtlr  r0
        _lis(12, _ha(addr)),             # 4  lis   r12, slot@ha
        _addi(12, 12, addr),             # 5  addi  r12, r12, slot@l
        0x800C0000,                      # 6  lwz   r0, 0(r12)
        0x2C000000,                      # 7  cmpwi r0, 0
        0x4182000C,                      # 8  beq   11
        0x7C0903A6,                      # 9  mtctr r0
        0x4E800420,                      # 10 bctr
    ] + relocate_entry(insn, code)       # 11 the original: entry instruction, then RPCS3's b code+4


def directory(codes: list[int], table: int) -> list[int]:
    """Read by the loader through module_start's second argument
    (loader/hook/hook.cpp): magic, version, table, count, then the code
    address of the function using each slot."""
    return [DIRECTORY_MAGIC, DIRECTORY_VERSION, table, len(codes)] + codes


def find_symbol(db: dict, name: str) -> dict:
    for sym in db.get("symbols", []):
        if sym.get("name") == name:
            return sym
    raise KeyError(f"symbol {name} not in the symbol database")


def bootstrap_patch(blob: bytes, db: dict, loader_path: str | None = None,
                    hooks: list[str] | None = None, raw: list[tuple[str, int, int]] | None = None) -> str:
    """The RPCS3 patch: the bootstrap, and a hook stub for each function in
    `hooks` (verified or named symbols) and in `raw` ((label, code address,
    first instruction): targets of unsafe mods, checked by the caller)."""
    if len(blob) % 4:
        raise ValueError("bootstrap size is not a multiple of 4")
    if loader_path is not None and loader_path.encode() + b"\0" not in blob:
        raise ValueError(f"bootstrap does not contain the loader path {loader_path!r}")
    notes = (f"Loads {loader_path} before the game starts." if loader_path
             else "Loads LunaModLoader before the game starts.")
    hooks = sorted(set(hooks or []))
    raw = sorted(raw or [], key=lambda r: r[1])
    if len(hooks) + len(raw) > HOOK_MAX:
        raise ValueError(f"{len(hooks) + len(raw)} hooked functions, at most {HOOK_MAX}")
    if hooks or raw:
        notes += f" Hook stubs: {len(hooks) + len(raw)}."
    entry = find_symbol(db, "process_entry")
    code, insn = int(entry["code"]), int(entry["first_insn"])
    if is_pc_relative(insn):
        raise ValueError(f"entry instruction 0x{insn:08X} is PC-relative or a branch")

    stubs = []
    for slot, name in enumerate(hooks):
        sym = find_symbol(db, name)
        if sym.get("kind") != "function" or sym.get("code") is None or sym.get("first_insn") is None:
            raise ValueError(f"{name}: not a function with a code address and first instruction")
        if sym.get("status") not in ("verified", "named"):
            raise ValueError(f"{name}: status {sym.get('status')!r}; only verified or named functions are hooked by name")
        f_code, f_insn = int(sym["code"]), int(sym["first_insn"])
        try:
            stubs.append((name, f_code, hook_stub(f_code, f_insn, slot)))
        except HookError as exc:
            raise ValueError(f"{name}: {exc}") from None
    for label, f_code, f_insn in raw:
        try:
            stubs.append((label, f_code, hook_stub(f_code, f_insn, len(stubs))))
        except HookError as exc:
            raise ValueError(f"{label}: {exc}") from None
    codes = [c for _, c, _ in stubs]
    if len(set(codes)) != len(codes):
        raise ValueError("two hook stubs for the same function")

    dir_words = directory([c for _, c, _ in stubs], HOOK_TABLE if stubs else 0)
    # After the displaced instruction: a branch over the directory, to the
    # branch back that RPCS3 appends.
    words = [w for (w,) in struct.iter_unpack(">I", blob)] + [insn, 0x48000000 | (4 * (len(dir_words) + 1))]
    displaced_at = len(words) - 2
    words += dir_words

    lines = [
        "Version: 1.2",
        "",
        f"# LunaModLoader bootstrap for {db['title']} ({db['title_id']} {db['app_ver']}).",
        "# Generated by tools/rpcs3patch/rpcs3patch.py from loader/bootstrap/bootstrap.S",
        "# and symbols/. Do not edit: regenerate.",
        f"{db['rpcs3_ppu_hash']}:",
        '  "LunaModLoader bootstrap":',
        "    Games:",
        f'      "{db["title"]}":',
        f"        {db['title_id']}: [ {db['app_ver']} ]",
        '    Author: "LunaSDK"',
        f'    Notes: "{notes}"',
        "    Patch Version: 1.0",
        "    Patch:",
    ]
    if stubs:
        # rw (offset bits 0-1 = 3): read and write, not executable.
        lines.append(f"      - [ alloc, 0x{HOOK_TABLE | 3:08X}, 0x{HOOK_TABLE_SIZE:X} ] # hook table, filled by the loader")
    lines.append(f"      - [ calloc, 0x{code:08X}, {len(words)} ] # cave entered from process_entry")
    for i, w in enumerate(words):
        if i == displaced_at:
            note = "displaced process_entry instruction"
        elif i == displaced_at + 1:
            note = "branch over the hook directory"
        elif i == displaced_at + 2:
            note = "hook directory"
        else:
            note = f"+0x{i * 4:03X}"
        lines.append(f"      - [ be32, 0x{code:08X}, 0x{w:08X} ] # {note}")
    for slot, (name, f_code, stub) in enumerate(stubs):
        lines.append(f"      - [ calloc, 0x{f_code:08X}, {len(stub)} ] # hook stub {slot}: {name}")
        for i, w in enumerate(stub):
            lines.append(f"      - [ be32, 0x{f_code:08X}, 0x{w:08X} ]"
                         + (" # displaced entry instruction" if i == 11 else ""))
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    h = sub.add_parser("ppu-hash")
    h.add_argument("elf")
    b = sub.add_parser("bootstrap")
    b.add_argument("--bin", required=True)
    b.add_argument("--symbols", required=True)
    b.add_argument("--out")
    b.add_argument("--loader-path", help="path compiled into the blob (checked, shown in Notes)")
    b.add_argument("--hook", action="append", default=[], metavar="NAME",
                   help="function to give a hook stub (repeatable)")
    args = ap.parse_args(argv)

    if args.cmd == "ppu-hash":
        with open(args.elf, "rb") as f:
            print(ppu_hash(f.read()))
        return 0

    with open(args.bin, "rb") as f:
        blob = f.read()
    with open(args.symbols, encoding="utf-8") as f:
        db = yaml.safe_load(f)
    try:
        text = bootstrap_patch(blob, db, args.loader_path, args.hook)
    except (KeyError, ValueError) as exc:
        print(f"rpcs3patch: error: {exc}", file=sys.stderr)
        return 1
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
