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
