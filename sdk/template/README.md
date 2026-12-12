# LunaSDK mod template

1. Copy this folder out of LunaSDK and rename it.
2. In `CMakeLists.txt`, set `GUID`, `NAME`, `DESCRIPTION`, and the target
   name (`my_mod`).
3. Set two environment variables: `PS3DEV` (the ps3toolchain install,
   LunaSDK `docs/toolchain.md`) and `LUNA_SDK` (the LunaSDK checkout). Build
   the SDK once (`cmake --preset ppu && cmake --build --preset ppu` in
   LunaSDK): installing needs its bootstrap.
4. Build: `cmake --preset ppu && cmake --build --preset ppu`. In CLion, open
   the folder and enable the `ppu` preset profile.
5. Install into RPCS3: build the target `my_mod_install` (or copy
   `build/ppu/USRDIR/` into the game's `USRDIR` by hand and run
   `luna.py sync`). Start the game; the log is `USRDIR/luna.log`.

Everything a mod calls is in LunaSDK `docs/sdk.md`: game functions,
hooks, events (`LUNA_ON_FRAME`, `LUNA_ON_LEVEL_LOAD`), files, JSON and
configuration. No address or offset is ever written by hand: names come
from the generated headers.
