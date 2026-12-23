"""ppu.sdk_smoke_ui: the staged mod has the exported "ui" block and ui/ tree,
no backup, and everything else from luna_add_mod."""
import json
import pathlib
import sys

mod = pathlib.Path(sys.argv[1])
m = json.loads((mod / "mod.json").read_text())
assert m["ui"] == {"version": 1, "inject": [{"screen": "MainMenu", "movie": "ui/smoke.swf"}], "lang": "ui/lang"}, m
assert (m["name"], m["version"], m["module"]) == ("sdk.smoke_ui", "1.0.0", "sdk.smoke_ui.sprx"), m
assert m.get("hooks", []) == ["GameStates_Update"], m      # LUNA_ON_FRAME; a UI command needs no stub
files = sorted(p.relative_to(mod).as_posix() for p in mod.rglob("*") if p.is_file())
assert files == ["mod.json", "sdk.smoke_ui.sprx", "ui/lang/en.json", "ui/smoke.swf"], files
