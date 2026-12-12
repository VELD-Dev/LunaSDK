# Hooks

How LunaModLoader hooks game functions (phase 5). The C API is
`sdk/include/luna/loader_api.h`; phase 6 builds `LUNA_HOOK` on top of it.

## Two kinds of hook

| | Table hook | Code hook |
|---|---|---|
| Target | one slot of a class's vtable (`hook_vtable(class, slot)`) | a function, by name (`hook_function(name)`) |
| Catches | the virtual calls through that slot | every call of the function |
| Game memory written | the vtable entry (data) | one slot of the hook table (data) |
| Needs | the class's vtable (`decls/<game>/types.yaml`) | a stub in the Luna RPCS3 patch (`luna sync`) |

Neither writes code at run time. Under the PPU LLVM recompiler (RPCS3's
default), code written at run time never runs: a `bl` compiles to a direct
call, and `sys_dbg_write_process_memory` refreshes only the interpreter's
cache (RPCS3 `PPUTranslator.cpp` `CallFunction`, `sys_dbg.cpp`). Indirect
calls (vtables, descriptors, `bctr`) are looked up when they run. So:

- a **table hook** replaces a vtable entry, a 4-byte pointer to an lv2
  descriptor `{code, toc}`, with a pointer to the loader's own descriptor;
- a **code hook** uses a stub that the RPCS3 patch puts at the function's
  entry before the game is compiled. The stub jumps through a slot of a
  writable table, and the loader fills the slot.

On the console (deferred, Assumption 4) stubs will be written at run time
through `loader/hook` instead, and nothing needs to be regenerated.

## The RPCS3 patch

`tools/rpcs3patch/rpcs3patch.py bootstrap --hook NAME ...`, run by
`luna sync`, writes one patch entry, "LunaModLoader bootstrap", holding:

1. `[ alloc, 0x0FFF0003, 0x10000 ]`: the **hook table**, 16384 slots of 4
   bytes at 0x0FFF0000, read/write (protection bits 3), zero-filled. Only
   when there are stubs.
2. The bootstrap (`calloc` at the entry point), followed by the
   **directory** the loader reads:
   `"LHK1", 1, table address (0 if none), count, code address of each
   hooked function`, slot *i* being the *i*-th name in sorted order. The
   bootstrap passes its address as `module_start`'s `argp`.
3. One `calloc` per hooked function F: RPCS3 sends F's entry into a cave
   that holds the stub, then a branch back to F + 4:

   ```
   0  mflr r0            save LR
   1  bcl 20,31,+4       r11 = address of word 2
   2  mflr r11
   3  mtlr r0            LR = the caller's again
   4  lis r12, slot@ha
   5  addi r12, r12, slot@l
   6  lwz r0, 0(r12)     the slot
   7  cmpwi r0, 0
   8  beq +12            empty: run the original
   9  mtctr r0
   10 bctr               to luna_code_hook_entry
   11 F's first instruction, relocated (1 or 4 words)
      (RPCS3) b F + 4
   ```

   The original is at r11 + 36 (word 11). Only r0, r11, r12, CR0 and CTR
   change, all volatile at a call. A relative `b`/`bl` first instruction
   becomes `lis r12; ori r12; mtctr r12; bctr(l)`. A relative `bc` is
   refused (`HookError`). Other instructions are copied as they are.

