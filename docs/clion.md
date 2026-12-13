# Working in CLion

LunaSDK is a CMake project, and the project model comes from
`CMakePresets.json`. `.idea/` is not committed; the shared run configurations
are, in `.run/`. The setup below is done once per machine.

There are three kinds of configuration, each with its own job:

| Kind | Where | Answers |
| --- | --- | --- |
| CMake presets → CLion **profiles** | `CMakePresets.json`, `CMakeUserPresets.json` | *how* to configure: which compiler, which build folder |
| **Targets** | the `CMakeLists.txt` files | *what* to build |
| **Run configurations** | `.run/` (shared), `.idea/workspace.xml` (yours) | *what one click does*: build a target, run tests |

## Profiles (presets)

| Profile | Defined in | Build folder | What it is for | Who needs it |
| --- | --- | --- | --- | --- |
| `host` | `CMakePresets.json` | `build/host` | Python tools, host tests (lints, generators, PPC decoder, loader core, hook engine, SDK runtime), SDK header check. No PS3 toolchain | every contributor |
| `ppu` | `CMakePresets.json` | `build/ppu` | The PS3 side: bootstrap, loader, PRX modules, test mods, PPU tests. Reads `PS3DEV` from the environment; CI and the toolchain container use it | CI and terminal builds; in CLion, use `ppu-local` |
| `ppu-local` | your `CMakeUserPresets.json` (not committed) | `build/ppu-local` | `ppu` with your `PS3DEV` written in, because CLion usually has no `PS3DEV` | anyone touching loader, SDK runtime, test mods |
| `Debug` | created by CLion | `cmake-build-debug` | nothing: a plain host build duplicating `host` | nobody, so delete it |

Enable `host` and `ppu-local` in **Settings → Build, Execution, Deployment →
CMake**, delete `Debug`, then **Tools → CMake → Reset Cache and Reload
Project**. A profile is only loaded once it is enabled there (the profile
switcher alone does not load it); the CMake tool window shows each loaded
profile's configure output.

Use `ppu-local` for loader and module code: in `host`, PSL1GHT headers and
`ppu-gcc` do not exist, so those files are not part of any target.

The presets pin the generator (Unix Makefiles). CMake refuses to reuse a build
directory with another generator, and CLion would otherwise pick Ninja.

### `CMakeUserPresets.json`

At the repository root (git ignores it):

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

Keep the name `ppu-local`: the shared run configurations use it. Its own
`binaryDir` matters too. A build directory remembers the Python command found
when it was configured, and `build/ppu` configured inside the ps3dev distrobox
holds `distrobox-host-exec python3`, which fails outside the container.

A mod (`sdk/template`, `examples/<mod>/`) is a separate CMake project with its
own presets: open its folder on its own (its README).

## Shared run configurations (`.run/`)

These are the run configurations worth a click. CLion loads them from `.run/`
and shows them grouped by folder in the run configuration selector.

| Folder | Configuration | Profile | Does | When a contributor needs it |
| --- | --- | --- | --- | --- |
| Tests | Tests (host) | host | every host CTest (Python unit tests, `*.up_to_date` checks, C++ host tests) | before every commit; CI runs the same |
| Tests | Tests (PPU) | ppu-local | builds everything for the PS3 and runs the PPU CTests (manifests, smoke mods, template build, fixtures) | after touching the loader, SDK headers or runtime, CMake modules, generated headers |
| Generate & lint | Regenerate headers (headergen) | host | rewrites `sdk/include/luna/games/*/` from the `.fields` and `decls/` | after editing `decls/`, `symbols/`, a names CSV, or bumping ReLunacy |
| Generate & lint | Lint decls (declslint) | host | checks `decls/` against the `.fields` and `symbols/` | after editing `decls/` or `symbols/` (its errors are also a host test) |
| Generate & lint | Lint .fields (fieldslint) | host | lints the pinned ReLunacy `.fields`, warnings included | when bumping the submodule or preparing a ReLunacy PR |
| Generate & lint | Refresh hello fixtures (update-fixtures) | ppu-local | copies the built `hello.elf`/`hello.sprx` into `tests/host/fixtures/` | only when `ppu.*_fixture_up_to_date` fails after a deliberate change to the PRX tooling |
| Toolchain | Build PS3 toolchain (ps3dev-toolchain) | host | builds the toolchain container image, then the pinned toolchain into `~/ps3dev` (30-90 min) | once per machine, if you have no `PS3DEV` (podman or docker needed) |
| RPCS3 | Install loader into RPCS3 | ppu-local | builds the loader and the bootstrap, copies `LunaModLoader.sprx` next to the EBOOT in RPCS3 and regenerates the Luna patch (`luna.py install-loader`) | once per machine, then after every loader change |
| RPCS3 | Install lua-check into RPCS3 | ppu-local | builds the `lua-check` test mod and installs it with `luna install` | for `docs/procedures/acit-lua-second-pass.md` |

