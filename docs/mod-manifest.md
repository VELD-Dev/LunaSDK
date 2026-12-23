# Mod manifest (`mod.json`)

Every mod is a folder in the game's `USRDIR/mods/`:

```
/dev_hdd0/game/NPUA80966/USRDIR/
├── LunaModLoader.sprx
├── luna.log                   written by the loader at each boot
└── mods/
    └── my-mod/              one folder per mod (any name)
        ├── mod.json           this file
        ├── me.mymod.sprx      the module
        └── icon.png           optional, plus any other files of the mod
```

The loader only reads `mod.json` and the module it names. Other files are
the mod's own.

## Format

JSON, UTF-8, at most 16 KiB. Numbers are integers only. For hand-written
files, the loader also accepts comments (`//` to the end of the line,
`/* … */`) and a trailing comma after the last element of an array or
object.

```jsonc
{
  "name": "Mod Name",
  "description": "Description of my mod",
  "author": "Me, My Friend",       // free text; several authors in one string
  "guid": "me.mymod",
  "version": "1.4.2",
  "api": 1,
  "priority": 0,
  "unsafe": false,                 // whether the mod uses Luna::Unsafe
  "games": [
    "NPUA80966:[01.00,)",          // 01.00 and higher
    "NPEA00453:(,01.20]",          // up to 01.20 included
    "BCUS98124:(01.00,)",          // strictly higher than 01.00
    "BCES00748:(,01.20)",          // strictly lower than 01.20
    "BCES00726:01.20",             // exactly 01.20
    "NPUA00001"                    // any version
  ],
  "icon": "assets/icon.png",
  "dependencies": [
    "me.mylib:[1.0.0,2.0.0)",      // 1.0.0 included to 2.0.0 excluded
    "other.mod",                   // any version
    "third.mod:^2.1.0",            // 2.1.0 or later 2.x, pre-releases included
    "fourth.mod:~1.4.0"            // 1.4.0 or later 1.4.x
  ]
}
```

| Key | Required | Meaning |
|---|---|---|
| `name` | yes | Display name. |
| `author` | no | Who made the mod: one string, at most 95 bytes; several authors as `"A, B"`. Kept by the loader for mod managers (`luna list`, the planned in-game mod list). |
| `description` | no | Free text for mod managers and the in-game Mods screen, at most 255 bytes. |
| `guid` | yes | Unique id: letters, digits, `_`, `.`, `-`, at most 63 characters, e.g. reverse-DNS `me.mymod`. Dependencies name mods by guid. |
| `version` | yes | [Semver 2.0.0](https://semver.org): `MAJOR.MINOR.PATCH`, optionally `-prerelease` and `+build` (`2.0.0-beta.1`). Compared by semver precedence: `1.0.0-beta` < `1.0.0`, and build metadata is ignored. |
| `api` | yes | The oldest loader API the mod works with (`LUNA_API_VERSION`, `sdk/include/luna/version.h`). |
| `priority` | no | Integer, default 0. Lower loads first. |
| `unsafe` | no | `true` if the mod uses `Luna::Unsafe` (raw addresses, unknown symbols). Default `false`. The loader lists such mods at startup with a warning, loads them only on the EBOOT named by `eboot_sha1`, and refuses the unsafe API functions (`hook_address`, `write_memory`) to the other mods. |
| `eboot_sha1` | if `unsafe` | SHA-1 of the decrypted EBOOT the mod was built against (40 lowercase hex digits; the `eboot_sha1` of `symbols/<game>/<TITLE>-<version>.yaml`). `luna_add_mod(... UNSAFE)` writes it. |
| `games` | yes | The game versions the mod is made for, as `TITLEID:range` or a bare `TITLEID` for any version. Up to 16 entries. |
| `icon` | no | Path of an image (PNG) inside the mod's folder: `/` separates folders, and `..` is not allowed. The loader does not use it. Mod managers will. |
| `dependencies` | no | `guid:range` or a bare `guid` for any version. Up to 16 entries, one per guid. |
| `module` | no | The `.sprx` file in the folder. Default: `<guid>.sprx`, except for a mod with a `ui` block, which then has no module (a UI-only mod) unless it names one. |
| `ui` | no | UI patches: movies injected into the game's screens, game UI files served from the mod, strings. See [UI patches](#ui-patches). |
| `hooks` | no | Names of the game functions the mod code-hooks (`LUNA_CODE_HOOK_TARGET`). Written by the build (`luna_add_mod`), read by `luna sync` to give each one a stub in the RPCS3 patch (docs/hooks.md). The loader ignores it. |

Unknown keys are ignored, so later versions can add keys.

### UI patches

For games with a Scaleform UI (A Crack in Time). The movies themselves are
made with the ReLunacy UI editor. The names are the game's: a **screen** is
a movie of the game's UI file list (`MainMenu` is `/scaleform/mainmenu.swf`;
case is ignored).

```json
"ui": {
  "version": 1,
  "inject": [ { "screen": "MainMenu", "movie": "ui/luna_mods.swf" } ],
  "lang": "ui/lang",
  "override": { "/scaleform/pausemenu.swf": "ui/pausemenu.swf" }
}
```

