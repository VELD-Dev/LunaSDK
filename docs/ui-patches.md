# UI patches (phase 7b, ACIT)

Mods add movies to the game's Scaleform screens, ship their own strings, and
appear on an in-game Mods screen. The manifest side is in
[mod-manifest.md](mod-manifest.md#ui-patches); the movies are made with the
ReLunacy UI editor. Terms are the game's (Scaleform/Flash): movie, screen,
FSCommand, Invoke, SetVariable, movie instance.

## Architecture (user decision 2026-12-22)

- **The loader stays game-agnostic.** It reads the `"ui"` block, allows
  UI-only mods (no `.sprx`), and gives mods two things (API 3):
  - `mods()`: the read-only list of mods (manifest fields, folder, load
    state, `"ui"` block);
  - `hook_table()`: a table hook on a slot of a vtable that `decls/`
    declares as a **global** (for engine objects outside the game's class
    table, like the GFx state objects). Safe: the address comes from `decls/`.
- **A built-in mod per game does the UI work**: `luna.ui` (folder
  `mods/luna.ui/`), built with the SDK, installed with the loader. For
  ACIT it hooks:
  - the FSCommand handler (`UIFSCommandHandler_Vtable`, slot 2): answers
    `Luna.GetMods`, `Localize2` keys `luna.*` and `Luna.<guid>.<cmd>`, and
    passes everything else on;
  - the file opener (`UIFileOpener_Vtable`, slot 2): rewrites overridden
    game files to the mod's file (`/mods/<folder>/<path>`, which the game's
    file system opens as `USRDIR/mods/...`, RPCS3 2026-12-22);
  - movie instance creation (`UI_CreateMovieInstance`) or a per-frame scan
    of the live movie list: injects each `"inject"` movie once into each new
    instance of the screen's movie.
- **The Mods screen** is a UI-only mod (ReLunacy's `luna.mods_screen`): it
  pulls the list with `Luna.GetMods`.

## Contract v1 with the movies

| Direction | Form |
|---|---|
| movie → loader | `fscommand("Luna.GetMods", "<clip path>")` |
| loader → movie | Invoke `<clip path>.luna_addMod(guid, name, version, author, description, unsafe, iconUrl)` per mod, then `<clip path>.luna_endMods()` |
| movie → loader | `fscommand("Localize2", "luna.<guid>.<key>:<variable path>")`; answered with SetVariable from `ui/lang/<code>.json` (fallback `en`) |
| movie → mod | `fscommand("Luna.<guid>.<cmd>", "a\|b")` → the mod's C++ callback |
| injection | clip `luna_<guid>` (non `[A-Za-z0-9_]` → `_`) created in the screen movie's `_root`, at a depth assigned by load order, then `loadMovie("/mods/<folder>/<movie>")` |
| icon | `iconUrl` = `/mods/<folder>/.luna/icon.swf` (written by `luna install`), `""` without icon |

## Facts it relies on (Ghidra names, `docs/procedures/acit-ui-feasibility.md`)

- GFx 2.x; GFxValue 16 bytes (+0 type, 4 = string, +8 value).
- Movie vtable by use: +0x08 def, +0x30 `SetVariable(path, value, type)`,
  +0x48 `Invoke(method, result, args, n)` (static; to verify).
- `UIFileOpener_OpenFile` 0x68E730 = slot 2 of vtable 0xC53618, object
  0xFA58E0 (verified in RPCS3: r3 and its vtable word).
- `UIFSCommandHandler_Callback` 0x690C14 = slot 2 of vtable 0xC53600
  (static; step 5 of the procedure).
- Language: `Language_Current` 0xD3FA30 (PS3 system language numbering,
  to verify: step 4).
