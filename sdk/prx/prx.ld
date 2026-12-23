/*
 * Linker script for LunaSDK PRX modules (ppu-ld, ELFv1 64-bit).
 *
 * The output is NOT loadable as-is: tools/prx/prxgen.py turns it into a PRX.
 * Link with --emit-relocs (-Wl,-q) so prxgen can see every relocation.
 *
 * Segment 0 (R X): code, module info, export tables.
 * Segment 1 (R W): everything reached through the TOC (rodata, data, .opd,
 *                  .got/.toc, bss). Keeping all TOC-relative targets in the
 *                  TOC's own segment is what makes the module relocatable;
 *                  prxgen rejects any TOC-relative access that crosses
 *                  segments.
 */
OUTPUT_FORMAT("elf64-powerpc", "elf64-powerpc", "elf64-powerpc")
OUTPUT_ARCH(powerpc:common64)
ENTRY(module_start)

PHDRS
{
    text PT_LOAD FLAGS(5);  /* R X */
    data PT_LOAD FLAGS(6);  /* R W */
}

SECTIONS
{
    . = 0;
    .text : {
        *(.text .text.* .sfpr)
    } :text

    .luna.prx : {
        KEEP(*(.luna.modinfo))
        . = ALIGN(4);
        __luna_exports_start = .;
        KEEP(*(.luna.exports))
        __luna_exports_end = .;
        __luna_imports_start = .;
        __luna_imports_end = .;
        KEEP(*(.luna.nids))
        KEEP(*(.luna.addrs))
        KEEP(*(.luna.strings))
    } :text

    . = ALIGN(0x10000);
    .rodata : {
        /* GCC walks strings with lbzu, from a pointer to the byte before the
           first: with an object at the very start of the segment that pointer
           is outside the module, which prxgen refuses. */
        QUAD(0)
        *(.rodata .rodata.*)
    } :data
    .data   : {
        *(.data .data.*)
        . = ALIGN(8);
        KEEP(*(.luna.lv2opd))
        . = ALIGN(8);
        PROVIDE(__luna_hookreg_start = .);   /* LUNA_HOOK records, sdk/src/runtime.cpp */
        KEEP(*(.luna.hookreg))
        PROVIDE(__luna_hookreg_end = .);
    } :data
    .opd    : { KEEP(*(.opd)) } :data
    .got    : { *(.got) *(.toc) } :data
    .bss    : { *(.bss .bss.* .sbss .sbss.*) *(COMMON) } :data

    /* Read by prxgen, never loaded. */
    .luna.opdfix 0 : { KEEP(*(.luna.opdfix)) }

    /DISCARD/ : { *(.eh_frame*) *(.comment) *(.note*) *(.gnu.attributes) }
}
