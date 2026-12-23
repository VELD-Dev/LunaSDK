"""sdk/cmake/LunaUi.cmake: the UI folder of luna_add_mod, run as cmake scripts."""
import json
import pathlib
import shutil
import subprocess
import tempfile
import unittest

LUNA_UI = pathlib.Path(__file__).resolve().parents[2] / "sdk/cmake/LunaUi.cmake"


@unittest.skipUnless(shutil.which("cmake"), "cmake not found")
class LunaUi(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = pathlib.Path(tmp.name)
        self.src = self.dir / "export"
        self.ui = {"version": 1, "inject": [{"screen": "MainMenu", "movie": "ui/a.swf"}],
                   "override": {"/scaleform/x.swf": "ui/sub/x.swf"}, "lang": "ui/lang"}
        for name in ("ui/a.swf", "ui/a.swf.2026-12-22.bak", "ui/sub/x.swf", "ui/sub/x.tga", "ui/lang/en.json"):
            (self.src / name).parent.mkdir(parents=True, exist_ok=True)
            (self.src / name).write_text(name)
        self.write()

    def write(self, guid="me.mod"):
        (self.src / "mod.json").write_text(json.dumps({"guid": guid, "ui": self.ui} if self.ui else {"guid": guid}))

    def read(self):
        script = self.dir / "read.cmake"
        script.write_text(f'cmake_policy(VERSION 3.22)\ninclude("{LUNA_UI}")\n'
                          f'luna_read_ui(ui "{self.src}" me.mod)\nfile(WRITE "{self.dir}/out.json" "${{ui}}")\n')
        r = subprocess.run(["cmake", "-P", script], capture_output=True, text=True)
        return r.returncode, " ".join(r.stderr.split())

    def assertRefused(self, *words):
        code, error = self.read()
        self.assertNotEqual(code, 0)
        for w in words:
            self.assertIn(w, error)

    def test_the_ui_block_is_read(self):
        self.assertEqual(self.read(), (0, ""))
        self.assertEqual(json.loads((self.dir / "out.json").read_text()), self.ui)

    def test_another_guid_is_refused(self):
        self.write(guid="me.other")
        self.assertRefused("me.other", "me.mod")

    def test_a_missing_file_or_block_is_refused(self):
        (self.src / "ui/sub/x.swf").unlink()
        self.assertRefused("ui/sub/x.swf")
        self.ui = None
        self.write()
        self.assertRefused('no "ui" block')
        (self.src / "mod.json").unlink()
        self.assertRefused("does not exist")

    def test_a_path_outside_ui_is_refused(self):
        self.ui["inject"][0]["movie"] = "a.swf"
        self.write()
        self.assertRefused("'a.swf' is not in ui/")

    def test_copy_keeps_folders_and_drops_backups_and_old_files(self):
        to = self.dir / "staged"
        (to / "ui").mkdir(parents=True)
        (to / "ui/old.swf").write_text("old")
        (to / "mod.json").write_text("kept")
        subprocess.run(["cmake", f"-DUI_FROM={self.src}", f"-DUI_TO={to}", "-P", LUNA_UI], check=True)
        files = sorted(p.relative_to(to).as_posix() for p in to.rglob("*") if p.is_file())
        self.assertEqual(files, ["mod.json", "ui/a.swf", "ui/lang/en.json", "ui/sub/x.swf", "ui/sub/x.tga"])


if __name__ == "__main__":
    unittest.main()
