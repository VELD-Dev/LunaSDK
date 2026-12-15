# fieldslint: lint for ReLunacy's `.fields`

Phase 1. `tools/fieldslint/` reads the `.fields` files of the pinned ReLunacy
submodule (`external/relunacy`, `dev` @ `0165d20`). Those files are the only
source for class fields (rule 9), so headergen (phase 2) must never see a file
the lint rejects.

- `fields.py`: a strict reader with ReLunacy's grammar (`ClassFields.cs`,
  `Parse` and `TypeOf`). ReLunacy itself is lenient: it skips unreadable lines,
  lets a repeated class or field replace the earlier one, and takes any unknown
  word for an enum. The reader accepts the same files but records each of these
  cases. Headergen will reuse it.
- `fieldslint.py`: the rules below and the command line.
- `known-issues.txt`: errors in the pinned files, accepted until they are fixed
  upstream. The `.fields` are never edited here (rule 3).

## Running it

```sh
python3 tools/fieldslint/fieldslint.py \
    --known tools/fieldslint/known-issues.txt \
    external/relunacy/ReLunacy.Engine/Resources/Classes/*.fields
```

| Option | Effect |
| --- | --- |
| `--known FILE` | Errors listed in FILE don't fail the run. An entry that is no longer found fails it (stale list). |
| `--werror` | Warnings fail the run. |
| `-q` | Hide warnings and known issues. |
| `--class-table FILE.fields=TABLE.csv` | Also check FILE against the game's class table (see below). Repeatable, one per game. |
| `--missing-classes` | Print the registered classes each `--class-table` file does not declare, as empty `class 0xN : 0xP` declarations to report to ReLunacy. |
| `--print-known` | Print the errors in the `known-issues.txt` format, to start or refresh the list after a submodule update. |

Exit status: 0 clean, 1 new errors or stale known issues, 2 usage.

CTest runs it as `fieldslint.relunacy`, with the ACIT class table, (plus the unit tests `host.test_fieldslint`).
CI checks out the submodule for this.

After bumping the submodule, run with `--print-known`, check every difference
against the old list, then replace the list.

## Rules

Errors (ReLunacy would read the file wrongly, or the layout cannot be right):

| Rule | Meaning |
| --- | --- |
| `syntax` | A line ReLunacy skips or misreads. |
| `unknown-type` | A type that is neither built in nor a declared enum. |
| `duplicate-class`, `duplicate-enum`, `duplicate-field` | Declared twice. ReLunacy silently keeps or merges one. |
| `self-inheritance`, `cyclic-inheritance` | The parent chain loops. |
| `overlap` | Two fields of a class share bytes. A field inside a `component(size)` is a member of it and is fine. |
| `component-crossing` | A field starts inside a component but ends past it. |
| `parent-overlap` | A field overlaps an inherited field without starting at the same offset. |
| `parent-retype` | A field redeclares an inherited offset with another type. |
| `misaligned` | A 2- or 4-byte field (enums by their size) at an offset that isn't a multiple of its size. Components have no alignment requirement. |
| `class-number` | A field in the first 4 bytes, where the class number is stored. |
| `out-of-size` | A field ends past the class's `size`. |
| `enum-entry` | An enum entry repeated or too large for the enum's size. |
| `bad-default` | A `default` that does not fit the field's type, or isn't an entry of its enum. |

With `--class-table`, against the game's class table:

| Rule | Meaning |
| --- | --- |
| `table-parent` | The class's parent (or lack of one) differs from the game's. |
| `table-unknown` | The class number is not registered in the game. |
| `table-size` | A field ends past the class's instance size. |

`undeclared-parent` warnings then also give the missing parent's own parent
and size from the table.

Warnings:

| Rule | Meaning |
| --- | --- |
| `undeclared-parent` | The parent class is not in the file. The `.fields` only describe the classes ReLunacy has documented, so this is a gap, not a mistake. It is filled from the EBOOT's class table, by the phase 3 skeletons in `decls/` (see the plan, "Classes missing from the `.fields`"). Inherited-field checks stop at the missing parent. |
| `parent-repeat` | A child redeclares an inherited field with the same type (harmless, but redundant). |
| `undocumented-type` | A type missing from the "types:" block of the file header. A file saying "Same syntax as X.fields" is checked against X's header. |
| `possible-bool32` | A `bool` at an offset ending in 3 (`0x…3`, `0x…7`, `0x…B`, `0x…F`) with nothing else in its 4-byte word: probably the low byte of a big-endian `bool32`. |

