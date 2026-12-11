# ps3mem: reading game memory from outside RPCS3

`tools/ps3mem/ps3mem.py` reads the memory of the game running in RPCS3 while it
runs: no pause, no breakpoint, no memory viewer. It only reads; game memory is
written only by `loader/hook`.

It works on Linux. It reads the `rpcs3` process the way a debugger does, so it
needs the same user and `kernel.yama.ptrace_scope` = 0
(`cat /proc/sys/kernel/yama/ptrace_scope`; 0 on this machine, also with the
Flatpak RPCS3). It finds the PS3 memory inside the process by itself, by
checking every `first_insn` of the symbol file: if the running game is not
that version, it says so instead of reading the wrong place.

Addresses are PS3 addresses, as in the RPCS3 debugger: hex (`0xF5CE00`), a
symbol name (`Moby_Table`) or a symbol plus an offset (`Moby_Table+0x18`).

| Command | What it shows |
| --- | --- |
| `ps3mem.py info` | Where the PS3 memory is, the current level, how many mobies are live |
| `ps3mem.py read ADDR [LEN]` | Hex dump, 16 bytes per line (default 0x100 bytes) |
| `ps3mem.py dump ADDR LEN -o FILE` | The raw bytes in a file: no header, no format |
| `ps3mem.py find HEX [--align 4]` | Every address holding those bytes (e.g. a vtable: `00C45230`) |
| `ps3mem.py mobies [--class C] [--show]` | Live mobies: index, moby, update object, class (number or name); `--show` adds their fields |
| `ps3mem.py show ADDR` | The fields of the update object at ADDR, by its class, parents first, named from the `.fields` |

Examples:

```
tools/ps3mem/ps3mem.py info
tools/ps3mem/ps3mem.py mobies --class SimplePathFollower --show
tools/ps3mem/ps3mem.py show 0x4a490b80
tools/ps3mem/ps3mem.py dump 0x4a490b80 0x160 -o ~/follower.bin
```

`show` marks fields the game writes itself `(runtime)`, and prints the
`.fields` label in quotes. A class with no `.fields` entry shows only its
number, size and vtable: its fields are not known yet.

A dump is game data: keep it out of the repository (rule 7).
