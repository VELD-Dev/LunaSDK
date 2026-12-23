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
- **A built-in mod per game does the UI work**: `luna.ui` (sources in
  `mods/luna.ui/`), built with the SDK, installed by `luna.py
  install-loader`. For ACIT:
  - it hooks the FSCommand handler (`UIFSCommandHandler_Vtable`, slot 2):
    answers `Luna.GetMods` and `Localize2` keys `luna.*`, and keeps every
    other `Luna.*` command from the game;
  - it hooks the file opener (`UIFileOpener_Vtable`, slot 2) if a mod has an
    `"override"`: the game gets `/mods/<folder>/<path>`, which its file system
    opens as `USRDIR/mods/...` (RPCS3 2026-12-22). Two mods replacing the same
    file: the one loaded later wins, and `luna.log` names both;
  - once per frame it looks for new instances of the screens' movies
    (`UI_LiveMovies`) and loads the `"inject"` movies into each, once.
- **The Mods screen** is a UI-only mod (ReLunacy's `luna.mods_screen`): it
  pulls the list with `Luna.GetMods`.

## Contract v1 with the movies

| Direction | Form |
|---|---|
| movie → loader | `fscommand("Luna.GetMods", "<clip path>")` |
| loader → movie | Invoke `<clip path>.luna_addMod(guid, name, version, author, description, unsafe, iconUrl, configCount)` per mod, then `<clip path>.luna_endMods()` |
| movie → loader | `fscommand("Luna.GetConfig", "<clip path>\|<guid>")` |
| loader → movie | Invoke `<clip path>.luna_addConfig(key, type, value, text, description, min, max, step)` per setting, then `<clip path>.luna_endConfig(guid)` |
| movie → loader | `fscommand("Luna.StepConfig", "<clip path>\|<guid>\|<key>\|<steps>")`, answered with `<clip path>.luna_setConfig(key, value, text)` |
| movie → loader | `fscommand("Luna.SaveConfig", "<guid>")` writes the mod's config file |
| movie → loader | `fscommand("Localize2", "luna.<guid>.<key>:<variable path>")`; answered with SetVariable from `ui/lang/<code>.json` (fallback `en`) |
| movie → mod | `fscommand("Luna.<guid>.<cmd>", "a\|b")` → the mod's C++ callback |
| injection | clip `luna_<guid>` (non `[A-Za-z0-9_]` → `_`) created in the screen movie's `_root`, at a depth assigned by load order, then `loadMovie("/mods/<folder>/<movie>")` |
| icon | `iconUrl` = `/mods/<folder>/.luna/icon.swf` (written by `luna install`), `""` without icon |

Details:

- A mod's second movie in the **same** screen gets the clip name
  `luna_<guid>_2`, the third `_3`...
- `unsafe` is a Boolean; the other arguments of `luna_addMod` are strings. The
  list has every mod folder, in load order; one that did not load has "NOT
  LOADED: <reason>" as its description.
- `configCount` is the number of settings a menu can change (all but the
  texts). A setting's `type` is `"bool"`, `"int"`, `"float"`, `"enum"` or
  `"string"` (cannot be stepped); `value` is a Boolean for a bool, the index of
  the name for an enum; `text` is the value to show; `min` and `max` are
  undefined without a range. The mod's binding decides what a step does
  ([sdk.md](sdk.md#configuration)).
- A key missing in the current language is taken from `en.json`; if it is
  missing there too, the variable is left alone (the movie's default stays).
  A language file is at most 16 KB and 255 values.
- `Luna.<guid>.<cmd>` runs the mod's `LUNA_UI_COMMAND("<cmd>", ...)`
  ([sdk.md](sdk.md#menus-acit)); `<cmd>` is `[A-Za-z0-9_]+`. The game never
  sees a `Luna.*` command, with or without a callback.
- By convention `fscommand("Luna.<guid>.ready", String(this))`, last line of
  the movie's first frame script, says that C++ may call it. It is an ordinary
  command: `luna.ui` does nothing with it.

## Facts it relies on (Ghidra names, `docs/procedures/acit-ui-feasibility.md`)

- GFx 2.x; `GFxValue` is 16 bytes (types 2 Boolean, 3 number, 4 string).
- Movie vtable (`GFxMovieRoot_Vtable` 0xC54B30, read from the live main menu
  movie on 2026-12-22): slot 2 def, 12 `SetVariable`, 13 `GetVariable`, 18
  `Invoke`.
- `Invoke` finds the method by path like any variable and calls it with
  `this` = the object or clip that holds it, so
  `_root.<clip>.loadMovie(url)` replaces that clip only (static, 0x80BA18).
- A loaded movie def is registered under the hash of its file path; that is
  how a live movie is matched to a screen (checked for the main menu).
- **100 UI files at most** between two UI rebuilds (`UIFileOpener_OpenFile`
  never reuses a slot): the game's own, plus one per mod movie and two per
  icon. 5 are used at the main menu. `luna.ui` therefore sends the icons of
  the first 30 mods that have one; the others show the placeholder.
- Language numbering: the PS3's (`Language_Current`).
