/*
 * int32_t luna_lv2_call(const void* descriptor, uint64_t a, uint64_t b)
 *
 * Calls the function an lv2 descriptor {u32 code, u32 toc} names, with
 * (a, b) in r3, r4, and returns its s32 result. The caller's TOC (r2) is
 * saved and restored. Same sequence as the bootstrap's module_start call.
 * ELFv1: this file defines the .opd entry itself.
 */
    .section .opd, "aw"
    .align  3
    .globl  luna_lv2_call
luna_lv2_call:
    .quad   .L.luna_lv2_call, .TOC.@tocbase, 0

    .text
    .align  2
.L.luna_lv2_call:
    mflr    %r0
    std     %r0, 16(%r1)
    std     %r2, 40(%r1)            /* TOC save slot of the caller's frame */
    stdu    %r1, -112(%r1)
    lwz     %r0, 0(%r3)             /* code */
    lwz     %r2, 4(%r3)             /* toc */
    mtctr   %r0
    mr      %r3, %r4
    mr      %r4, %r5
    bctrl
    extsw   %r3, %r3
    addi    %r1, %r1, 112
    ld      %r2, 40(%r1)
    ld      %r0, 16(%r1)
    mtlr    %r0
    blr
    .size   luna_lv2_call, . - .L.luna_lv2_call