Regenerating the patch is needed only when the set of code-hooked functions
changes (installing or removing a mod that declares one). The entry keeps
its name, so it stays ticked in **Manage → Game Patches**. A mod whose
target has no stub gets `LUNA_E_NO_STUB`, and the loader logs "run `luna
sync`". The mod's other hooks are unaffected.

## Declaring code hook targets

```c
LUNA_CODE_HOOK_TARGET(Class_SizeOf);
```

writes the name into the mod's non-allocated `.luna.hooks` section.
`luna_add_mod` runs `tools/luna/luna.py hooks-from-elf` after each build,
which copies the names into the staged `mod.json` as `"hooks"`.

Unsafe mods (`Luna::Unsafe`, docs/sdk.md) may also name unknown functions
of the symbol file (`sub_<address>`) and code addresses (`"0x0012ABCD"`).
`luna sync` gives them stubs only if the mod's `eboot_sha1` is the symbol
file's. An address needs its first instruction: from the symbol file if a
function starts there, else from `--elf <decrypted EBOOT>` (the EBOOT the
symbol file names; checked by SHA-1). A target whose first instruction
cannot be relocated is reported and skipped, like any other target the
patch cannot hook; the other mods' stubs are still written. A function
hooked both by name and by address gets one stub.

## Calling a hook

Both entries are in `loader/hook/hook_entry.S`. They build a
`LunaHookContext` on their frame (r3–r10, f1–f13), switch r2 to the
loader's TOC and call `luna_hook_dispatch(ctx, kind)`:

- `luna_code_hook_entry`, from a stub: r12 = the slot's address (which
  gives the site), r11 + 36 = the original, r2 = the game's TOC (given back
  to the caller on return);
- `luna_table_hook_entry`, through the loader's descriptor
  `{luna_table_hook_entry, site}`: the descriptor's "toc" word is the site
  number, so r2 = site on entry. The original's code and TOC come from the
  descriptor the vtable held.

`luna_hook_dispatch` (`loader/hook/hook.cpp`) runs the site's chain:

1. the prefixes, in priority order (lower first, then installation order).
   They may change the arguments, set `skip_original`, or set `ret`/`fret`;
2. the original, unless skipped (`luna_call_original`: the context's
   arguments, the original's r2);
3. the postfixes, same order. They see and may change `ret`/`fret`.

`call_original(ctx)` from a prefix runs **the rest of the chain** at once:
the prefixes after it, then the original (unless one of them set
`skip_original`), and returns to the prefix, which can read the result.
It runs at most once per prefix; the walk does not run those prefixes
again afterwards. `skip_original` stops only the game function: the
prefixes after the one that set it still run. Postfixes always run once,
after the whole walk. This is what `LUNA_HOOK`'s `original(...)` calls
(docs/sdk.md): with hooks A then B on a function, A's `original` runs B,
and B's runs the game function.

The loader keeps its walk state in the context (`_pos`, the running
prefix's position; `_ran_from`, the deepest position the rest ran from).
Host tests: `test_wrappers_run_the_rest_of_the_chain`,
`test_skip_stops_original_not_later_prefixes`.

The entry returns `ctx->ret` in r3 and `ctx->fret` in f1.

Limits: register arguments only (8 integer, 13 float). No stack arguments,
vector arguments or variadic functions. A function whose entry is also the
head of a loop would run the hook on each pass (to check per target).

## Removal

`unhook` takes the hook out of its chain. When the chain is empty, the
table slot is cleared (the stub runs the original again), or the vtable
entry is restored, unless something else has replaced it since. A hook
being run on another thread stays readable: its storage is only marked
free.

## Files

| | |
|---|---|
| `sdk/include/luna/loader_api.h` | C API: `LunaApi`, `LunaHookContext`, `LUNA_CODE_HOOK_TARGET` |
| `loader/hook/hook.{h,cpp}` | chains, sites, dispatch (portable, host-tested: `tests/host/loader_core/test_hook.cpp`) |
| `loader/hook/hook_ppu.cpp` | the PPU side: reads/writes of game memory (the only writes, CLAUDE.md rule 4) |
| `loader/hook/hook_entry.S` | the entries and `luna_call_original` |
| `loader/api/api.cpp` | the `LunaApi` table and its log messages |
| `tools/rpcs3patch/rpcs3patch.py` | stubs, relocation, directory (`tests/host/test_rpcs3patch.py` runs the stubs in a small PPC interpreter) |
| `tools/symbols/gamestable.py` | the loader's name → address table (FNV-1a 64 of the name) and vtable table |
| `tools/luna/luna.py` | `install`, `remove`, `list`, `sync`, `hooks-from-elf` |

## Installing mods: `luna`

```sh
tools/luna/luna.py -t NPUA80966 install <mod folder>   # copy into USRDIR/mods/, then sync
tools/luna/luna.py -t NPUA80966 remove <guid>          # delete its folder, then sync
tools/luna/luna.py -t NPUA80966 list
tools/luna/luna.py -t NPUA80966 sync                   # regenerate the patch
tools/luna/luna.py -t NPUA80966 --elf EBOOT.elf sync   # unsafe hooks at addresses outside the symbol file
```

`--rpcs3 DIR` sets RPCS3's configuration folder (default: the Flatpak one,
then `~/.config/rpcs3`). `--build DIR` sets the PPU build folder that holds
the bootstrap blob (default `build/ppu-local`). `sync` rewrites
`patches/<TITLE_ID>_patch.yml` and refuses to if that file holds other
patches.
