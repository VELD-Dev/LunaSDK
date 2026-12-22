#!/usr/bin/env python3
"""luna: install and remove LunaSDK mods, and keep the Luna RPCS3 patch in sync.

  luna.py -t TITLE_ID [--rpcs3 DIR] [--build DIR] list
  luna.py -t TITLE_ID [--rpcs3 DIR] [--build DIR] install <mod folder>
  luna.py -t TITLE_ID [--rpcs3 DIR] [--build DIR] remove <guid>
  luna.py -t TITLE_ID [--rpcs3 DIR] [--build DIR] install-loader
  luna.py -t TITLE_ID [--rpcs3 DIR] [--build DIR] [--elf EBOOT.elf] sync
  luna.py hooks-from-elf --elf <mod.elf> --manifest <mod.json>      (build step)

install copies a mod folder (mod.json, module, files) into
<rpcs3>/dev_hdd0/game/<TITLE_ID>/USRDIR/mods/<folder name>/, and turns its
manifest "icon" (PNG) into .luna/icon.swf + .luna/icon.tga for the in-game
Mods screen (tools/luna/icon.py); remove deletes
the folder of the mod with that guid; both then sync. install-loader copies
the built loader (<build>/USRDIR/LunaModLoader.sprx) next to the EBOOT, in
<rpcs3>/dev_hdd0/game/<TITLE_ID>/USRDIR/, and the built-in mods for that title
(luna.ui) into its mods/ folder, then syncs (the bootstrap patch).

sync regenerates <rpcs3>/patches/<TITLE_ID>_patch.yml: the bootstrap, plus a
hook stub for every function the installed mods declare in their mod.json
"hooks" (docs/hooks.md). The patch entry keeps its name, so it stays ticked
in RPCS3's Patch Manager. Needed only when that set of functions changes;
the loader names any code hook that has no stub.

Unsafe mods ("unsafe": true, built against this EBOOT's eboot_sha1) may
also hook unknown functions of the symbol file and code addresses
("0x0012ABCD"). An address must be the start of a function of the symbol
file, or, with --elf (the decrypted EBOOT the symbol file names), any
function start whose first instruction can be relocated.

hooks-from-elf copies the names a mod declared with LUNA_CODE_HOOK_TARGET
(section .luna.hooks of its ELF) into its mod.json "hooks"; luna_add_mod
runs it after each build.

--rpcs3: RPCS3's configuration folder (default: $LUNA_RPCS3, then the
Flatpak one, ~/.config/rpcs3, ~/Library/Application Support/rpcs3). --build: the PPU build folder holding
loader/bootstrap/bootstrap-<TITLE_ID>.bin (default: build/ppu-local).
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import shutil
import struct
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "rpcs3patch"))

import rpcs3patch  # noqa: E402

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import icon as luna_icon  # noqa: E402

HOOKS_SECTION = ".luna.hooks"
LOADER = "LunaModLoader.sprx"                # the bootstrap loads USRDIR/<this>
BUILTIN_MODS = ("luna.ui",)                  # built with the loader, installed with it
PATCH_ENTRY = "LunaModLoader bootstrap"   # tools/rpcs3patch
NAME_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
ADDRESS_RE = re.compile(r"0x[0-9A-F]{8}")   # Luna::Unsafe *_AT targets


def is_target(h: object) -> bool:
    return isinstance(h, str) and bool(NAME_RE.fullmatch(h) or ADDRESS_RE.fullmatch(h))


class LunaError(Exception):
    pass


# ---- mod.json ------------------------------------------------------------------

def strip_json(text: str) -> str:
    """mod.json accepts // and /* */ comments and trailing commas
    (docs/mod-manifest.md): remove them for Python's json."""
    out, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if c == '"':
            j = i + 1
            while j < n and text[j] != '"':
                j += 2 if text[j] == "\\" else 1
            out.append(text[i:j + 1])
            i = j + 1
        elif text.startswith("//", i):
            while i < n and text[i] != "\n":
                i += 1
        elif text.startswith("/*", i):
            end = text.find("*/", i + 2)
            if end < 0:
                raise LunaError("unterminated comment")
            i = end + 2
        else:
            out.append(c)
            i += 1
    return re.sub(r",(\s*[\]}])", r"\1", "".join(out))