## Class tables

A class table lists each registered class number with its parent, instance
size and vtable. It is dumped from the EBOOT in Ghidra by
`tools/ghidra/LunaClassTable.java`; the addresses it needs are at the top of the
script. Tables live next to the symbols of their version:

| Game | Table |
| --- | --- |
| A Crack in Time NPUA80966 01.20 | `symbols/acit/NPUA80966-01.20-classes.csv` (1858 classes, verified in RPCS3) |

```sh
python3 tools/fieldslint/fieldslint.py --missing-classes \
    --class-table ACrackInTime.fields=symbols/acit/NPUA80966-01.20-classes.csv \
    external/relunacy/ReLunacy.Engine/Resources/Classes/ACrackInTime.fields
```

At `41abc8d`, 1435 registered ACIT classes were missing from the file. Phase 3
turns them into skeletons in `decls/`.

## Lint base: the fixed files

`tools/fieldslint/fixes/relunacy-0165d20.patch` holds every proposed fix as one
patch against the pinned files. It is the text to upstream. The tests
(`FixedRelunacy` in `tests/host/test_fieldslint.py`) copy `Resources/Classes`
to a temporary directory and apply the patch with `git apply`. They then
require three things: no error in any file, none of the known issues left, and
complete ACIT parent chains.

The submodule itself stays untouched (rule 3), and headergen keeps reading the
pinned files. When a fix lands upstream and the submodule is bumped, remove it
from the patch and from `known-issues.txt` together.

How sure each fix is:

| Fix | Source |
| --- | --- |
| QfB: second `class 0x66 MobyBaseUpdate : 0x66` removed | The first declaration (line 6) has no parent and the same name. |
| ToD: `: 0x66` removed from `MobyBaseUpdate` | A class cannot be its own parent. ACIT's table also gives `0x66` no parent. |
| FoM: `0x224` `size 0x3C` → `0x40` | **Unverified.** Only the sibling `0x223` (`size 0x40`, field at `0x3C`) suggests it. Check in the FoM EBOOT before upstreaming. |

## Known issues at `0165d20` and proposed upstream fixes

These are proposals for ReLunacy. Each must be checked against the game
before it is applied.

The ACIT issues (parent retypes, the misaligned field, undeclared parents,
table parents) were worked out from the EBOOT and fixed upstream; the
submodule has carried those fixes since `0165d20`, so ACIT has no lint error.

| File | Issue | Proposed fix |
| --- | --- | --- |
| ToolsOfDestruction, QuestForBooty | `class 0x66 MobyBaseUpdate : 0x66` inherits from itself | Remove `: 0x66`. |
| QuestForBooty | `0x66` declared twice (lines 6 and 328) | Keep one declaration. |
| RFallOfMan | `0x224 ScriptElem_TN_BaseNugget` has `size 0x3C` but a field `[0x3C, NuggetOp]` | Probably `size 0x40`, like its sibling `0x223`. |

These issues were described differently in the plan. Here is how they compare:

- The plan's "24 overlaps within a single class" are fields inside a `component(...)`, such as `NPCBase` at `0x910`. They are members of the component, so they are not reported. Only a field crossing the component's edge would be.
- The plan counted 5 conflicts with the parent class. `41abc8d` had 4: 3 changed the type (`parent-retype`, errors, fixed upstream since), and 1 repeats it (`0x35E` at `0xC`, a `parent-repeat` warning, still there).
- The `undocumented-type` warnings in Fall of Man (`mobyclass`, `ptr Element`, `ptr Variable`, `ptr Script`, `ptr String`) and the Tools of Destruction `possible-bool32` warnings are reported as warnings, not listed as known errors.
- The plan's undeclared parents in A Crack in Time (`0x149` of `0x14A`, `0x274` of `0x3C0` and `0x4DB`, `0x44B` of `0x44C`, `0x522` of `0x4E0`, `0x66C` of `0x671` and `0x67B`) were `undeclared-parent` warnings until `0165d20`, which declares the five classes upstream (their placeholder entries were removed from `decls/acit/types.yaml`).
