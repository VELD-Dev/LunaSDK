# Pilot game: Ratchet & Clank Future: A Crack in Time

Phase 0 pins the exact build every address in `symbols/acit/` refers to.
Nothing outside this file may assume a different build.

| Item | Value | Evidence |
| --- | --- | --- |
| Game | Ratchet & Clank Future: A Crack in Time | |
| Internal title ID | `BCUS98124` | content ID string `UP9000-BCUS98124_00` in the EBOOT |
| Region | US (`UP9000`) | content ID |
| Distribution | PSN `NPUA80966` (chosen 2026-12-10) | RPCS3 cache folder `NPUA80966_BCUS98124` |
| App version (`APP_VER`) | `01.20` (`VERSION` `01.00`, `PS3_SYSTEM_VER` `04.3000`) | `PARAM.SFO` of the installed `NPUA80966` |
| Decrypted EBOOT SHA-1 | `4bd056916d41d060ea784c9bfd6790af56c71ed3` | `sha1sum EBOOT.elf` (14,515,416 bytes); identical for the Ghidra copy and the RPCS3 install |
| Encrypted `EBOOT.BIN` SHA-1 | `25fa5de68bc7be9313f2987150f546e3fc43cfc8` | `sha1sum EBOOT.BIN` (14,518,160 bytes) |
| RPCS3 install | Flatpak, `~/.var/app/net.rpcs3.RPCS3/config/rpcs3/dev_hdd0/game/NPUA80966` | |
| Ghidra project path | `/A Crack In Time/EBOOT.elf` | shared project `Ratchet Future.gpr` |

The symbol file for this build is `symbols/acit/NPUA80966-01.20.yaml`.

## Binary facts (measured from the ELF headers)

ELF64 PowerPC big-endian, `EXEC`, statically linked, stripped (section names
removed), 4-byte pointers (LV2 ABI).

| Region | Value |
| --- | --- |
| `LOAD[0]` (R E) | VA `0x10000`, file/mem size `0xC09560` |
| `LOAD[1]` (RW) | VA `0xC20000`, file size `0x1C527C`, mem size `0x516630` |
| Entry descriptor | `0xCA6B58` |
| `sys_process_param` (`PT 0x60000001`) | `0xC19500`, magic `0x13BCC5F6` |
| `sys_process_prx_param` (`PT 0x60000002`) | `0xC19520`, magic `0x1B434CEC` |
| Import stubs (`libstub`) | `0xA4A2DC` – `0xA4A5F4` |
| Exports (`libent`) | empty (`0xA4A2D4` – `0xA4A2D4`) |

### Imported modules

`cellHttp` (28), `cellHttpUtil` (2), `cellSsl` (11), `cellSysutil` (30),
`cellNetCtl` (12), `sceNp` (18), `cellUserInfo` (1), `sysPrxForUser` (27),
`sys_net` (8), `sys_fs` (19), `sys_io` (12), `cellGcmSys` (16), `cellAudio` (7),
`cellSysmodule` (4), `cellSpurs` (36), `sceNpTrophy` (11), `cellGame` (1),
`cellRtc` (2).

PRX-related `sysPrxForUser` imports, names checked by recomputing each NID
(SHA-1 of the name + the standard 16-byte suffix, first 4 bytes little-endian):

| NID | Name | Stub slot |
| --- | --- | --- |
| `0x26090058` | `sys_prx_load_module` | `0xC5CAE4` |
| `0xAA6D9BFF` | `sys_prx_load_module_on_memcontainer` | `0xC5CAF0` |
| `0x42B23552` | `sys_prx_register_library` | `0xC5CAB8` |
| `0xA2C7BA64` | `sys_prx_exitspawn_with_level` | `0xC5CACC` |

`sys_prx_start_module` (`0x9F18429D`) is **not** imported. Starting a loaded
module therefore needs the LV2 syscall directly, or an import added by the
bootstrap. Three `sysPrxForUser` NIDs remain unnamed: `0x2C847572`,
`0x4643BA6E`, `0x96328741`.

## Phase 3 findings (static analysis, 2026-12-11)

Declared in `decls/acit/` and `symbols/acit/NPUA80966-01.20.yaml` with status
`named`; the in-game checks are in
[procedures/acit-phase3-symbols.md](procedures/acit-phase3-symbols.md).

| What | Where | Notes |
| --- | --- | --- |
| Moby array | `Moby_Table` `0xF5CE00` (`MobyTable`, 0x80 bytes) | `+0x0` array of 0x180-byte `MobyInstance`, `+0x18` last valid index (-1 = empty) |
| Moby → update object | `MobyInstance+0x40` | The class object; its fields are the `.fields` offsets. Back link: `MobyBaseUpdate+0x14` |
| Handle → moby | `Moby_FromHandle` `0x4F950C` | Low 16 bits index the array; valid only if `+0x44` equals the handle. Inlined about 2300 times |
| Hero | `Hero_Get` `0x16ACA8` | Player entries are 0x50 bytes in the players singleton (`0xEE7600`) |
| Level load | `Level_StartGameplay` `0x21703C` | State 5 of the level-load state machine `0x32AD34`, after the data is in |
| Current level | `Level_Current` `0xEF7D90` | `Level` enum of the `.fields` |

Assumptions of the plan:

| Assumption | Static result | In game |
| --- | --- | --- |
| Settings used in place | Holds so far: `.fields` offsets are the update object's offsets (class number at +4, moby at +0x14 are themselves `.fields` fields) | Confirmed 2026-12-11 (procedure step 5): in Zolar Forest the SimplePathFollower values at the `.fields` offsets (+0x130, +0x14C) equal ReLunacy's, instance by instance |
| Class table holds update functions | Holds, through vtables: the 1204 classes with a vtable all have it in writable data (`0xC20448`–`0xC5C7CF`); slot 6 is Update (set in 1141). 151 of 180 named `*_Update` are reached only through vtables; the other direct calls are mostly a child's Update calling its parent's | Confirmed 2026-12-11 (procedure step 4): Ratchet's Update (`0x1705C4`) is called every frame by a `bctrl` in `0x2A1E28`, which runs slot 6 of each moby's update object |
| Script functions have plain-text names | Holds: 71 `{const char* name, OPD}` tables (Lua base library, Scaleform, and the game's: e.g. `"get_hero"` at `0xC8D818`); 1101 entries match a `lua_<name>` function | Static data, no check needed |

Consequences for phase 5: a vtable entry is a 4-byte OPD pointer in writable
data, so a table hook needs no code write. It replaces one class's slot: the
game's virtual calls on that class go through it, but a subclass calling the
parent's Update directly does not. A code hook on the function catches both.

Observation (2026-12-11, Zolar Forest, 7 instances): the moby table index
equalled the instance's position in ReLunacy's layer 0 (reference ID
`0xF000` + index): Fish_Bridge_A/B/C = mobies 0–2, pterodactyl1–4 = mobies
`0x27`–`0x2A`. Not checked for other layers or levels.