def read_manifest(path: pathlib.Path) -> dict:
    try:
        data = json.loads(strip_json(path.read_text(encoding="utf-8-sig")))
    except (OSError, ValueError, LunaError) as exc:
        raise LunaError(f"{path}: {exc}") from None
    if not isinstance(data, dict):
        raise LunaError(f"{path}: not a JSON object")
    return data


def manifest_hooks(path: pathlib.Path, data: dict) -> list[str]:
    hooks = data.get("hooks", [])
    if not isinstance(hooks, list) or not all(is_target(h) for h in hooks):
        raise LunaError(f"{path}: 'hooks' must be an array of function names or 0x%08X code addresses")
    return hooks


# ---- hooks-from-elf ------------------------------------------------------------

def elf_section(elf: bytes, name: str) -> bytes | None:
    """Contents of section `name` of a big-endian ELF64 (PPU), or None."""
    if elf[:4] != b"\x7fELF" or elf[4] != 2 or elf[5] != 2:
        raise LunaError("not a big-endian ELF64 file")
    shoff, = struct.unpack_from(">Q", elf, 0x28)
    shentsize, shnum, shstrndx = struct.unpack_from(">HHH", elf, 0x3A)
    headers = [struct.unpack_from(">IIQQQQ", elf, shoff + i * shentsize) for i in range(shnum)]
    strtab = headers[shstrndx][4] if shnum else 0
    for nm, _typ, _flags, _addr, off, size in headers:
        end = elf.index(b"\0", strtab + nm)
        if elf[strtab + nm:end].decode("ascii", "replace") == name:
            return elf[off:off + size]
    return None


def elf_hooks(elf_bytes: bytes) -> list[str]:
    raw = elf_section(elf_bytes, HOOKS_SECTION)
    if raw is None:
        return []
    names = [n.decode("utf-8") for n in raw.split(b"\0") if n]
    for n in names:
        if not is_target(n):
            raise LunaError(f"{HOOKS_SECTION}: '{n}' is not a function name or code address")
    return sorted(set(names))


def hooks_from_elf(elf_path: str, manifest_path: str) -> None:
    hooks = elf_hooks(pathlib.Path(elf_path).read_bytes())
    path = pathlib.Path(manifest_path)
    data = read_manifest(path)
    if data.get("unsafe") is not True:
        unsafe_only = [h for h in hooks if ADDRESS_RE.fullmatch(h)]
        if unsafe_only:
            raise LunaError(f"{elf_path}: hooks by address ({', '.join(unsafe_only)}) need an unsafe mod "
                            f"(luna_add_mod(... UNSAFE))")
    if hooks:
        data["hooks"] = hooks
    else:
        data.pop("hooks", None)
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    if path.read_text(encoding="utf-8") != text:
        path.write_text(text, encoding="utf-8")


# ---- install, remove, sync -------------------------------------------------------

def default_rpcs3() -> pathlib.Path:
    """RPCS3's configuration folder: $LUNA_RPCS3 (the dev container mounts it
    at /rpcs3), else the usual places on Linux (Flatpak, native) and macOS.
    Windows builds of RPCS3 keep it next to rpcs3.exe: set LUNA_RPCS3."""
    env = os.environ.get("LUNA_RPCS3")
    if env:
        p = pathlib.Path(env)
        if not (p / "dev_hdd0").is_dir():
            hint = (" In the dev container, set LUNA_RPCS3_DIR on the host to RPCS3's folder, then"
                    " rebuild the container (docs/vscode.md)." if env == "/rpcs3" else "")
            raise LunaError(f"LUNA_RPCS3={env}: no dev_hdd0 there (not RPCS3's folder, or not mounted).{hint}")
        return p
    home = pathlib.Path.home()
    for p in (home / ".var/app/net.rpcs3.RPCS3/config/rpcs3", home / ".config/rpcs3",
              home / "Library/Application Support/rpcs3"):
        if p.is_dir():
            return p
    raise LunaError("RPCS3 configuration folder not found: pass --rpcs3 or set LUNA_RPCS3 "
                    "(on Windows, the folder holding rpcs3.exe)")


