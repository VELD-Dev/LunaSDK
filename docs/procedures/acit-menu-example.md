# ACIT: C++ behind a menu, in game (phase 7b)

What this checks: a movie's command runs the mod's C++ (`LUNA_UI_COMMAND`),
C++ calls the movie and reads it (`UI::Clip`), and one mod holds both
(`luna_add_mod(... UI)`). The mod is `examples/menu-example`. Two mods in the
same main menu is checked too, if `luna.mods_screen` stays installed.

Needs NPUA80966 01.20 in RPCS3, and ReLunacy's export in
`examples/menu-example/menu/`.

## 1. Install

Game **closed**, from the LunaSDK folder:

```sh
cmake --build build/ppu-local
python3 tools/luna/luna.py -t NPUA80966 install-loader
cmake -S examples/menu-example -B build/menu-example -DPS3DEV=$PS3DEV
cmake --build build/menu-example --target menu_example_install
```

## 2. Main menu

1. Boot to the main menu. Expected: MENU EXAMPLE is there (and MODS).
2. `luna.log` has `[luna.menu_example] menu ready: _level0.luna_luna_menu_example`:
   the movie called C++.
3. Open MENU EXAMPLE. Expected: FRAMES with a number, not "..." and not 0: C++
   called the movie.
4. Wait. Expected: FRAMES changes by about 60 each second at 60 fps, without a
   press: `FindClip` and `Get` work.
5. Go to STEP and press Cross. Expected: STEP goes 1, 2... 5, 1, and FRAMES
   goes up that many times faster: an argument reached C++.
6. Press Circle. Expected: back in the main menu, which did not also react to
   the press.

## 3. After a level

Load a save, quit to the main menu. Expected: a second "menu ready" line, the
entry there once, and STEP as it was left.

## If something fails

| `luna.log` | Meaning |
|---|---|
| no "loaded into MainMenu" for `luna.menu_example` | the movie was not injected: send the `[luna.ui]` lines |
| "loaded into" but no "menu ready" | the script did not run, or the export has another guid in its commands |
| "menu ready", but "..." stays | C++ cannot call the movie |

## Results

(to fill in)
