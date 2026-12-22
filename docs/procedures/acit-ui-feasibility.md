# ACIT: UI feasibility (a new screen, localized)

What this checks: whether a mod can add its own screen (a Scaleform movie) to ACIT and
show localized text in it, before any loader code is written. It uses only
the RPCS3 debugger and memory viewer (no test mod). Every address comes from
static analysis in Ghidra (2026-12-22, names saved in the shared project);
nothing is in `decls/` yet. Reference: the UI patch contract agreed with the
ReLunacy UI editor session (mod.json `"ui"` block, `Luna.*` FSCommands,
`luna_addMod`).

Setup: NPUA80966 01.20, PPU decoder **Interpreter** (breakpoints), the
memory viewer for "read X" (32-bit big-endian words; strings as ASCII).
Arguments: argument *i* is in **r(3+i)**; a return value is in **r3**.
Write down every value you read. Remove each breakpoint before the next step.

Background: ACIT's UI is Scaleform GFx 2.x (Flash) movies. The game names them by **screen**
("MainMenu", "PauseMenu", "LoadSaveIcon"...); a runtime table maps each
screen to a movie **file name**; GFx opens files through the game's
**file opener** (`UIFileOpener_OpenFile`), which passes the name to the
game's file system unchanged.

## 1. File names the UI opens

1. Breakpoint on **`0x68E730`** (`UIFileOpener_OpenFile`), then boot the
   game to the main menu.
2. At every hit: expected **r3 = `0x00FA58E0`** (the opener object). **r4**
   points to the file name: read the string at r4 and write it down. Resume.
   Expect the font libraries (`gfxfontlib…`), the main menu and the load
   icon. Note the exact spelling: path prefix or not, `.swf` or `.gfx`,
   case.
3. Keep the breakpoint, load a save, press **Start** (pause menu): write
   down the new name(s).

If it matches: the opener and its vtable slot (`0xC53618` slot 2, word at
**`0xC53620`** = `0x00D19430`, check it in the memory viewer) are confirmed,
and step 1's strings tell the loader what to match for overrides.

## 2. Screen table (screen name → movie file)

In the main menu (no breakpoint):

1. Read the word at **`0xFADED0`** → **P**. Read the word at **P** → **B**
   (first entry). Read the word at **B − 4** → **N** (entry count).
2. Entries are 0x14 bytes: entry *i* starts at **B + i × 0x14**; its word
   **+0** points to the screen name, **+4** to the movie file name. Read the
   two strings of the first 10 entries, and find the entries for
   **MainMenu**, **PauseMenu** and **LoadSaveIcon**. Also write down the
   other three words (+8, +0xC, +0x10) of the MainMenu entry.

Expected: N is a few dozen; MainMenu's file name is one of the names from
step 1. This decides how the loader resolves `"inject": [{ "movie":
"MainMenu" }]` and whether a new screen ("LunaMods") can be added by
giving the game a longer copy of the table.

## 3. Can the game open a file under /dev_hdd0?

Every mod movie is loaded from the mod folder, so this is the critical test.

1. Put a copy of a retail movie in the game folder: copy
   `/var/home/veld/RiderProjects/ReLunacy/dev/tools/scaleform/out/loadicon.swf`
   (12,647 bytes, sha1 `a1303870c9aad9d3483759f5a092800ccc4192ba`, the
   retail `scaleform/loadicon.swf`) to
   **`/dev_hdd0/game/NPUA80966/USRDIR/luna_test.swf`**, and copy its image
   `loadicon_i1.tga` (same source folder) next to it, unrenamed; without it
   the icon is blank even if the movie loads.
2. In the memory viewer, write the ASCII string
   `/dev_hdd0/game/NPUA80966/USRDIR/luna_test.swf` followed by a **0 byte**
   at **`0xFAD328`**. (That is the 200th tween-name buffer, 128 bytes, only
   used when 200 UI tweens run at once; free in practice.)
3. Breakpoint on **`0x68E730`**. Trigger the load icon (save the game, or
   go back to the main menu). At the hit whose r4 string is the load-icon
   name from step 1, set **r4 = `0x00FAD328`**, remove the breakpoint,
   resume.
4. Expected (success): the save icon still shows (blank image = the
   movie loaded but `loadicon_i1.tga` was not found next to it: note it), and RPCS3.log shows
   `luna_test.swf` being opened without an error. Failure: no icon, and a
   file-system error in the log; copy the log lines.
5. Variant if step 4 fails: repeat with the relative name
   `luna_test.swf` and with `/app_home/luna_test.swf`, and write down which
   ones work.

If it works, mods can ship their own `.swf` files and the loader only has
to rewrite the name in the opener hook. If none works, the loader has to
serve the file itself (more work, still possible).

## 4. Localized text

1. Read the word at **`0xD3FA30`** (`Language_Current`) → **L**. Write it
   down with the system language set in RPCS3 (Configuration → System →
   Language). Expected for English (US): **1**. Change the language to
   French, restart the game, read it again (expected **2**).
2. Breakpoint on **`0x68FB8C`** (`UI_HandleFSCommand`) in the main menu,
   then move between menu entries. At each hit read the strings at **r4**
   (command) and **r5** (arguments). Write down a few hits whose command is
   **`Localize`** or **`Localize2`**, with their arguments. Expected
   arguments: `<number>:<variable path>` for Localize and
   `<key>:<variable path>` for Localize2.
3. Read the word at **`0xFBA734`** (the function that turns a Localize2 key
   into a string id) and write it down.

If it matches: a mod movie can request its strings with
`fscommand("Localize2", "luna.<guid>.<key>:<variable>")`. The loader answers
keys that start with `luna.` from the mod's own string files in language L
(falling back to English) and leaves every other key to the game.

## 5. The FSCommand hook point

1. In the memory viewer, read the word at **`0xC53608`**. Expected:
   **`0x00D19570`** (the descriptor of `UIFSCommandHandler_Callback`).
2. Breakpoint on **`0x690C14`** (`UIFSCommandHandler_Callback`); move in the
   main menu. Expected: hits with r5 = the same command strings as step 4.2
   (r4 = the movie).

If it matches: the loader can catch `Luna.*` and `Localize2` commands by
replacing the word at `0xC53608` (a table hook, no RPCS3 code patch).

## Not covered here

- **Glyphs:** mod text renders only with the characters of the language's
  font library (`gfxfontlib_Latin`, `_Japanese`, `_Korean`, `_Chinese` and
  `*Lite`). That gets checked with the first real mod movie.
- **Icons** (`img://`): registering a texture needs more RE; the Mods screen
  uses a placeholder for now.
- **Mod configuration** from the Mods screen: later, after this works.