| Key | Required | Meaning |
|---|---|---|
| `version` | yes | `1`. A loader refuses a version it doesn't know. |
| `inject` | no | Up to 4 `{screen, movie}`. The loader loads `movie` (a `.swf` in the mod's folder) into each new instance of the screen's movie, as a clip named `luna_<guid>` (characters outside `A-Z a-z 0-9 _` become `_`), at a depth it assigns by load order, so several mods stack on one screen. No other key is allowed in an entry. |
| `lang` | no | Folder of string files `<code>.json` (`en.json`, `fr.json`...), flat `{"key": "text"}`. A movie asks for `luna.<guid>.<key>` with the game's `Localize2` FSCommand; the loader answers in the game's language, falling back to `en`. |
| `override` | no | Up to 4 game UI files, keyed as the game opens them (`/scaleform/<file>`), each served from a file of the mod instead. Only one mod can override a file: the loader reports the conflict, and the other mods' injections still apply. |

Unknown keys inside `ui` are errors (unlike the top level), so a typo
doesn't silently drop a patch.

### Version ranges

Interval notation. `[` and `]` include the bound, `(` and `)` exclude it,
and an open end takes `(` or `)`:

| Range | Means |
|---|---|
| `01.20` | exactly 01.20 |
| `[01.00,01.20]` | from 01.00 to 01.20, both included |
| `[1.0.0,2.0.0)` | 1.0.0 included up to 2.0.0 excluded |
| `[01.00,)` | 01.00 and higher |
| `(,01.20]` | up to 01.20 included |
| `(01.00,)` / `(,01.20)` | strictly higher than 01.00 / strictly lower than 01.20 |
| `^1.2.0` | mods only: 1.2.0 or any later 1.x, pre-releases included (`1.3.0-beta`); not 2.0.0 or its pre-releases |
| `~1.2.0` | mods only: 1.2.0 or a later patch, 1.2.x; not 1.3.0 or its pre-releases |

Game ranges compare the game's `APP_VER` (`01.20`) number by number, and
leading zeros don't count (`01.20` = `1.20`). Dependency ranges compare
semver versions, and their bounds are full semver versions (`1.0.0`, not
`1.0`). In semver order a pre-release comes before its release, so
`2.0.0-beta` is inside `[1.0.0,2.0.0)`.

**Caret (`^`)**, for dependencies only: "compatible with". The leftmost
non-zero part stays fixed, as in npm:

| Caret | Same as | Accepts |
|---|---|---|
| `^1.2.0` | `[1.2.0,2.0.0-0)` | 1.2.0, 1.2.5, 1.9.0, 1.3.0-beta; not 1.2.0-beta, 2.0.0-alpha, 2.0.0 |
| `^0.2.3` | `[0.2.3,0.3.0-0)` | 0.2.3 to 0.2.x (in 0.x, a minor version may break things) |
| `^0.0.3` | `[0.0.3,0.0.4-0)` | 0.0.3 and its later builds only |
| `^1.2.0-beta` | `[1.2.0-beta,2.0.0-0)` | also the 1.2.0 pre-releases from beta on |

`-0` is the lowest possible pre-release, so the upper bound excludes the
next major version's pre-releases too. To include 1.2.0's own pre-releases,
start from one (`^1.2.0-0`).

**Tilde (`~`)**, for dependencies only: "same minor version". Later patches
only:

| Tilde | Same as | Accepts |
|---|---|---|
| `~1.2.0` | `[1.2.0,1.3.0-0)` | 1.2.0, 1.2.9, 1.2.10-beta; not 1.3.0-alpha, 1.3.0 |
| `~0.2.3` | `[0.2.3,0.3.0-0)` | 0.2.3 to 0.2.x |
| `~0.0.3` | `[0.0.3,0.1.0-0)` | 0.0.3 to 0.0.x (looser than `^0.0.3`) |

Which one to use: `^` when the dependency follows semver (new minor
versions only add things), `~` to accept bug fixes only.

## Which mods load, and in which order

Folders are read in byte order of their names. A mod is **skipped** (logged
with the reason) when:

- `mod.json` is missing, too large or invalid (the log gives the line and
  column, or the key and the faulty entry);
- `games` does not include the running game and version;
- `api` is newer than the loader's API;
- another mod in an earlier folder already has its guid;
- a dependency is not installed, has a version outside the range, is
  skipped, or is part of a dependency cycle;
- its module is missing, fails to load, or its `module_start` returns
  something other than 0 (stay resident) or 1 (done). The mods that depend
  on it are skipped too.

The others load **dependencies first**. Among the mods whose dependencies
are loaded, the one with the lowest `priority` goes next, then the one with
the smallest `guid` in byte order. The order is therefore deterministic. It
does not depend on how the file system lists the folders.

## Writing it

`luna_add_mod` (`sdk/cmake/LunaMod.cmake`) writes it from the build:

```cmake
luna_add_mod(my_mod
    GUID me.mymod VERSION 1.4.2 NAME "Mod Name"
    DESCRIPTION "Description of my mod"
    GAMES "NPUA80966:[01.00,)"
    DEPENDS "me.mylib:[1.0.0,2.0.0)"
    ICON icon.png
    SOURCES mod.cpp)
```

`UI <folder>` adds menus exported by the ReLunacy UI editor
([sdk.md](sdk.md#menus-acit)). Add `UNSAFE` if the mod uses `Luna::Unsafe`. Quote the ranges. One CMake
pitfall: a range such as `[01.00,)` has an unbalanced bracket, and CMake
doesn't split a list at a `;` inside brackets. So pass ranges to
`luna_add_mod` directly, and not through a wrapper function's `${ARGN}`.
`luna_add_mod` itself is written to handle them.

The build stages the module, `mod.json` and the icon in
`<build>/USRDIR/mods/me.mymod/`. Copy the contents of `<build>/USRDIR/` into
the game's `USRDIR` to install.