class Game:
    def __init__(self, title_id: str, rpcs3: pathlib.Path, build: pathlib.Path):
        if not re.fullmatch(r"[A-Z]{4}[0-9]{5}", title_id):
            raise LunaError(f"'{title_id}' is not a title ID")
        self.title_id = title_id
        self.usrdir = rpcs3 / "dev_hdd0" / "game" / title_id / "USRDIR"
        self.mods = self.usrdir / "mods"
        self.patch = rpcs3 / "patches" / f"{title_id}_patch.yml"
        self.bootstrap = build / "loader" / "bootstrap" / f"bootstrap-{title_id}.bin"
        self.loader = build / "USRDIR" / LOADER
        found = sorted(ROOT.glob(f"symbols/*/{title_id}-*.yaml"))
        if len(found) != 1:
            raise LunaError(f"{title_id}: expected one symbol file in symbols/, found {len(found)}")
        self.symbols = found[0]
        self.eboot: pathlib.Path | None = None   # --elf

    def installed(self) -> list[tuple[pathlib.Path, dict | None, str | None]]:
        """(folder, manifest or None, error or None) of each mod folder."""
        out = []
        if self.mods.is_dir():
            for d in sorted(p for p in self.mods.iterdir() if p.is_dir()):
                try:
                    out.append((d, read_manifest(d / "mod.json"), None))
                except LunaError as exc:
                    out.append((d, None, str(exc)))
        return out


def foreign_patches(text: str) -> list[str]:
    """Names of the patches in a patch file other than Luna's own entry:
    sync rewrites the whole file, so it must not hold anything else."""
    import yaml
    try:
        data = yaml.safe_load(text) or {}
    except yaml.YAMLError:
        return ["(unreadable file)"]
    names = []
    for key, value in data.items() if isinstance(data, dict) else ():
        if key in ("Version", "Anchors"):
            continue
        if not isinstance(value, dict):
            names.append(str(key))
            continue
        names += [str(n) for n in value if n != PATCH_ENTRY]
    return sorted(set(names))


def load_eboot(path: pathlib.Path, db: dict):
    sys.path.insert(0, str(ROOT / "tools" / "symbols"))
    import lunasym
    elf, sha1 = lunasym.load_elf(str(path))
    if sha1 != db.get("eboot_sha1"):
        raise LunaError(f"{path}: SHA-1 {sha1}, but the symbol file is for {db.get('eboot_sha1')}")
    return lambda address: lunasym.read_word(elf, address)


