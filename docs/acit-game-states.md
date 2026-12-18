# ACIT: game states, menu screens, movies and clock modes

How A Crack in Time (NPUA80966 01.20) runs its frame, from Ghidra RE round 2
(static analysis, 2026-12-17). The declarations are in `decls/acit/` as
`named`; [procedures/acit-re-round2.md](procedures/acit-re-round2.md) checks
them in RPCS3. The SDK helpers are in [sdk.md](sdk.md#game-states).
Addresses are the 01.20 ones (Ghidra labels in brackets).

## Main loop

`main` (0x4E158C) calls `Game_Run` (0x4E14B4), whose loop is, once per
frame: `cellSysutilCheckCallback`, then `GameStates_Update(&GameStates, true)`.
Everything else (input, clocks, the world, rendering) runs inside the
modules of the current state. `LUNA_ON_FRAME` is a postfix of that call.

## The state stack

`GameStates` (0xF70DE0, type `GameStateStack`) holds 14 state definitions
(`GameStateDef`, 0x3C bytes each, at 0xDE197C [`GameStates_Defs`,
`GameStateDef_<id>`]). A definition is an id and a list of up to 14
**modules**, bottom first. Modules are shared: Gameplay is 7 modules, and
Menu is the same 7 plus the menu module. Changing state stops only the
modules above the shared part and starts the new ones, one step per frame,
so the level stays loaded under the pause menu.

| Field | Offset | Meaning |
| --- | --- | --- |
| `time` | +0x00 | seconds since the last request (adds `Game_Clocks.frame.dt` each frame) |
| `defCount` | +0x04 | 14 |
| `defs` | +0x08 | the definitions |
| `moduleIndex` | +0x0C | module being started or stopped (from 1) |
| `requested` | +0x10 | state asked for, not yet taken |
| `unwindTarget` | +0x14 | state down to which modules are stopped |
| `current` | +0x18 | the current state |

`Game_Clocks` follows at +0x20, which is why `GameStates_Update`'s step at
`+0x64` is `Game_Clocks.frame.dt` (0xF70E44).

**Requests.** `GameStates_Request(&GameStates, id)` (0x669EAC) records the
request; `GameStates_Update` carries it out over the next frames. Every
state change of the game goes through it (29 call sites, all with a
constant id), so a prefix sees them all.

### States

| Id | `GameState` | Modules (on top of the shared ones) | Requested by |
| --- | --- | --- | --- |
| 0 | `Boot` | 0xEB3D30 only | engine init (0x329E18) |
| 1 | `Gameplay` | base, level 0xEB3A80 [`GameModule_Level`], gameplay 0xEB3BF0 [`GameModule_Gameplay`] | `Game_RequestGameplay`, `Game_LoadLevel`, end of state 2, others |
| 2 | `State2` | gameplay + 0xEB4270 [`GameModule_State2`]: runs the gameplay frame, then back to 1 or 5 | 0x4CD88, from a request queue at 0xDF0290 |
| 3 | `Movie` | gameplay + movie 0xEB3AE0 [`GameModule_Movie`] | `Game_PlayMovie` |
| 4 | `State4` | gameplay + 0xEB4258 [`GameModule_State4`]: partial world update, no gameplay frame | 0x2EB540, same queue as 2 |
| 5 | `Menu` | gameplay + menu 0xEB42A0 [`GameModule_Menu`]: the world is frozen | the pause (Start, or no controller for 18 frames), Lua menu natives, vendors, `Movie_Finish` |
| 6 | `State6` | gameplay + 0xEB42E8 [`GameModule_State6`]: partial update and render | no constant request found |
| 7 | `State7` | gameplay + 0xEB4B00 [`GameModule_State7`]: every player in player-system 0x1C, a HUD element hidden | hero code 0x17DECC (via 0x329D88) when the hero is inside the volume of 0xE899A0 |
| 8 | `State8` | base: 0xEB3D30, 0xEB3D48, 0xEB3DF8 | unwind target of `Game_LoadLevel` and `Game_GoToFrontEnd` |
| 9 | `State9` | base + 0xEB3EC0 | – |
| 10 | `State10` | base + 0xEB3EC0, 0xEB4210 | – |
| 11 | `BootMovie` | 0xEB3D30, 0xEB3D48, boot movie 0xEB3C20 [`GameModule_BootMovie`] | 0x329DC0 |
| 12 | `FrontEnd` | base, 0xEB3EC0, 0xEB4210, level 0xEB3A80, front end 0xEB4300 | `Game_RequestInitialState`, `Game_GoToFrontEnd` |
| 13 | `FrontEndMovie` | base + movie 0xEB3AE0 | `Game_PlayMovie` from state 12 |

`Game_GetCurrentState` returns 0xFFFF (`GameState::None`) before the first
state. States 2, 4, 6 and 7 are not understood yet: they keep their numbers.

### Modules

A module is an object with a vtable and a step number (+4). Its vtable:
+0x8 Enter, +0xC EnterPoll, +0x10 Start, +0x14 Exit, +0x18 ExitPoll,
+0x1C ExitDone, +0x24 Update. `GameModule_Step` (0x66958C) moves a module
through steps 1 to 7 (1 idle, 4 running); the Update of a running module is
where each state's frame happens (`GameplayModule_Update` 0x3335CC for
gameplay). The 15 module objects are built by 0x329F28.

