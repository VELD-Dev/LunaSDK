/*
 * LunaModLoader bootstrap.
 *
 * Runs once, before the game's own entry code, from a code cave:
 *   - RPCS3: a `calloc` patch on the entry's first instruction. The cave is
 *     allocated at an unknown address and ends with RPCS3's branch back to
 *     entry + 4, so this blob is position-independent and falls through.
 *   - console: the same blob in a static cave, followed by a branch back.
 *
 * It loads LUNA_LOADER_PATH (syscall 480, sys_prx_load_module), then starts
 * it with the two-step _sys_prx_start_module handshake (syscall 481) that
 * liblv2 normally performs (RPCS3 rpcs3/Emu/Cell/lv2/sys_prx.cpp):
 *   cmd 1 -> returns the module_start descriptor in opt.entry
 *   call module_start(0, directory)
 *   cmd 2 with opt.res = its result (0 = stay resident)
 * `directory` lists the hook stubs of the patch (docs/hooks.md): the
 * generator appends it after the displaced instruction, behind a branch.
 * On failure it writes one line to the TTY and lets the game boot normally.
 *
 * The displaced entry instruction is NOT here: tools/rpcs3patch appends it
 * from the symbol database, after checking it is not PC-relative.
 *
 * Every register the game could observe is restored: r2-r12, r30, r31,
 * CR, CTR and LR.
 */

#define SYS_TTY_WRITE           403
#define SYS_PRX_LOAD_MODULE     480
#define SYS_PRX_START_MODULE    481

#define FRAME       0x180
#define OPT         0x70    /* sys_prx_start_stop_module_option_t, 0x28 bytes */
#define WRITTEN     0x98
#define SAVE_R2     0xA0    /* r2..r12 at 0xA0..0xF0 */
#define SAVE_R30    0xF8
#define SAVE_R31    0x100
#define SAVE_CR     0x108
#define SAVE_CTR    0x110
#define SAVE_LR     0x118

    .section .text
    .globl luna_bootstrap
luna_bootstrap:
    b       code                    /* skip the data below */

path:
    .asciz  LUNA_LOADER_PATH
msg_fail:
    .ascii  "[LunaSDK] bootstrap: could not load or start " LUNA_LOADER_PATH "\n"
msg_fail_end:
    .balign 4

code:
    mflr    %r0
    stdu    %r1, -FRAME(%r1)
    std     %r0, SAVE_LR(%r1)
    mfcr    %r0
    std     %r0, SAVE_CR(%r1)
    mfctr   %r0
    std     %r0, SAVE_CTR(%r1)
    std     %r2,  SAVE_R2 + 0x00(%r1)
    std     %r3,  SAVE_R2 + 0x08(%r1)
    std     %r4,  SAVE_R2 + 0x10(%r1)
    std     %r5,  SAVE_R2 + 0x18(%r1)
    std     %r6,  SAVE_R2 + 0x20(%r1)
    std     %r7,  SAVE_R2 + 0x28(%r1)
    std     %r8,  SAVE_R2 + 0x30(%r1)
    std     %r9,  SAVE_R2 + 0x38(%r1)
    std     %r10, SAVE_R2 + 0x40(%r1)
    std     %r11, SAVE_R2 + 0x48(%r1)
    std     %r12, SAVE_R2 + 0x50(%r1)
    std     %r30, SAVE_R30(%r1)
    std     %r31, SAVE_R31(%r1)

    bl      here
here:
    mflr    %r31                    /* r31 = runtime address of `here` */

    /* id = sys_prx_load_module(path, 0, NULL) */
    addi    %r3, %r31, path - here
    li      %r4, 0
    li      %r5, 0
    li      %r11, SYS_PRX_LOAD_MODULE
    sc
    cmpwi   %r3, 0
    blt     fail
    mr      %r30, %r3

    /* _sys_prx_start_module(id, 0, &opt), opt = { 0x28, cmd 1, 0, 0, 0 } */
    li      %r0, 0x28
    std     %r0, OPT + 0x00(%r1)    /* size */
    li      %r0, 1
    std     %r0, OPT + 0x08(%r1)    /* cmd */
    li      %r0, 0
    std     %r0, OPT + 0x10(%r1)    /* entry */
    std     %r0, OPT + 0x18(%r1)    /* res */
    std     %r0, OPT + 0x20(%r1)    /* entry2 */
    mr      %r3, %r30
    li      %r4, 0
    addi    %r5, %r1, OPT
    li      %r11, SYS_PRX_START_MODULE
    sc
    cmpwi   %r3, 0
    bne     fail

    /* res = module_start(0, directory), skipped if the module has none (~0) */
    li      %r3, 0
    ld      %r9, OPT + 0x10(%r1)
    cmpdi   %r9, -1
    beq     report
    lwz     %r0, 0(%r9)             /* LV2 descriptor: { u32 code, u32 toc } */
    lwz     %r2, 4(%r9)
    mtctr   %r0
    addi    %r4, %r31, luna_bootstrap_end + 8 - here   /* hook directory */
    bctrl
    clrldi  %r3, %r3, 32            /* s32 result, as liblv2 passes it */
report:
    std     %r3, OPT + 0x18(%r1)    /* res */
    li      %r0, 2
    std     %r0, OPT + 0x08(%r1)    /* cmd */
    mr      %r3, %r30
    li      %r4, 0
    addi    %r5, %r1, OPT
    li      %r11, SYS_PRX_START_MODULE
    sc
    b       restore

fail:
    li      %r3, 0
    addi    %r4, %r31, msg_fail - here
    li      %r5, msg_fail_end - msg_fail
    addi    %r6, %r1, WRITTEN
    li      %r11, SYS_TTY_WRITE
    sc

restore:
    ld      %r0, SAVE_CR(%r1)
    mtcrf   0xFF, %r0
    ld      %r0, SAVE_CTR(%r1)
    mtctr   %r0
    ld      %r0, SAVE_LR(%r1)
    mtlr    %r0
    ld      %r2,  SAVE_R2 + 0x00(%r1)
    ld      %r3,  SAVE_R2 + 0x08(%r1)
    ld      %r4,  SAVE_R2 + 0x10(%r1)
    ld      %r5,  SAVE_R2 + 0x18(%r1)
    ld      %r6,  SAVE_R2 + 0x20(%r1)
    ld      %r7,  SAVE_R2 + 0x28(%r1)
    ld      %r8,  SAVE_R2 + 0x30(%r1)
    ld      %r9,  SAVE_R2 + 0x38(%r1)
    ld      %r10, SAVE_R2 + 0x40(%r1)
    ld      %r11, SAVE_R2 + 0x48(%r1)
    ld      %r12, SAVE_R2 + 0x50(%r1)
    ld      %r30, SAVE_R30(%r1)
    ld      %r31, SAVE_R31(%r1)
    addi    %r1, %r1, FRAME
    /* Appended here by the generator: the displaced entry instruction, a
       branch over the hook directory, the directory. */
    .globl luna_bootstrap_end
luna_bootstrap_end:
