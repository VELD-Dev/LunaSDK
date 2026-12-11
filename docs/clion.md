# Working in CLion

LunaSDK is a CMake project, and the project model comes from
`CMakePresets.json`. `.idea/` is not committed, so the setup below is done once
per machine.

## Profiles

CLion imports each CMake preset as a profile. It also creates its own "Debug"
profile, which builds in `cmake-build-debug/`.

1. Open **Settings → Build, Execution, Deployment → CMake**.
2. Enable **host** and your PPU preset (see below).
3. Disable or delete **Debug**: it is a plain host build that duplicates `host`.

What each configuration contains:

| Profile | Code CLion can index | Needs |
| --- | --- | --- |
| `host` | SDK headers (`sdk/include`, through `luna_sdk_headers`), Python tests as CTest | Python 3.9+ with PyYAML |
| PPU | the above, plus the loader bootstrap (`.S`), PRX modules (`tests/ingame`), and in-game tests | `PS3DEV` |

A preset is only loaded once its profile is enabled in Settings (the profile
switcher alone does not load it). After enabling one, run **Tools → CMake →
Reset Cache and Reload Project**. Then pick the profile in the editor's context
switcher (bottom right). The CMake tool window shows each profile's configure
output; a profile without it was never loaded.

The presets pin the generator (Unix Makefiles). CMake refuses to reuse a build
directory with another generator, and CLion would otherwise pick Ninja.

Use the PPU profile for loader and module code: in `host`, PSL1GHT headers and
`ppu-gcc` do not exist, so those files are not part of any target.

## The PPU profile: `CMakeUserPresets.json`

The `ppu` preset reads `PS3DEV` from the environment, and CLion usually does
not have it. Put a local preset in `CMakeUserPresets.json` at the repository
root. Git ignores it.

```json
{
  "version": 3,
  "configurePresets": [
    {
      "name": "ppu-local",
      "displayName": "PS3 PPU (this machine)",
      "inherits": "ppu",
      "binaryDir": "${sourceDir}/build/ppu-local",
      "cacheVariables": { "PS3DEV": "/path/to/ps3dev" }
    }
  ],
  "buildPresets": [ { "name": "ppu-local", "configurePreset": "ppu-local" } ],
  "testPresets": [
    { "name": "ppu-local", "configurePreset": "ppu-local", "output": { "outputOnFailure": true } }
  ]
}
```

Its own `binaryDir` matters. A build directory remembers the Python command
found when it was configured. `build/ppu`, when configured inside the ps3dev
distrobox, holds `distrobox-host-exec python3`, which fails outside the
container. CLion runs on the host, so give it a directory configured on the
host.

## Tasks

Developer tasks are CMake targets (`tools/CMakeLists.txt`), so they show up in
the target list of the run configuration selector, next to the build targets.
They also run from a terminal: `cmake --build --preset host -t <target>`.
None is part of the default build.

| Target | Does |
| --- | --- |
| `headergen` | Regenerates `sdk/include/luna/games/*/classes.h` (`docs/headergen.md`). |
| `fieldslint` | Lints the pinned ReLunacy `.fields`, warnings included (`docs/fieldslint.md`). |
| `ps3dev-image` | Builds the toolchain container image (podman or docker). |
| `ps3dev-toolchain` | Builds the pinned PS3 toolchain into `LUNA_TOOLCHAIN_DIR` (default `~/ps3dev`) inside that image; 30-90 min. Then use that directory as `PS3DEV`. |
| `update-fixtures` | PPU profile only: refreshes `tests/host/fixtures/hello.{elf,sprx}`. |

The container targets exist only when podman or docker is found.

## Tests

**Run → Edit Configurations → + → CTest Application** runs the CTests of the
selected profile. Single Python tests also run from the editor once a Python
interpreter is set (Python plugin). Mark `tools/fieldslint` and
`tools/headergen` as source roots so that `import fields` resolves.

## Generated files

`sdk/include/luna/games/*/classes.h` is generated (`docs/headergen.md`). Edits
there are overwritten, and `headergen.up_to_date` fails until they are undone.

- To fix a class name's spelling, edit `tools/headergen/names/<game>.csv`.
- To fix anything else about a field, fix the `.fields` upstream.
