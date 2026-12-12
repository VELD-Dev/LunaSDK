# Mod manifest (`mod.json`)

Every mod is a folder in the game's `USRDIR/mods/`:

```
/dev_hdd0/game/NPUA80966/USRDIR/
├── LunaModLoader.sprx
├── luna.log                   written by the loader at each boot
└── mods/
    └── better-camera/         one folder per mod (any name)
        ├── mod.json           this file
        ├── better-camera.sprx the module
        └── icon.png           optional, plus any other files of the mod
```

The loader only reads `mod.json` and the module it names. Other files are
the mod's own.

## Format

A JSON object, UTF-8, at most 16 KiB. Numbers are integers only.

```json
{
  "id": "better-camera",
  "name": "Better Camera",
  "version": "1.4.2",
  "api": 1,
  "games": ["acit"],
  "priority": 0,
  "dependencies": { "luna-utils": "2.0" },
  "module": "better-camera.sprx",
  "icon": "icon.png"
}
```

| Key | Required | Meaning |
|---|---|---|
| `id` | yes | Unique id: letters, digits, `_`, `.`, `-`, at most 63 characters. Dependencies name mods by id. |
| `name` | no | Display name. Default: the id. |
| `version` | yes | Up to 4 numbers separated by dots (`1`, `1.4`, `1.4.2`). Missing parts count as 0. |
| `api` | yes | The oldest loader API the mod works with (`LUNA_API_VERSION`, `sdk/include/luna/version.h`). |
| `games` | yes | The games the mod is made for: a game key (`acit`) for every version, or one exact version as `TITLEID-APPVER` (`NPUA80966-01.20`). Up to 8 entries. |
| `priority` | no | Integer, default 0. Lower loads first. |
| `dependencies` | no | Object: mod id → oldest accepted version. Up to 16 entries. |
| `module` | no | The `.sprx` file in the folder. Default: `<id>.sprx`. |
| `icon` | no | A `.png` file in the folder. The loader does not use it yet. A mod manager will. |

Unknown keys are ignored, so later versions can add keys.

## Which mods load, and in which order

Folders are read in byte order of their names. A mod is **skipped** (logged
with the reason) when:

- `mod.json` is missing, too large or invalid (the log gives line and column);
- `games` does not name the running game;
- `api` is newer than the loader's API;
- another mod in an earlier folder already has its id;
- a dependency is not installed, is older than required, is skipped, or is
  part of a dependency cycle;
- its module is missing, fails to load, or its `module_start` returns
  something other than 0 (stay resident) or 1 (done). The mods that depend
  on it are skipped too.

The others load **dependencies first**. Among the mods whose dependencies
are loaded, the one with the lowest `priority` goes next, then the one with
the smallest `id` in byte order. The order is therefore deterministic. It
does not depend on how the file system lists the folders.

## Writing it

Don't write it by hand. `luna_add_mod` (`sdk/cmake/LunaMod.cmake`) writes it
from the build:

```cmake
luna_add_mod(better_camera
    ID better-camera VERSION 1.4.2 NAME "Better Camera"
    GAMES acit PRIORITY 0 DEPENDS luna-utils=2.0 ICON icon.png
    SOURCES camera.cpp)
```

The build stages the module, `mod.json` and the icon in
`<build>/USRDIR/mods/better-camera/`. Copy the contents of `<build>/USRDIR/`
into the game's `USRDIR` to install.
