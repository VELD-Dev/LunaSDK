/*
 * PRX module info and export table for LunaSDK modules.
 *
 * Layouts follow RPCS3's PRX loader (see docs/prx-format.md):
 *   - module info (ppu_prx_library_info), found through p_paddr of segment 0;
 *   - one "module management" export entry (attributes 0x8000) listing
 *     module_start and module_stop;
 *   - each export address points to an 8-byte LV2 descriptor {u32 code, u32 toc}.
 *
 * GCC emits 24-byte ELFv1 descriptors, so the 8-byte ones are left zero here
 * and filled by tools/prx/prxgen.py from the .luna.opdfix table.
 *
 * Define LUNA_PRX_NAME (string, max 27 chars) when assembling.
 */
#ifndef LUNA_PRX_NAME
#error "LUNA_PRX_NAME must be defined"
#endif

    .section .luna.modinfo, "a"
    .balign 4
    .globl __luna_module_info
__luna_module_info:
    .short  0x0000              /* attributes */
    .byte   1, 1                /* version */
1:  .ascii  LUNA_PRX_NAME
    .space  28 - (. - 1b)       /* name[28], zero padded */
    .long   0                   /* toc: filled by prxgen (opdfix kind 2) */
    .long   __luna_exports_start
    .long   __luna_exports_end
    .long   __luna_imports_start
    .long   __luna_imports_end

    .section .luna.exports, "a"
    .balign 4
    .byte   0x1C                /* size */
    .byte   0
    .short  0                   /* version */
    .short  0x8000              /* attributes: module management */
    .short  2                   /* num_func */
    .short  0                   /* num_var */
    .short  0                   /* num_tlsvar */
    .byte   0, 0, 0, 0          /* info hash, tls hash, unk[2] */
    .long   0                   /* name: none for the management entry */
    .long   __luna_mgmt_nids
    .long   __luna_mgmt_addrs

    .section .luna.nids, "a"
    .balign 4
__luna_mgmt_nids:
    .long   0xBC9A0086          /* module_start (RPCS3 PPUModule.cpp) */
    .long   0xAB779874          /* module_stop */

    .section .luna.addrs, "a"
    .balign 4
__luna_mgmt_addrs:
    .long   __luna_lv2opd_start
    .long   __luna_lv2opd_stop

    .section .luna.lv2opd, "aw"
    .balign 8
__luna_lv2opd_start:
    .long   0, 0
__luna_lv2opd_stop:
    .long   0, 0

/*
 * Fixups for prxgen, 24 bytes each: u64 kind, u64 target, u64 source.
 *   kind 1: write the 8-byte LV2 descriptor at target from the ELFv1
 *           descriptor at source.
 *   kind 2: write the u32 TOC of the ELFv1 descriptor at source to target.
 */
    .section .luna.opdfix, ""
    .quad   1, __luna_lv2opd_start, module_start
    .quad   1, __luna_lv2opd_stop,  module_stop
    .quad   2, __luna_module_info + 0x20, module_start
