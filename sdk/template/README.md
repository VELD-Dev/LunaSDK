# LunaSDK mod template

**VS Code (any OS):** open this folder and reopen it in its dev container.
The toolchain, the SDK and clangd come with the container; build with
Ctrl+Shift+B, then run the task "Deploy to RPCS3". Set `LUNA_RPCS3_DIR`
first: LunaSDK `docs/vscode.md`.

**Other IDEs, or a toolchain on the machine:**

1. Copy this folder out of LunaSDK and rename it.
2. In `CMakeLists.txt`, set `GUID`, `NAME`, `DESCRIPTION`, and the target
   name (`my_mod`).
3. Tell it where the toolchain and the SDK are. Copy
   `CMakeUserPresets.json.example` to `CMakeUserPresets.json` (not committed:
   it is per machine) and put in it `PS3DEV` (the ps3toolchain install,
   LunaSDK `docs/toolchain.md`) and `LUNA_SDK` (the LunaSDK checkout). Inside
   the LunaSDK checkout (`examples/<mod>/`), `LUNA_SDK` can be left out: it is
   found on its own. (Or set both as environment variables and use the `ppu`
   preset.) Build the SDK once (`cmake --build build/ppu-local` in LunaSDK):
   installing needs its bootstrap.
4. Build. In CLion, open the folder: the `ppu-local` profile appears (enable
   it in Settings → Build → CMake if it is not). Visual Studio reads the same
   presets (open the folder, pick `ppu-local`), but building from Windows
   needs a Windows ps3toolchain and `make`, which LunaSDK has not tested
   (WSL works like Linux). From a terminal:
   `cmake --preset ppu-local && cmake --build --preset ppu-local`.
5. Install into RPCS3: build the target `luna_deploy` (every mod of the
   project) or `my_mod_install` (in the IDE's target list), or copy `build/ppu-local/USRDIR/` into the game's `USRDIR` by hand
   and run `luna.py sync`. Start the game; the log is `USRDIR/luna.log`.

Everything a mod calls is in LunaSDK `docs/sdk.md`: game functions,
hooks, events (`LUNA_ON_FRAME`, `LUNA_ON_LEVEL_LOAD`), files, JSON and
configuration. No address or offset is ever written by hand: names come
from the generated headers.