def sync(game: Game, out=sys.stdout, eboot: pathlib.Path | None = None) -> list[str]:
    import yaml
    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    db = yaml.load(game.symbols.read_text(encoding="utf-8"), Loader=loader)
    functions = [s for s in db.get("symbols", []) if s.get("kind") == "function"]
    names = {s["name"]: s for s in functions}
    by_code = {int(s["code"]): s for s in functions if s.get("code") is not None and s.get("first_insn") is not None}
    eboot = eboot or game.eboot
    read_word = load_eboot(eboot, db) if eboot else None
    hooks: dict[str, list[str]] = {}                  # verified or named, by name
    raw: dict[int, tuple[str, int, list[str]]] = {}   # unsafe: code -> (label, first insn, folders)
    for folder, data, error in game.installed():
        if data is None:
            print(f"warning: {folder.name}: {error}; its hooks are not counted", file=out)
            continue
        unsafe = data.get("unsafe") is True
        targets = manifest_hooks(folder / "mod.json", data)
        if unsafe and targets and data.get("eboot_sha1") != db.get("eboot_sha1"):
            print(f"warning: {folder.name}: unsafe mod built against another EBOOT (eboot_sha1 "
                  f"{data.get('eboot_sha1')}); the loader skips it, no stubs", file=out)
            continue
        for h in targets:
            def skip(why: str) -> None:
                print(f"warning: {folder.name}: '{h}' {why}; no stub", file=out)
            if ADDRESS_RE.fullmatch(h):
                if not unsafe:
                    skip("is a code address: only unsafe mods hook by address")
                    continue
                code = int(h, 16)
                sym = by_code.get(code)
                if sym is not None:
                    label, insn = sym["name"], int(sym["first_insn"])
                elif read_word is not None and read_word(code) is not None:
                    label, insn = h, read_word(code)
                else:
                    skip("is not the start of a function of the symbol file (pass --elf EBOOT.elf to "
                         "read its first instruction from the EBOOT)" if read_word is None
                         else "is not in the EBOOT's loaded code")
                    continue
            else:
                sym = names.get(h)
                if sym is None or sym.get("code") is None or sym.get("first_insn") is None:
                    skip(f"is not a function of {game.title_id}")
                    continue
                if sym.get("status") in ("verified", "named"):
                    hooks.setdefault(h, []).append(folder.name)
                    continue
                if not unsafe:
                    skip(f"is {sym.get('status')}: only unsafe mods hook unknown functions")
                    continue
                code, label, insn = int(sym["code"]), h, int(sym["first_insn"])
            try:
                rpcs3patch.hook_stub(code, insn, 0)
            except rpcs3patch.HookError as exc:
                skip(f"cannot be hooked ({exc})")
                continue
            raw.setdefault(code, (label, insn, []))[2].append(folder.name)
    # A raw target that is also hooked by name shares its stub.
    for h in hooks:
        code = int(names[h]["code"])
        if code in raw:
            hooks[h] += raw.pop(code)[2]
    if not game.bootstrap.is_file():
        raise LunaError(f"{game.bootstrap} not found: build the SDK (cmake --build) or pass --build")
    try:
        text = rpcs3patch.bootstrap_patch(game.bootstrap.read_bytes(), db, hooks=sorted(hooks),
                                          raw=[(label, code, insn) for code, (label, insn, _) in raw.items()])
    except (KeyError, ValueError) as exc:
        raise LunaError(f"cannot generate the patch: {exc}") from None
    game.patch.parent.mkdir(parents=True, exist_ok=True)
    old = game.patch.read_text(encoding="utf-8") if game.patch.exists() else None
    if old is not None:
        others = foreign_patches(old)
        if others:
            raise LunaError(f"{game.patch} also holds other patches ({', '.join(others)}); "
                            f"move them to patch.yml or imported_patch.yml, then run sync again")
    if old != text:
        game.patch.write_text(text, encoding="utf-8")
        print(f"wrote {game.patch} ({len(hooks) + len(raw)} hook stubs)", file=out)
    else:
        print(f"{game.patch} is up to date ({len(hooks) + len(raw)} hook stubs)", file=out)
    for h in sorted(hooks):
        print(f"  {h}: {', '.join(sorted(set(hooks[h])))}", file=out)
    for code, (label, _, folders) in sorted(raw.items()):
        print(f"  {label} (unsafe, 0x{code:08X}): {', '.join(sorted(set(folders)))}", file=out)
    return sorted(hooks) + [label for _, (label, _, _) in sorted(raw.items())]


