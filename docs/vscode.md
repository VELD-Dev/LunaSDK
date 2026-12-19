# Writing a mod in VS Code (dev container)

The mod template (`sdk/template/`) opens in VS Code inside a **dev
container**: a container image with the PS3 toolchain, the SDK, a prebuilt
loader and clangd. Nothing else is installed on the machine, and it works the
same on Windows, macOS and Linux.

| You install | For |
| --- | --- |
| [VS Code](https://code.visualstudio.com/) | the editor |
| Docker Desktop (Windows, macOS) or Docker / Podman (Linux) | running the container |
| With Podman: `podman-compose` | the template's container is a compose service |
| [RPCS3](https://rpcs3.net/), with A Crack in Time 01.20 (NPUA80966) | the game |

The image is `ghcr.io/veld-dev/lunasdk-dev:latest`. **Not published yet**:
until it is, build it once from a LunaSDK checkout (30-90 min, mostly the
toolchain):

```sh
podman build -t ghcr.io/veld-dev/lunasdk-dev:latest -f tools/devcontainer/Containerfile .
# or: docker build ... (same arguments), or the CMake target dev-image
```

## First time

1. Copy `sdk/template/` out of LunaSDK and rename it. In `CMakeLists.txt`,
   set `GUID`, `NAME`, `DESCRIPTION`, `AUTHOR` and the target name.
2. Tell the container where RPCS3 keeps its files: set the environment
   variable **`LUNA_RPCS3_DIR`** on your machine to the folder that holds
   `dev_hdd0/` and `patches/`. Then restart VS Code, so it sees the variable.

   | System | Folder |
   | --- | --- |
   | Windows | the folder holding `rpcs3.exe` |
   | macOS | `~/Library/Application Support/rpcs3` |
   | Linux (Flatpak) | `~/.var/app/net.rpcs3.RPCS3/config/rpcs3` |
   | Linux (AppImage, native) | `~/.config/rpcs3` |

   **Podman only** (rootless): also set **`LUNA_USERNS=keep-id`**, so files
   the container writes stay yours (without it, the build fails with
   "permission denied"). In VS Code's settings, set **Dev › Containers:
   Docker Path** to `podman` and **Docker Compose Path** to `podman-compose`.
   Docker users skip this.

3. Open the folder in VS Code and accept the recommended extensions. Then run
   **Dev Containers: Reopen in Container** (from the command palette, F1).
   The first start downloads the image.
4. CMake Tools configures the project with the `ppu` preset. clangd then
   indexes it: completion, go-to-definition and hover documentation work on
   the game's classes, `Game::`, `Luna::` and everything in the SDK.

## Every day

| Do | How |
| --- | --- |
| Build | **Ctrl+Shift+B** (task "Build mod"), or F7 |
| Deploy to RPCS3 | task **"Deploy to RPCS3"** (Terminal → Run Task). It builds the target `luna_deploy`, which installs every mod of the project into RPCS3 and regenerates the game's patch. The first deploy also installs the loader |
| First run only | in RPCS3, **Manage → Game Patches**, tick **LunaModLoader bootstrap** under A Crack in Time (01.20). RPCS3 leaves patches off until ticked; later deploys keep it ticked |
| Run | restart the game in RPCS3. The loader reads mods and the patch at boot; the log is `dev_hdd0/game/NPUA80966/USRDIR/luna.log` |

The container cannot start or restart RPCS3 (it runs on the host), so the
last step stays manual.

## How it fits together

- **`.devcontainer/`**: `devcontainer.json` names the extensions;
  `compose.yaml` mounts the mod folder at `/workspace` and `LUNA_RPCS3_DIR` at
  `/rpcs3`. Unset, it mounts an empty folder and deploying says so.
- **The image** (`tools/devcontainer/Containerfile`) sets `PS3DEV`,
  `LUNA_SDK` (an SDK copy in `/opt/lunasdk`), `LUNA_SDK_BUILD` (the loader
  and bootstrap that `luna install` copies) and `LUNA_RPCS3=/rpcs3`. The
  `ppu` preset reads the first two; `luna.py` reads the last two.
- **Completion**: the presets export `compile_commands.json`; CMake Tools
  copies it to the mod folder, where clangd reads it (`.clangd`).
  `--query-driver` (`.vscode/settings.json`) lets clangd ask `ppu-g++` for its
  target (big-endian powerpc64) and system headers, so its analysis matches
  the real compiler.
- **Hover documentation** comes from the generated headers: the `.fields`
  descriptions, `decls/` docs and statuses, written as `///` comments.

## Without the container

The template also builds with a toolchain installed on the machine
(Linux, or WSL on Windows): copy `CMakeUserPresets.json.example` to
`CMakeUserPresets.json`, put `PS3DEV` and `LUNA_SDK` in it, and pick the
`ppu-local` preset (also what CLion uses, [clion.md](clion.md)). The same
`.vscode/` settings and tasks work; `luna.py` then finds RPCS3 in the usual
places, or in `LUNA_RPCS3`.

## Visual Studio

Visual Studio reads the same `CMakePresets.json`. There is no Windows build
of the PS3 toolchain, so it has to build through WSL or a container. That
setup is not tested yet.

## Console

Deploying to a real PS3 (FTP through webMAN, then restarting the game) is
planned. It waits for the console half of the loader (phase 0).
