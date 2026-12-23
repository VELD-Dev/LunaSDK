# Menu example (A Crack in Time)

A MENU EXAMPLE entry in the main menu. Its list shows a frame counter kept by
C++, and a step that the menu changes. How it works: `docs/sdk.md`, "Menus".

| | |
|---|---|
| `src/main.cpp` | the C++ side |
| `ui-src/menu.as` | the movie's script |
| `menu/` | the movie, exported from the ReLunacy UI editor: `mod.json`, `ui/` |

After changing `ui-src/menu.as`, export it again from ReLunacy into `menu/`,
with the guid `luna.menu_example` and the screen `MainMenu`.

Build and install as any mod (`sdk/template/README.md`): the target
`menu_example_install` puts it into RPCS3. It needs the loader and `luna.ui`
of the same LunaSDK (`tools/luna/luna.py -t NPUA80966 install-loader`).
