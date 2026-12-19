"""Host tests for tools/luna/luna.py: manifests, .luna.hooks, install/remove/sync."""
import io
import json
import pathlib
import struct
import sys
import tempfile
import unittest
import unittest.mock

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "luna"))

import luna as L  # noqa: E402


def elf_with_section(name: str, data: bytes) -> bytes:
    """A minimal big-endian ELF64 with a null section, `name` and .shstrtab."""
    shstr = b"\0" + name.encode() + b"\0.shstrtab\0"
    body = data + shstr
    shoff = 64 + len(body)
    shoff += (-shoff) % 8
    hdr = bytearray(64)
    hdr[0:4] = b"\x7fELF"
    hdr[4], hdr[5], hdr[6] = 2, 2, 1
    struct.pack_into(">HHIQQQIHHHHHH", hdr, 16, 2, 21, 1, 0, 0, shoff, 0, 64, 0, 0, 64, 3, 2)
    def sh(nm, typ, off, size):
        return struct.pack(">IIQQQQIIQQ", nm, typ, 0, 0, off, size, 0, 0, 1, 0)
    secs = sh(0, 0, 0, 0) + sh(1, 1, 64, len(data)) + sh(1 + len(name) + 1, 3, 64 + len(data), len(shstr))
    return bytes(hdr) + body + b"\0" * (shoff - 64 - len(body)) + secs


class Manifest(unittest.TestCase):
    def test_strip_json(self):
        text = '{ // c\n "a": "x // not a comment", /* b */ "b": [1, 2,], }'
        self.assertEqual(json.loads(L.strip_json(text)), {"a": "x // not a comment", "b": [1, 2]})

    def test_hooks_key(self):
        p = pathlib.Path("mod.json")
        self.assertEqual(L.manifest_hooks(p, {}), [])
        self.assertEqual(L.manifest_hooks(p, {"hooks": ["Class_SizeOf"]}), ["Class_SizeOf"])
        for bad in ("Class_SizeOf", ["1abc"], [3], ["a b"]):
            with self.assertRaises(L.LunaError):
                L.manifest_hooks(p, {"hooks": bad})

    def test_foreign_patches(self):
        ours = 'Version: 1.2\nPPU-ab:\n  "LunaModLoader bootstrap":\n    Games: {}\n'
        self.assertEqual(L.foreign_patches(ours), [])
        other = ours + '  "60 FPS":\n    Games: {}\n'
        self.assertEqual(L.foreign_patches(other), ["60 FPS"])
        self.assertEqual(L.foreign_patches("PPU-ab: [\n"), ["(unreadable file)"])


class ElfHooks(unittest.TestCase):
    def test_names(self):
        elf = elf_with_section(".luna.hooks", b"Hero_Get\0Class_SizeOf\0Hero_Get\0")
        self.assertEqual(L.elf_hooks(elf), ["Class_SizeOf", "Hero_Get"])

    def test_no_section(self):
        self.assertEqual(L.elf_hooks(elf_with_section(".text", b"\0\0\0\0")), [])

    def test_bad_name(self):
        with self.assertRaises(L.LunaError):
            L.elf_hooks(elf_with_section(".luna.hooks", b"not a name\0"))

    def test_address_targets_need_an_unsafe_mod(self):
        with tempfile.TemporaryDirectory() as d:
            elf = pathlib.Path(d) / "m.elf"
            man = pathlib.Path(d) / "mod.json"
            elf.write_bytes(elf_with_section(".luna.hooks", b"0x00669840\0sub_4FB5C\0"))
            man.write_text('{"guid": "m"}')
            with self.assertRaises(L.LunaError):
                L.hooks_from_elf(str(elf), str(man))
            man.write_text('{"guid": "m", "unsafe": true}')
            L.hooks_from_elf(str(elf), str(man))
            self.assertEqual(json.loads(man.read_text())["hooks"], ["0x00669840", "sub_4FB5C"])

    def test_manifest_update(self):
        with tempfile.TemporaryDirectory() as d:
            elf = pathlib.Path(d) / "m.elf"
            man = pathlib.Path(d) / "mod.json"
            elf.write_bytes(elf_with_section(".luna.hooks", b"Hero_Get\0"))
            man.write_text('{"guid": "m", "hooks": ["Old"]}')
            L.hooks_from_elf(str(elf), str(man))
            self.assertEqual(json.loads(man.read_text())["hooks"], ["Hero_Get"])
            elf.write_bytes(elf_with_section(".text", b""))
            L.hooks_from_elf(str(elf), str(man))
            self.assertNotIn("hooks", json.loads(man.read_text()))


