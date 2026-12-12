# Ghidra ↔ `decls/` sync

The Ghidra project is where reverse engineering happens; `decls/` and
`symbols/` are what the SDK is generated from. Two scripts and one host tool
keep them in step. Names are the same on both sides.

| Tool | Direction | What it does |
| --- | --- | --- |
| `tools/ghidra/LunaExport.java` | Ghidra → JSON | Exports the functions and globals marked for LunaSDK |
| `tools/symbols/lunasync.py merge` | JSON → repository | Adds what the repository lacks to `decls/<game>/` and the symbol file |
| `tools/symbols/lunasync.py plan` | repository → JSON | Lists every named or verified declaration with its address |
| `tools/ghidra/LunaImport.java` | JSON → Ghidra | Applies those names, comments and marks |
| `tools/symbols/lunasym.py` | EBOOT ↔ symbol file | Checks addresses, writes byte signatures ([decls-format.md](decls-format.md)) |

The JSON files contain addresses and names only. Keep them outside the
repository, somewhere Ghidra can read (the examples use `~/Ghidra-PS3/lunasync/`).

## Marking something in Ghidra

- **Function:** add the function tag `LUNA`.
- **Global:** put a label on it (its name) and a bookmark of category `LUNA`.
- **Plate comment** (both): the first paragraphs are the doc, then a
  paragraph `Evidence: ...` saying how you know. Optional: `Hookable: no`.
  A paragraph `Status: ...` is ignored (the import writes one for you to see).

Naming:

- A function in a namespace that is a class of the `.fields` (`Hero::Jump`)
  becomes a function of that class. Its first parameter (`this`) becomes
  `self` and must be a pointer.
- A function in any other namespace `N` becomes `N_Name`.
- Types are translated from Ghidra's names: `uint` → `u32`, `float`, `Level`
  (any `.fields` enum or `decls` type), `Hero *` → `HeroSettings*`, a pointer
  to a type the SDK does not know → `void*`.
  Ghidra's `undefined`, `long` and `ulong` have no equivalent: set a real type
  in Ghidra first.

## Ghidra → repository

1. In Ghidra, run `LunaExport.java` with the output path as argument
   (Script Manager, or headless `-postScript LunaExport.java <file>`).
2. Run:
   ```
   tools/symbols/lunasync.py merge --game acit --symbols symbols/acit/NPUA80966-01.20.yaml ~/Ghidra-PS3/lunasync/export.json
   ```
   Each line of the output is `added`, `skipped` (with the reason: fix it in
   Ghidra and export again) or `conflict` (Ghidra and the symbol file disagree
   on an address: find out which is right, the tool changes nothing).
   New declarations get status `named`; existing ones are never modified.
3. Run `tools/declslint/declslint.py`, `tools/headergen/headergen.py`, and
   `tools/symbols/lunasym.py sign --elf <EBOOT.elf> <symbol file>` for the
   signatures. Review the diff and commit.

## Repository → Ghidra

1. Run:
   ```
   tools/symbols/lunasync.py plan --game acit --symbols symbols/acit/NPUA80966-01.20.yaml -o ~/Ghidra-PS3/lunasync/plan.json
   ```
2. In Ghidra, run `LunaImport.java` with that path. It renames the functions
   (creating class namespaces), labels the globals, writes the plate comments
   and adds the `LUNA` marks. Unknown (`sub_`) declarations are left out.
   It also labels the vtable of every class of the class table
   (`Ratchet::vtable`, `Class_0x1FD::vtable`), with its slot count, and puts
   a plate comment on every vtable slot function declared in `decls/`
   (slot, classes, `sub_` name). When `decls/` names the slot
   (`types.yaml` vtables `names`: slot 6 of MobyBaseUpdate is `Update`),
   the function is named `<Class>::<Name>`. These renames only touch
   functions that still have Ghidra's default name, comments are only
   written where none exists, and no `LUNA` tag is added: the declarations
   are `unknown`.

Exporting right after an import gives back the same entries: the merge then
reports nothing added and no conflict. This was checked on ACIT 01.20
on 2026-12-11.
