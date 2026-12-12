/*
 * Hook entries and the call to an original (docs/hooks.md).
 *
 * luna_code_hook_entry: where a hooked function's stub jumps (the address
 *   the loader writes in the function's slot of the hook table). On entry:
 *   the game's arguments, LR = the caller's return address, r2 = the game's
 *   TOC, r11 = stub + 8, r12 = the slot's address.
 * luna_table_hook_entry: code of the 8-byte descriptor {code, toc} written
 *   into a hooked vtable slot; its "toc" is the site, so on entry r2 = site.
 * Both save the arguments into a LunaHookContext on their frame, call
 *   luna_hook_dispatch(ctx, kind) with the loader's TOC, and return ctx->ret
 *   and ctx->fret. A code hook gives the caller its r2 back (a direct call
 *   expects it unchanged); a caller of a virtual function reloads its own.
 * luna_call_original(ctx): C-callable; calls ctx->_orig_code with r2 =
 *   ctx->_orig_toc and ctx's arguments, and stores the result in ctx.
 *
 * Offsets match LunaHookContext (sdk/include/luna/loader_api.h); hook.cpp
 * checks them with static_assert.
 */
#define CTX         112             /* after the ABI frame: back chain .. parameter save area */
#define FRAME       (CTX + 0xD0)    /* 0x140, 16-byte aligned */
#define C_GPR       0x00
#define C_FPR       0x40
#define C_RET       0xA8
#define C_FRET      0xB0
#define C_SITE      0xC0
#define C_ORIG_CODE 0xC4
#define C_ORIG_TOC  0xC8

    .section .data
    .align  3
luna_hook_toc:
    .quad   .TOC.@tocbase

/* Unused descriptors: they mark both entries as functions for RPCS3's
   analysis, which compiles them. Without them they still run, through the
   interpreter fallback (PPUThread.cpp, ppu_recompiler_fallback). */
    .section .opd, "aw"
    .align  3
    .globl  luna_code_hook_entry_desc, luna_table_hook_entry_desc
luna_code_hook_entry_desc:
    .quad   luna_code_hook_entry, .TOC.@tocbase, 0
luna_table_hook_entry_desc:
    .quad   luna_table_hook_entry, .TOC.@tocbase, 0

    .text
    .align  2

.macro SAVE_ARGS
    std     %r3,  CTX + C_GPR + 0x00(%r1)
    std     %r4,  CTX + C_GPR + 0x08(%r1)
    std     %r5,  CTX + C_GPR + 0x10(%r1)
    std     %r6,  CTX + C_GPR + 0x18(%r1)
    std     %r7,  CTX + C_GPR + 0x20(%r1)
    std     %r8,  CTX + C_GPR + 0x28(%r1)
    std     %r9,  CTX + C_GPR + 0x30(%r1)
    std     %r10, CTX + C_GPR + 0x38(%r1)
    stfd    %f1,  CTX + C_FPR + 0x00(%r1)
    stfd    %f2,  CTX + C_FPR + 0x08(%r1)
    stfd    %f3,  CTX + C_FPR + 0x10(%r1)
    stfd    %f4,  CTX + C_FPR + 0x18(%r1)
    stfd    %f5,  CTX + C_FPR + 0x20(%r1)
    stfd    %f6,  CTX + C_FPR + 0x28(%r1)
    stfd    %f7,  CTX + C_FPR + 0x30(%r1)
    stfd    %f8,  CTX + C_FPR + 0x38(%r1)
    stfd    %f9,  CTX + C_FPR + 0x40(%r1)
    stfd    %f10, CTX + C_FPR + 0x48(%r1)
    stfd    %f11, CTX + C_FPR + 0x50(%r1)
    stfd    %f12, CTX + C_FPR + 0x58(%r1)
    stfd    %f13, CTX + C_FPR + 0x60(%r1)
.endm

    .globl  luna_code_hook_entry