Every task also runs from a terminal: `cmake --build --preset host -t headergen`.

## The automatic "CMake Application" configurations

CLion also creates a "CMake Application" configuration for every target it
finds: about 40 here, most of them not runnable. They live in your
`.idea/workspace.xml`, so they are yours to keep or delete (**Run → Edit
Configurations**, select, **−**), but a CMake reload creates them again
unless you untick **Settings → Advanced Settings → Run/Debug → Generate
configurations for new targets automatically** (all or nothing: CLion cannot
skip only some targets). The shared ones in `.run/` are not affected. Each
target and whether it deserves one:

| Target(s) | Profile | What it is | Run configuration? |
| --- | --- | --- | --- |
| `headergen`, `declslint`, `fieldslint`, `update-fixtures`, `ps3dev-toolchain` | host / ppu-local | tasks | shared one in `.run/` |
| `ps3dev-image` | host | the container image alone; `ps3dev-toolchain` builds it first | no |
| `loader_core_tests`, `loader_hook_tests`, `sdk_tests` | host | C++ host test executables, also run by Tests (host) | only to debug one: keep CLion's own |
| `luna_sdk_headers` | both | compiles every SDK header, so CLion indexes them | no (built by default) |
| `luna_bootstrap` | ppu-local | the bootstrap blobs and RPCS3 patches, one per supported title | no (built by default) |
| `luna_loader` | ppu-local | `LunaModLoader.sprx`, the mod loader | no (built by default) |
| `luna_loader_install` | ppu-local | installs the loader into RPCS3 | shared one in `.run/` |
| `luna_hello` | ppu-local | phase 0's hello-world PRX; source of the host test fixtures | no |
| `luna_test_first`, `_plugin`, `_second`, `_broken_start`, `_broken_dependent`, `luna_test_broken_manifest` | ppu-local | phase 4 loader test mods (`docs/procedures/phase4-loader.md`) | no; installed by hand with `luna.py` |
| `luna_test_hook_a`, `luna_test_hook_b` | ppu-local | phase 5 hook test mods (`docs/procedures/phase5-hooks.md`) | no |
| `luna_sdk_smoke`, `luna_sdk_smoke_unsafe` | ppu-local | SDK build checks for a non-existent title, never installed | no |
| `luna_test_lua_check` | ppu-local | the second Lua pass's in-game check | its `_install` target is shared in `.run/` |
| `<mod>_install` | ppu-local | installs one test mod into RPCS3 (`luna install`) | only for the procedure you are running |
| `*_objects`, `luna_bootstrap_<TITLE>` | ppu-local | internal: the compiled objects a PRX or bootstrap is linked from | no |

## Tests

Tests (host) and Tests (PPU) run all CTests of their profile. To run one,
duplicate the configuration and set a test pattern. Single Python tests also
run from the editor once a Python interpreter is set (Python plugin). Mark
`tools/fieldslint` and `tools/headergen` as source roots so that
`import fields` resolves.

## Generated files

`sdk/include/luna/games/*/` is generated (`docs/headergen.md`). Edits there are
overwritten, and `headergen.up_to_date` fails until they are undone.

- To fix a class name's spelling, edit `tools/headergen/names/<game>.csv`.
- To fix anything else about a field, fix the `.fields` upstream.
- Functions, types and globals come from `decls/` (`docs/decls-format.md`).
