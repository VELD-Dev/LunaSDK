# PRX format (what the post-linker must produce)

Every item below is taken from RPCS3's loader (`master`, fetched 2026-12-10),
cited by file and function. Nothing here comes from memory. Anything not
covered by RPCS3 is listed under "Not yet verified" and must be checked
before it is relied on (the console loader may be stricter than RPCS3).

## ELF header

- `ELFCLASS64`, big-endian, `e_machine` = PPC64.
- `e_os_abi` = `0x66` (`elf_os::lv2`, `rpcs3/Loader/ELF.h`).
- `e_type` = `0xFFA4` (`elf_type::prx`, same file).

## Program headers (`ppu_load_prx`, `rpcs3/Emu/Cell/PPUModule.cpp`)

- `PT_LOAD` (`1`): each one is allocated anywhere (`vm::alloc`), so the
  module is fully relocatable. Segment index matters: relocations name
  segments by index.
- `0x700000A4`: relocation segment (`SCE_PPURELA`), an array of 0x18-byte
  entries:

  | Offset | Type | Field |
  | --- | --- | --- |
  | `+0x00` | u64 | offset inside the target segment |
  | `+0x08` | u16 | unknown (0) |
  | `+0x0A` | u8 | `index_value`: segment the value is relative to, `0xFF` = absolute |
  | `+0x0B` | u8 | `index_addr`: segment being patched |
  | `+0x0C` | u32 | relocation type |
  | `+0x10` | u64 | value (added to `index_value`'s base) |

  Types handled: `1` ADDR32, `4` ADDR16_LO, `5` ADDR16_HI, `6` ADDR16_HA,
  `10` REL24, `11` REL14, `38` ADDR64, `44` REL64, `57` ADDR16_LO_DS. Any other
  type is logged as an error, so the post-linker must reject it.
- Any other segment type is reported as unknown.

## Module info

Located at `seg0.addr + progs[0].p_paddr - progs[0].p_offset`, i.e.
**`p_paddr` of the first program header holds the file offset of the module
info**. Layout (`ppu_prx_library_info`):

| Offset | Type | Field |
| --- | --- | --- |
| `+0x00` | u16 | attributes |
| `+0x02` | u8[2] | version |
| `+0x04` | char[28] | module name |
| `+0x20` | u32 | TOC |
| `+0x24` | u32 | exports start |
| `+0x28` | u32 | exports end |
| `+0x2C` | u32 | imports start |
| `+0x30` | u32 | imports end |

These fields are used as-is after relocation, so each pointer needs an
ADDR32 relocation entry.

## Export table (`ppu_load_exports`)

Array of `ppu_prx_module_info` entries; each starts with its own size byte
(0 means `sizeof` = 0x2C):

| Offset | Type | Field |
| --- | --- | --- |
| `+0x00` | u8 | size |
| `+0x01` | u8 | unk |
| `+0x02` | u16 | version |
| `+0x04` | u16 | attributes: `0x1` library, `0x8000` module management |
| `+0x06` | u16 | num_func |
| `+0x08` | u16 | num_var |
| `+0x0A` | u16 | num_tlsvar |
| `+0x0C` | u8, u8, u8[2] | info hash, tls hash, unk |
| `+0x10` | u32 | name |
| `+0x14` | u32 | NID array |
| `+0x18` | u32 | address array |
| `+0x1C` | u32 | variable NIDs (imports) |
| `+0x20` | u32 | variable stubs (imports) |
| `+0x24` | u32, u32 | unk4, unk5 |

A management entry (`attributes` without `0x1`, with `0x8000`) lists the
specials. Each address points to an **8-byte OPD `{u32 code, u32 toc}`**
(`ppu_func_opd_t`, `rpcs3/Emu/Cell/PPUThread.h`). Special NIDs read by the
loader: `0xBC9A0086` start, `0xAB779874` stop, `0x3AB9A95E` exit,
`0x0D10FD3F` prologue, `0x330F7005` epilogue.

## Consequence for GCC output

`ppu-gcc -fPIC` (13.2.0) emits standard ELFv1 64-bit OPDs (24 bytes,
`R_PPC64_ADDR64` + `R_PPC64_TOC`) and TOC-relative code
(`R_PPC64_TOC16_DS`). The post-linker must therefore:

1. synthesise 8-byte LV2 OPDs for every exported function;
2. resolve TOC-relative relocations at link time (they don't move with the
   module, since the TOC lives in the same module), and turn only absolute
   relocations (`ADDR64`, `ADDR32`, `ADDR16_*`) into `0x700000A4` entries;
3. reject anything else with a clear error.

## Starting a module without liblv2 (`rpcs3/Emu/Cell/lv2/sys_prx.cpp`)

Syscall 481 (`_sys_prx_start_module(id, flags, opt)`), `opt` =
`{u64 size = 0x28, u64 cmd, u64 entry, u64 res, u64 entry2}`:

1. `cmd = 1`: the kernel returns the `module_start` descriptor address in
   `entry` (`~0` if none) and the prologue in `entry2`;
2. the caller runs `module_start(argc, argv)`;
3. `cmd = 2`, `res` = its result: `0` (`SYS_PRX_RESIDENT`) keeps the module,
   a non-zero low word unloads it.

`loader/bootstrap/bootstrap.S` does exactly this.

## Loading requires a SELF (`rpcs3/Crypto/unself.cpp`, `decrypt_self`)

Checked 2026-12-11, after the first phase 0 run failed with
`CELL_PRX_ERROR_UNSUPPORTED_PRX_TYPE, Failed to decrypt file`:
`decrypt_self` returns an empty file for anything that does not start with
`SCE\0`, **unless the game itself was booted from a `.elf`**. A game booted
from `EBOOT.BIN` can therefore only load SELF modules. An earlier note here
read the source the other way; it was wrong.

Fake (debug) SELFs are accepted: with `se_flags & 0x8000`,
`SELFDecrypter::LoadMetadata` builds one entry per segment ext header that
has data and `DecryptData` reads it as is. `MakeElf` writes the ELF header,
the segment data and the section headers, but **not the program headers**:
those come back only through the debug-SELF gap fill, which copies the bytes
between segments from the SELF, and which only runs when
`ext_hdr.shdr_offset != 0`. PSL1GHT's `fself` embeds the whole ELF verbatim
at `se_hsize` (0x800) and sets `shdr_offset`, so this works.
`tools/prx/unself.py` replays the path and the build checks every `.sprx`
with it.

## Not yet verified

- Console requirements (fake-signed SELF wrapping, module attributes).
- Import table layout (only needed once the loader calls system modules
  through imports rather than syscalls).
