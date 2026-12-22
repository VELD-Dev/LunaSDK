# ACIT: the Mods screen in game (phase 7b)

What this checks: the built-in mod `luna.ui` loads another mod's movie into
the main menu, gives it the mod list and its texts, and the game opens the
mod's files. The movie is ReLunacy's `luna.mods_screen` test mod. This is
the first time a mod's movie is **drawn**: until now only the opening of the
file was checked.

Needs NPUA80966 01.20 in RPCS3. No debugger: the normal PPU decoder (LLVM) is
fine. `luna.log` is in `dev_hdd0/game/NPUA80966/USRDIR/`.

## 1. Install

With the game **closed**, from the LunaSDK folder:

```sh
cmake --build build/ppu-local
python3 tools/luna/luna.py -t NPUA80966 install-loader
python3 tools/luna/luna.py -t NPUA80966 install <ReLunacy>/dev/tools/scaleform/out/luna.mods_screen
python3 tools/luna/luna.py -t NPUA80966 list
```

Expected: "installed the built-in mod luna.ui", and a hook stub for
`GameStates_Update`. `list` shows `luna.ui`, `luna.mods_screen` and your other
mods. In RPCS3's Patch Manager, "LunaModLoader bootstrap" is still ticked.

## 2. Main menu

1. Boot to the main menu and wait two seconds.
2. `luna.log` has, in this order:

   ```
   [luna.ui] 1 movies to inject, 0 files replaced
   [luna.ui] luna.mods_screen: /mods/luna.mods_screen/ui/luna_mods.swf loaded into MainMenu (luna_luna_mods_screen)
   [luna.ui] Luna.GetMods: <number of mods> mods sent to <clip path>
   ```

   The second line means the load was **asked for**; the third one proves the
   movie runs.
3. The main menu has a **MODS** entry before Options. If it is missing, open
   and close Options (or any submenu): the entry is added when the menu is
   built, and the movie may arrive after that. Note which of the two happened.

## 3. The screen

1. Open MODS. Expected: one row per mod of `luna list`, same names and
   versions, and for the selected row its author and description.
2. Up and Down move the selection and change the author and description.
3. Circle closes the screen; the main menu works as before.

## 4. Languages

1. With the console language on French: an empty author line starts with
   "PAR", and `luna.log` has no "no text for" line.
2. RPCS3 settings, System, console language: English (US). Boot again: "BY".

## 5. After a level

1. Load a save, then quit to the main menu.
2. Expected: `luna.log` has a **second** "loaded into MainMenu" line, and the
   MODS entry is there **once**.

## 6. Icon (optional)

Install a mod whose `mod.json` has an `"icon"` PNG (`luna install` then writes
`.luna/icon.swf`). Its row shows the icon; the others show a grey square.
In RPCS3's log, search for `icon.tga` and write down the full path the game asks
for. Expected: `USRDIR/mods/<folder>/.luna/icon.tga`.

## If something fails

| `luna.log` | Meaning |
|---|---|
| no `[luna.ui]` line | `luna.ui` did not load: send the lines above |
| "0 movies to inject" | `luna.mods_screen` failed to load: see its own line |
| no "loaded into" line | the main menu's movie was not recognised |
| "cannot create" / "cannot load" | the game refused the call |
| "loaded into" but no "mods sent" | the file did not load or its script did not run: in RPCS3's log, look for `luna_mods.swf` |
| "is not callable" | the movie runs, but its functions are not at that path |

If the game hangs or crashes, remove the test mod (`luna.py -t NPUA80966
remove luna.mods_screen`) and send `luna.log` and RPCS3's log.

## Results

| Date | RPCS3 | Result | Notes |
|---|---|---|---|
| 2026-12-22 | Flatpak (user's) | Sections 1-3: **works** | The user opened MODS and saw the loaded mods. RPCS3's log: the movie "loaded into MainMenu", then 13 ms later "Luna.GetMods: 3 mods sent to `_level0.luna_luna_mods_screen`". The game first asks for `luna_mods.gfx`, which does not exist, then opens the `.swf`: that error in RPCS3's log is normal. Not reported: whether MODS is there on the menu's first display, or only after a submenu |
| | | Sections 4-6: not run | Languages, return from a level, icon (no installed mod had one) |

In that run the two in-game `[luna.ui]` lines were only in RPCS3's log: the
loader closed `luna.log` when startup ended. Since then it stays open until the
game exits (not run in game yet).