def install(game: Game, src: pathlib.Path, out=sys.stdout) -> None:
    data = read_manifest(src / "mod.json")
    manifest_hooks(src / "mod.json", data)
    guid = data.get("guid")
    for folder, other, _ in game.installed():
        if other and other.get("guid") == guid and folder.name != src.name:
            raise LunaError(f"guid '{guid}' is already installed in mods/{folder.name}: remove it first")
    dst = game.mods / src.name
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)
    print(f"installed {guid} {data.get('version', '')} in {dst}", file=out)
    # The in-game Mods screen shows the manifest icon through a generated icon movie (tools/luna/icon.py).
    icon = data.get("icon")
    if isinstance(icon, str) and icon:
        try:
            luna_icon.write_icon(dst / icon, dst)
        except luna_icon.IconError as exc:
            print(f"warning: icon '{icon}': {exc}; the Mods screen shows a placeholder", file=out)
    # A first install (fresh RPCS3, dev container): put the loader in too.
    if not (game.usrdir / LOADER).is_file():
        if game.loader.is_file():
            shutil.copyfile(game.loader, game.usrdir / LOADER)
            print(f"installed {LOADER} in {game.usrdir} (it was missing)", file=out)
            install_builtins(game, out)
        else:
            print(f"warning: {LOADER} is not installed and {game.loader} is not built: "
                  "mods do not load without it (install-loader)", file=out)
    sync(game, out)


def install_builtins(game: Game, out=sys.stdout) -> None:
    """The built-in mods for this title go with the loader (docs/ui-patches.md)."""
    for guid in BUILTIN_MODS:
        src = game.loader.parent / "mods" / guid
        if not (src / "mod.json").is_file():
            continue
        data = read_manifest(src / "mod.json")
        if any(str(t).split(":")[0] == game.title_id for t in data.get("games", [])):
            shutil.copytree(src, game.mods / guid, dirs_exist_ok=True)
            print(f"installed the built-in mod {guid}", file=out)


def install_loader(game: Game, out=sys.stdout) -> None:
    if not game.loader.is_file():
        raise LunaError(f"{game.loader} not found: build the SDK (cmake --build) or pass --build")
    game.usrdir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(game.loader, game.usrdir / LOADER)
    print(f"installed {LOADER} in {game.usrdir}", file=out)
    install_builtins(game, out)
    sync(game, out)


def remove(game: Game, guid: str, out=sys.stdout) -> None:
    hits = [f for f, data, _ in game.installed() if data and data.get("guid") == guid]
    if not hits:
        raise LunaError(f"no installed mod has guid '{guid}'")
    for f in hits:
        shutil.rmtree(f)
        print(f"removed {guid} ({f})", file=out)
    sync(game, out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("-t", "--title")
    ap.add_argument("--rpcs3", type=pathlib.Path)
    ap.add_argument("--build", type=pathlib.Path, default=ROOT / "build" / "ppu-local")
    ap.add_argument("--elf", dest="eboot", type=pathlib.Path,
                    help="decrypted EBOOT (sync): first instructions of unsafe hooks by address")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    sub.add_parser("sync")
    i = sub.add_parser("install")
    i.add_argument("folder", type=pathlib.Path)
    sub.add_parser("install-loader")
    r = sub.add_parser("remove")
    r.add_argument("guid")
    h = sub.add_parser("hooks-from-elf")
    h.add_argument("--elf", required=True)
    h.add_argument("--manifest", required=True)
    args = ap.parse_args(argv)
    try:
        if args.cmd == "hooks-from-elf":
            hooks_from_elf(args.elf, args.manifest)
            return 0
        if not args.title:
            raise LunaError("-t TITLE_ID is required")
        game = Game(args.title, args.rpcs3 or default_rpcs3(), args.build)
        game.eboot = args.eboot
        if args.cmd == "list":
            for folder, data, error in game.installed():
                if data is None:
                    print(f"{folder.name}: {error}")
                else:
                    hooks = data.get("hooks") or []
                    print(f"{folder.name}: {data.get('guid')} {data.get('version')}"
                          + (f" by {data['author']}" if data.get("author") else "")
                          + (f", hooks {', '.join(hooks)}" if hooks else ""))
        elif args.cmd == "sync":
            sync(game)
        elif args.cmd == "install":
            install(game, args.folder.resolve())
        elif args.cmd == "install-loader":
            install_loader(game)
        else:
            remove(game, args.guid)
    except LunaError as exc:
        print(f"luna: error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