## In-game menu screens

State 5 shows the screen in `GameMenu_Screen` (0xEE7618), set by
`GameMenu_SetScreen` (0x4A74CC) right before the request:

| Value | `GameMenuScreen` | Opened by |
| --- | --- | --- |
| 0x0 | `Pause` | Start in gameplay, or a lost controller |
| 0x4 | `ArenaMenu` | Lua `show_arena_menu` |
| 0x5 | `ProcGenMenu` | Lua ProcGen `show_menu` |
| 0x6 | – | `Blaster_game_668_v8` |
| 0x7 | `SelectButton` | Select in gameplay (screen not identified) |
| 0x8 | `Credits` | Lua `roll_credits` |
| 0x9 | `Replay` | Lua `replay_screen` |
| 0xA | – | 0x466000, 0x466454 (callers include Lua `testupg`) |
| 0xB | `Upgrades` | Lua `show_upgrade_screen` |
| 0xC | – | 0x451358 |
| 0xD | – | `Gcc_clankbooth_836_Update` |
| 0xE | `ControlConfig` | Lua `show_control_config` |
| 0xF | `DifficultySelect` | Lua `show_difficulty_select` |
| 0x10 | `InfoScreen` | Lua `show_info_screen` |

## Movies

`Game_PlayMovie(movie)` (0x32A148) stores the movie number for the movie
module and requests state 3 (13 from the front end). The module's start,
`Movie_Start` (0x2AB9A8), sets the clock mode to `Stopped`. `Movie_Finish`
(0x2AA580) leaves: to the front end after a boot or front-end movie, else
back to gameplay, or to a menu screen if the movie came from one.

## Clock modes

`Game_Clocks.mode` (`GameClockMode`) decides how `GameClocks_Tick` advances
the game clocks (`GameClocks_GameStep` 0x66A320 is a copy of the same logic,
reached only through its descriptor):

| Value | `GameClockMode` | Game step | Set by |
| --- | --- | --- | --- |
| 0 | `Running` | the frame step, clamped to [`minDt`, `maxDt`] | `GameClocks_ResetMode` (0x66A2DC) |
| 1 | `FrameStep` | 0, except while pad slot 0 holds R3, and for one frame when L3 is pressed | nothing in the game: a debug mode left in the code |
| 2 | `Stopped` | 0 | `Movie_Start` |
| 4 | `SlowDown` | step × (1 − 0.6667 × `slowDown`) | not found |

The pause menu does not use a clock mode: state 5 simply does not run the
gameplay module. The Lua time scale (`set_time_scale`) and the class
`TimeScaleController` (0x336) change the game clock's own scale instead.

## Frame-rate cap

Two limits keep the game at 60 fps (static analysis 2026-12-17/18):