luna_code_hook_entry:
    mflr    %r0
    std     %r0, 16(%r1)
    stdu    %r1, -FRAME(%r1)
    SAVE_ARGS
    stw     %r12, CTX + C_SITE(%r1)         /* slot address */
    stw     %r11, CTX + C_ORIG_CODE(%r1)    /* stub + 8; dispatch adds the offset */
    stw     %r2,  CTX + C_ORIG_TOC(%r1)     /* the game's TOC */
    li      %r4, 0
    b       .Ldispatch
    .size   luna_code_hook_entry, . - luna_code_hook_entry

    .globl  luna_table_hook_entry
luna_table_hook_entry:
    mflr    %r0
    std     %r0, 16(%r1)
    stdu    %r1, -FRAME(%r1)
    SAVE_ARGS
    stw     %r2, CTX + C_SITE(%r1)          /* the site, from the descriptor */
    li      %r0, 0
    stw     %r0, CTX + C_ORIG_TOC(%r1)      /* dispatch reads the original's descriptor */
    li      %r4, 1

.Ldispatch:
    lis     %r2, luna_hook_toc@ha
    ld      %r2, luna_hook_toc@l(%r2)
    addi    %r3, %r1, CTX
    bl      luna_hook_dispatch
    nop
    ld      %r3, CTX + C_RET(%r1)
    lfd     %f1, CTX + C_FRET(%r1)
    lwz     %r2, CTX + C_ORIG_TOC(%r1)      /* code hook: the caller's TOC */
    addi    %r1, %r1, FRAME
    ld      %r0, 16(%r1)
    mtlr    %r0
    blr
    .size   luna_table_hook_entry, . - luna_table_hook_entry

/* void luna_call_original(LunaHookContext* ctx). Defines its .opd entry. */
    .section .opd, "aw"
    .align  3
    .globl  luna_call_original
luna_call_original:
    .quad   .L.luna_call_original, .TOC.@tocbase, 0

    .text
    .align  2
.L.luna_call_original:
    mflr    %r0
    std     %r0, 16(%r1)
    std     %r2, 40(%r1)
    stdu    %r1, -128(%r1)
    std     %r31, 112(%r1)
    mr      %r31, %r3
    lwz     %r0, C_ORIG_CODE(%r31)
    mtctr   %r0
    lwz     %r2, C_ORIG_TOC(%r31)
    ld      %r3,  C_GPR + 0x00(%r31)
    ld      %r4,  C_GPR + 0x08(%r31)
    ld      %r5,  C_GPR + 0x10(%r31)
    ld      %r6,  C_GPR + 0x18(%r31)
    ld      %r7,  C_GPR + 0x20(%r31)
    ld      %r8,  C_GPR + 0x28(%r31)
    ld      %r9,  C_GPR + 0x30(%r31)
    ld      %r10, C_GPR + 0x38(%r31)
    lfd     %f1,  C_FPR + 0x00(%r31)
    lfd     %f2,  C_FPR + 0x08(%r31)
    lfd     %f3,  C_FPR + 0x10(%r31)
    lfd     %f4,  C_FPR + 0x18(%r31)
    lfd     %f5,  C_FPR + 0x20(%r31)
    lfd     %f6,  C_FPR + 0x28(%r31)
    lfd     %f7,  C_FPR + 0x30(%r31)
    lfd     %f8,  C_FPR + 0x38(%r31)
    lfd     %f9,  C_FPR + 0x40(%r31)
    lfd     %f10, C_FPR + 0x48(%r31)
    lfd     %f11, C_FPR + 0x50(%r31)
    lfd     %f12, C_FPR + 0x58(%r31)
    lfd     %f13, C_FPR + 0x60(%r31)
    bctrl
    std     %r3, C_RET(%r31)
    stfd    %f1, C_FRET(%r31)
    ld      %r31, 112(%r1)
    addi    %r1, %r1, 128
    ld      %r2, 40(%r1)
    ld      %r0, 16(%r1)
    mtlr    %r0
    blr
    .size   luna_call_original, . - .L.luna_call_original