class InstallSync(unittest.TestCase):
    """Against a fake RPCS3 folder, with a fake bootstrap blob."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = pathlib.Path(self.tmp.name)
        self.rpcs3 = base / "rpcs3"
        build = base / "build"
        blob = build / "loader" / "bootstrap" / "bootstrap-NPUA80966.bin"
        blob.parent.mkdir(parents=True)
        blob.write_bytes(b"\x60\x00\x00\x00" * 4)   # nops; the patch only copies them
        self.game = L.Game("NPUA80966", self.rpcs3, build)
        self.src = base / "src"
        self.out = io.StringIO()

    def tearDown(self):
        self.tmp.cleanup()

    def mod(self, folder, guid, hooks=None, **extra):
        d = self.src / folder
        d.mkdir(parents=True)
        data = {"guid": guid, "version": "1.0.0", **extra}
        if hooks is not None:
            data["hooks"] = hooks
        (d / "mod.json").write_text(json.dumps(data))
        (d / f"{guid}.sprx").write_bytes(b"x")
        return d

    def stubs(self):
        return self.game.patch.read_text().count("# hook stub")

    def test_install_sync_remove(self):
        L.install(self.game, self.mod("a", "a", ["Class_SizeOf"]), self.out)
        self.assertTrue((self.game.mods / "a" / "a.sprx").is_file())
        self.assertEqual(self.stubs(), 1)
        L.install(self.game, self.mod("b", "b", ["Class_SizeOf", "Hero_Get"]), self.out)
        self.assertEqual(self.stubs(), 2)
        L.remove(self.game, "b", self.out)
        self.assertFalse((self.game.mods / "b").exists())
        self.assertEqual(self.stubs(), 1)
        L.remove(self.game, "a", self.out)
        self.assertEqual(self.stubs(), 0)
        self.assertIn('"LunaModLoader bootstrap"', self.game.patch.read_text())

    def test_install_loader(self):
        with self.assertRaisesRegex(L.LunaError, "LunaModLoader.sprx not found"):
            L.install_loader(self.game, self.out)
        self.game.loader.parent.mkdir(parents=True)
        self.game.loader.write_bytes(b"SCE")
        L.install_loader(self.game, self.out)
        self.assertEqual((self.game.usrdir / "LunaModLoader.sprx").read_bytes(), b"SCE")
        self.assertIn('"LunaModLoader bootstrap"', self.game.patch.read_text())

    def test_install_puts_a_missing_loader(self):
        L.install(self.game, self.mod("a", "a"), self.out)   # loader not built: a warning only
        self.assertIn("LunaModLoader.sprx is not installed", self.out.getvalue())
        self.game.loader.parent.mkdir(parents=True)
        self.game.loader.write_bytes(b"SCE")
        L.install(self.game, self.mod("b", "b"), self.out)
        self.assertEqual((self.game.usrdir / "LunaModLoader.sprx").read_bytes(), b"SCE")
        self.game.loader.write_bytes(b"NEW")                 # installed already: left alone
        L.install(self.game, self.mod("c", "c"), self.out)
        self.assertEqual((self.game.usrdir / "LunaModLoader.sprx").read_bytes(), b"SCE")

    def test_rpcs3_from_the_environment(self):
        with unittest.mock.patch.dict(L.os.environ, {"LUNA_RPCS3": str(self.rpcs3)}):
            with self.assertRaisesRegex(L.LunaError, "no dev_hdd0"):
                L.default_rpcs3()
            (self.rpcs3 / "dev_hdd0").mkdir(parents=True)
            self.assertEqual(L.default_rpcs3(), self.rpcs3)
        with unittest.mock.patch.dict(L.os.environ, {"LUNA_RPCS3": "/rpcs3-missing"}):
            with self.assertRaisesRegex(L.LunaError, "no dev_hdd0 there"):
                L.default_rpcs3()

    def test_unknown_and_unnamed_targets_get_no_stub(self):
        L.install(self.game, self.mod("a", "a", ["No_Such_Function"]), self.out)
        self.assertEqual(self.stubs(), 0)
        self.assertIn("'No_Such_Function' is not a function of NPUA80966", self.out.getvalue())

    # Luna::Unsafe targets: unknown functions and code addresses, unsafe mods only.
    SHA1 = "4bd056916d41d060ea784c9bfd6790af56c71ed3"

    def test_unknown_function_needs_an_unsafe_mod(self):
        L.install(self.game, self.mod("a", "a", ["sub_4FB5C"]), self.out)
        self.assertEqual(self.stubs(), 0)
        self.assertIn("'sub_4FB5C' is unknown: only unsafe mods hook unknown functions", self.out.getvalue())
        L.install(self.game, self.mod("u", "u", ["sub_4FB5C"], unsafe=True, eboot_sha1=self.SHA1), self.out)
        self.assertEqual(self.stubs(), 1)
        self.assertIn("sub_4FB5C (unsafe, 0x0004FB5C): u", self.out.getvalue())

    def test_address_targets(self):
        # Level_StartGameplay's code, by address (unsafe) and by name (safe): one stub.
        L.install(self.game, self.mod("u", "u", ["0x0021703C"], unsafe=True, eboot_sha1=self.SHA1), self.out)
        L.install(self.game, self.mod("a", "a", ["Level_StartGameplay"]), self.out)
        self.assertEqual(self.stubs(), 1)
        self.assertIn("Level_StartGameplay: a, u", self.out.getvalue())
        # Not a function start of the symbol file, and no --elf.
        L.install(self.game, self.mod("v", "v", ["0x0021704C"], unsafe=True, eboot_sha1=self.SHA1), self.out)
        self.assertEqual(self.stubs(), 1)
        self.assertIn("'0x0021704C' is not the start of a function of the symbol file", self.out.getvalue())
        # Safe mods never hook by address.
        L.install(self.game, self.mod("s", "s", ["0x00669840"]), self.out)
        self.assertIn("'0x00669840' is a code address: only unsafe mods hook by address", self.out.getvalue())

    def test_unsafe_mod_for_another_eboot_gets_no_stub(self):
        L.install(self.game, self.mod("u", "u", ["sub_4FB5C"], unsafe=True, eboot_sha1="0" * 40), self.out)
        self.assertEqual(self.stubs(), 0)
        self.assertIn("unsafe mod built against another EBOOT", self.out.getvalue())

    def test_same_guid_elsewhere_refused(self):
        L.install(self.game, self.mod("a", "a"), self.out)
        with self.assertRaises(L.LunaError):
            L.install(self.game, self.mod("a2", "a"), self.out)

    def test_reinstall_replaces(self):
        L.install(self.game, self.mod("a", "a"), self.out)
        (self.src / "a" / "old.txt").unlink(missing_ok=True)
        (self.game.mods / "a" / "stale.txt").write_text("x")
        L.install(self.game, self.src / "a", self.out)
        self.assertFalse((self.game.mods / "a" / "stale.txt").exists())

    def test_remove_unknown(self):
        with self.assertRaises(L.LunaError):
            L.remove(self.game, "nope", self.out)

    def test_foreign_patch_file_kept(self):
        self.game.patch.parent.mkdir(parents=True)
        text = 'Version: 1.2\nPPU-ab:\n  "60 FPS":\n    Games: {}\n'
        self.game.patch.write_text(text)
        with self.assertRaises(L.LunaError):
            L.sync(self.game, self.out)
        self.assertEqual(self.game.patch.read_text(), text)

    def test_broken_manifest_warns(self):
        d = self.game.mods / "bad"
        d.mkdir(parents=True)
        (d / "mod.json").write_text("{")
        L.sync(self.game, self.out)
        self.assertIn("bad:", self.out.getvalue())


if __name__ == "__main__":
    unittest.main()