- **The frame pacing.** At the end of its update every game module calls
  0x52C0E0, which paces the frame in one of two ways, by the display sync
  mode (0xF6CB84, set with `cellGcmSetFlipMode` by 0x661750):
  - **Sync mode 0** (HSYNC flip, no vsync): `FrameLimiter_Wait` (0x5C4D00)
    busy-waits until a deadline (0xF4E198), then moves it forward by one
    display period (`Display_FramePeriod`, 0xF4DEE0). The display setup
    (0x5C5458) sets that period to 0.016683 s at 59.94 Hz (constant
    0xCA2370), 0.02 s at 50 Hz, or 1/60 s (0xCA2380). Movies use this mode
    but wait 0.0333668 / period periods, a fixed 1/29.97 s whatever the
    period.
  - **Other modes** (VSYNC flip): the game waits until 0.9 × `minDt`
    (0.015 s in a level) has passed since the last frame, and the vsync does
    the rest. **A level runs in mode 2** (the level module's Enter, 0x32AB34,
    sets it and its Exit restores the old one), so in play the cap is the
    display's refresh and `Display_FramePeriod` is not used. The boot mode
    comes from the engine's init settings (not read).
- **The step floor.** `GameClocks_Tick` clamps the frame step to
  [`minDt`, `maxDt`]. `minDt` is 1/75 s at boot (constant 0xCA3FE0, read by
  `GameClocks_Init` and `GameClocks_ResetMode`); every level load sets it
  to 1/60 s (constant 0xC9420C) and `maxDt` to 0.08 s (0xC94214), in
  `Level_LoadStateMachine` at 0x32B020. Above 60 fps each frame would
  still count as 1/60 s, so the game would run fast.

So in a level `minDt` is both the step floor and the software wait. RPCS3's `patch.yml` "Unlock FPS" for this EBOOT (PPU hash
`139ccf98…`, by illusion) writes 0.001 to exactly these three constants:
0xCA2370 ("Max FPS": the limiter's period) and 0xCA3FE0 / 0xC9420C ("Min
gamespeed": the two `minDt` floors). The same patch for another release of
the game uses other addresses (0xCA2448, 0xCA40B8, 0xC942FC).

Every one of these values is in the ELF's read-write segment, and each
constant has a single reader, so changing one has no other effect. They are
declared in `decls/acit/globals.yaml` (`named`):

| Global | Address | Value | Read by |
| --- | --- | --- | --- |
| `Display_FramePeriod` | 0xF4DEE0 | 0.016683 | `FrameLimiter_Wait` (sync mode 0 only), 0x5CAB74 (a second limiter copy), `Render_BuildFrame` (a time ratio), 0x52C0E0 (movies: 0.0333668 / period) |
| `Display_Period5994Hz` | 0xCA2370 | 0.016683 | display setup |
| `Display_Period50Hz` | 0xCA2378 | 0.02 | display setup |
| `Display_PeriodDefault` | 0xCA2380 | 1/60 | display setup |
| `GameClocks_BootMinDt` | 0xCA3FE0 | 1/75 | `GameClocks_Init`, `GameClocks_ResetMode` (only if `minDt` <= 0) |
| `GameClocks_BootMaxDt` | 0xCA3FD8 | 0.08 | `GameClocks_Init`, `GameClocks_ResetMode` (only if `maxDt` <= 0) |
| `GameClocks_LevelMinDt` | 0xC9420C | 1/60 | level loader (0x32B020) |
| `GameClocks_LevelMaxDt` | 0xC94214 | 0.08 | level loader (0x32B01C) |

The SDK's `Game::SetFramePeriod`, `SetFrameStepLimits` and `SetMaxFrameRate`
write the live value and these constants together
([sdk.md](sdk.md#frame-rate)).

## Other names from round 2

- Input: `Pad_Shutdown`, `Pad_UpdateBoth`, `Rumble_*` (2 ports × 32 effect
  slots; `Rumble_Play` returns slot<<24 | port<<16 | counter),
  `DemoInput_*` (records or replays pad slot 0 to
  `/app_home/temp/input_level%d_%s.dat`), keyboard and mouse init/shutdown,
  and the sys_io imports named by NID.
- Main loop: `Game_RequestInitialState`, `GameStates_UnwindTo`,
  `GameStates_Init`, `GameStates_RunUntilSettled` (startup),
  `Game_LoadLevel` (0x32A1B4; mods should use `Lua::set_level`, which adds
  the game's per-planet logic).

These are in Ghidra only (plate comments), not in `decls/`.

## Open questions

- What states 2, 4, 6 and 7 are, and what Select's screen (7) shows.
- Who writes clock mode 4 and `slowDown`.
