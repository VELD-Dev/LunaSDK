#!/usr/bin/env python3
"""Read the memory of a game running in RPCS3, from outside the emulator.

Usage: ps3mem.py [--pid PID] [--game GAME] [--symbols FILE] COMMAND ...

  info                        where the PS3 memory is, current level, mobies
  read ADDR [LEN]             hex dump (default 0x100 bytes)
  dump ADDR LEN -o FILE       raw bytes to a file (no format, no header)
  find HEX [--from A] [--to B] [--align N] [--limit N]
                              addresses where the bytes are (e.g. "00C45230")
  mobies [--class C] [--show] live mobies: index, moby, update object, class;
                              C = class number or name; --show adds the fields
  show ADDR                   fields of the update object at ADDR, by its class
                              number (+4), parents first, from the .fields

ADDR is a PS3 address: hex (0xF5CE00), a symbol of the symbol file
(Moby_Table), or SYMBOL+OFFSET (Moby_Table+0x18).

Linux only. It reads /proc/<pid>/mem of the rpcs3 process, which needs the
same user and kernel.yama.ptrace_scope = 0 (or root). It never writes: game
memory is written only by loader/hook (rule 4). The PS3 address space is found
by matching every `first_insn` of the symbol file, which also proves the
running game is that version. Exit status: 0 ok, 1 error, 2 usage.
"""

from __future__ import annotations

import argparse
import os
import re
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "tools", "headergen"))

GUEST_SPAN = 0x1_0000_0000       # the PS3 address space is 32-bit
MOBY_TABLE_LAST = 0x18
MOBY_SIZE = 0x180
MOBY_OBJECT, MOBY_HANDLE = 0x40, 0x44
OBJECT_CLASS = 4


class Ps3MemError(Exception):
    pass


# ---------------------------------------------------------------- memory


class Memory:
    """PS3 memory: read(address, size) -> bytes. Subclasses supply _read and regions."""

    def read(self, address: int, size: int) -> bytes:
        if address < 0 or address + size > GUEST_SPAN:
            raise Ps3MemError(f"{address:#x}+{size:#x} is outside the 32-bit PS3 address space")
        data = self._read(address, size)
        if data is None or len(data) != size:
            raise Ps3MemError(f"{address:#x}+{size:#x} is not readable (not mapped by the game)")
        return data

    def _read(self, address: int, size: int) -> bytes | None:
        raise NotImplementedError

    def regions(self) -> list[tuple[int, int]]:
        """Readable PS3 ranges [start, end)."""
        raise NotImplementedError

    def u32(self, address: int) -> int:
        return struct.unpack(">I", self.read(address, 4))[0]

    def s32(self, address: int) -> int:
        return struct.unpack(">i", self.read(address, 4))[0]


class BytesMemory(Memory):
    """Memory backed by byte strings (tests, dumps)."""

    def __init__(self, chunks: dict[int, bytes]):
        self.chunks = chunks

    def _read(self, address: int, size: int) -> bytes | None:
        for start, data in self.chunks.items():
            if start <= address and address + size <= start + len(data):
                return data[address - start:address - start + size]
        return None

    def regions(self) -> list[tuple[int, int]]:
        return sorted((s, s + len(d)) for s, d in self.chunks.items())


def parse_maps(text: str) -> list[tuple[int, int, str]]:
    """(start, end, perms) of each line of /proc/<pid>/maps."""
    out = []
    for line in text.splitlines():
        m = re.match(r"([0-9a-f]+)-([0-9a-f]+) (\S+)", line)
        if m:
            out.append((int(m.group(1), 16), int(m.group(2), 16), m.group(3)))
    return out


def base_candidates(maps: list[tuple[int, int, str]]) -> list[int]:
    """4 GiB-aligned host addresses whose first 4 GiB contain a readable mapping."""
    bases = set()
    for start, end, perms in maps:
        if "r" not in perms:
            continue
        for b in range(start & ~(GUEST_SPAN - 1), end, GUEST_SPAN):
            if b and max(start, b) < min(end, b + GUEST_SPAN):
                bases.add(b)
    return sorted(bases)


def find_base(read_host, candidates: list[int], checks: list[tuple[int, int]]) -> int | None:
    """First candidate base where every (PS3 address, expected word) matches."""
    for base in candidates:
        ok = True
        for address, word in checks:
            data = read_host(base + address, 4)
            if data is None or len(data) != 4 or struct.unpack(">I", data)[0] != word:
                ok = False
                break
        if ok:
            return base
    return None


class ProcessMemory(Memory):
    """The PS3 memory of a running RPCS3 process, read through /proc."""

    def __init__(self, pid: int, checks: list[tuple[int, int]]):
        self.pid = pid
        try:
            self.fh = open(f"/proc/{pid}/mem", "rb", buffering=0)
            with open(f"/proc/{pid}/maps", encoding="utf-8") as fh:
                self.maps = parse_maps(fh.read())
        except PermissionError:
            raise Ps3MemError(f"cannot read process {pid}: run as the same user, with "
                              "kernel.yama.ptrace_scope = 0 (cat /proc/sys/kernel/yama/ptrace_scope)")
        except FileNotFoundError:
            raise Ps3MemError(f"no process {pid}")
        if not checks:
            raise Ps3MemError("the symbol file has no first_insn to recognise the game by")
        base = find_base(self._read_host, base_candidates(self.maps), checks)
        if base is None:
            raise Ps3MemError(f"process {pid}: no PS3 memory holds this game version "
                              "(is the game running, and is it the version of the symbol file?)")
        self.base = base

    def _read_host(self, address: int, size: int) -> bytes | None:
        try:
            return os.pread(self.fh.fileno(), size, address)
        except OSError:
            return None

    def _read(self, address: int, size: int) -> bytes | None:
        return self._read_host(self.base + address, size)

    def regions(self) -> list[tuple[int, int]]:
        out = []
        for start, end, perms in self.maps:
            s, e = max(start, self.base), min(end, self.base + GUEST_SPAN)
            if "r" in perms and s < e:
                out.append((s - self.base, e - self.base))
        return out


def rpcs3_pid() -> int:
    pids = []
    for entry in os.listdir("/proc"):
        if entry.isdigit():
            try:
                with open(f"/proc/{entry}/comm", encoding="utf-8") as fh:
                    if fh.read().strip() == "rpcs3":
                        pids.append(int(entry))
            except OSError:
                pass
    if not pids:
        raise Ps3MemError("RPCS3 is not running (no process named rpcs3)")
    if len(pids) > 1:
        raise Ps3MemError(f"several rpcs3 processes ({', '.join(map(str, pids))}): pass --pid")
    return pids[0]


# ---------------------------------------------------------------- game data


class Game:
    """Names for addresses and classes: the symbol file, the class table and
    the .fields layouts (any of them may be empty)."""

    def __init__(self, symbols: dict, table: dict[int, tuple[int, int, int]],
                 layouts: dict | None = None, enums: dict[str, dict[int, str]] | None = None):
        self.symbols = {}
        for e in symbols.get("symbols") or []:
            a = e.get("address", e.get("code"))
            if a is not None:
                self.symbols[e["name"]] = a
        self.checks = [(e["code"], e["first_insn"]) for e in symbols.get("symbols") or []
                       if e.get("kind") == "function" and "first_insn" in e]
        self.table = table
        self.layouts = layouts or {}
        self.enums = enums or {}
        self.names = {n: lay.struct[:-len("Settings")] for n, lay in self.layouts.items()}

    def address(self, text: str) -> int:
        """A sum of terms: numbers (hex or decimal) and symbol names, joined by
        + or -, e.g. `Moby_Table+0x18` or `0x4AB1FA80+0x44`."""
        terms = re.findall(r"\s*([+-]?)\s*([A-Za-z_][\w:]*|0x[0-9A-Fa-f]+|\d+)\s*", text)
        if not text.strip() or "".join(sign + t for sign, t in terms) != re.sub(r"\s+", "", text) \
                or any(sign == "" and i for i, (sign, _) in enumerate(terms)):
            raise Ps3MemError(f"bad address {text!r}")
        value = 0
        for sign, t in terms:
            if t[0].isdigit():
                n = int(t, 0)
            elif t in self.symbols:
                n = self.symbols[t]
            else:
                raise Ps3MemError(f"unknown symbol {t!r}")
            value = value - n if sign == "-" else value + n
        return value

    def class_name(self, number: int) -> str:
        if number in self.names:
            return self.names[number]
        return f"Class_{number:#x} (no .fields)" if number in self.table else f"{number:#x} (not a class)"

    def class_number(self, text: str) -> int:
        for n, name in self.names.items():
            if name.lower() == text.lower():
                return n
        try:
            return int(text, 0)
        except ValueError:
            raise Ps3MemError(f"unknown class {text!r}")

    def chain(self, number: int) -> list[int]:
        """number and its ancestors, root first (from the class table)."""
        out, seen = [], set()
        while number is not None and number >= 0 and number not in seen:
            seen.add(number)
            out.append(number)
            parent = self.table.get(number, (-1, 0, 0))[0]
            if parent < 0 and number in self.layouts:
                parent = self.layouts[number].cls.parent if self.layouts[number].cls.parent is not None else -1
            number = parent
        return out[::-1]


def load_game(game: str, symbols_path: str | None) -> Game:
    import yaml
    import headergen as H
    if symbols_path is None:
        files = sorted(f for f in os.listdir(os.path.join(ROOT, "symbols", game)) if f.endswith(".yaml"))
        if len(files) != 1:
            raise Ps3MemError(f"symbols/{game} has {len(files)} symbol files: pass --symbols")
        symbols_path = os.path.join(ROOT, "symbols", game, files[0])
    with open(symbols_path, encoding="utf-8") as fh:
        symbols = yaml.load(fh, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader)) or {}
    table = {}
    table_path = symbols_path[:-len(".yaml")] + "-classes.csv"
    if os.path.exists(table_path):
        with open(table_path, encoding="utf-8") as fh:
            for line in fh:
                if line[:1].isdigit():
                    n, p, s, v = (int(x, 0) for x in line.strip().split(","))
                    table[n] = (p, s, v)
    gen = H.class_generator(game)
    gen.generate()
    enums = {gen.enum_names[e.name]: {v: n for n, v, _ in e.entries} for e in gen.ff.enums.values()}
    return Game(symbols, table, gen.layouts, enums)


# ---------------------------------------------------------------- formatting


def hexdump(address: int, data: bytes) -> list[str]:
    lines = []
    for off in range(0, len(data), 16):
        row = data[off:off + 16]
        words = " ".join(row[i:i + 4].hex() for i in range(0, len(row), 4))
        text = "".join(chr(b) if 32 <= b < 127 else "." for b in row)
        lines.append(f"{address + off:08X}  {words:<35}  {text}")
    return lines


INT_TYPES = {"std::uint8_t": ">B", "std::int8_t": ">b", "std::uint16_t": ">H", "std::int16_t": ">h",
             "std::uint32_t": ">I", "std::int32_t": ">i", "std::uint64_t": ">Q", "std::int64_t": ">q"}


def decode(cpp_type: str, data: bytes, enums: dict[str, dict[int, str]]) -> str:
    """A field value as text, from its C++ type in classes.h."""
    m = re.fullmatch(r"Luna::ReadOnly<(.*)>", cpp_type)
    if m:
        cpp_type = m.group(1)
    if cpp_type == "float" and len(data) == 4:
        return f"{struct.unpack('>f', data)[0]:g}"
    if cpp_type == "double" and len(data) == 8:
        return f"{struct.unpack('>d', data)[0]:g}"
    if cpp_type in INT_TYPES and struct.calcsize(INT_TYPES[cpp_type]) == len(data):
        v = struct.unpack(INT_TYPES[cpp_type], data)[0]
        if 0 <= v < 10:
            return f"{v}"
        return f"{v & ((1 << 8 * len(data)) - 1):#x} ({v})"
    if cpp_type in enums and len(data) in (1, 2, 4):
        v = int.from_bytes(data, "big")
        return f"{v:#x} {enums[cpp_type].get(v, '(no enumerator)')}"
    if len(data) == 4:
        return f"{int.from_bytes(data, 'big'):#010x}"
    return data[:32].hex(" ") + (" ..." if len(data) > 32 else "")


def show_object(mem: Memory, game: Game, address: int) -> list[str]:
    number = mem.u32(address + OBJECT_CLASS)
    size = game.table.get(number, (0, 0, 0))[1]
    lines = [f"{address:#010x}: class {number:#x} {game.class_name(number)}"
             + (f", size {size:#x}" if size else "") + f", vtable {mem.u32(address):#010x}"]
    for n in game.chain(number):
        lay = game.layouts.get(n)
        if lay is None:
            lines.append(f"  class {n:#x} {game.class_name(n)}: no .fields")
            continue
        lines.append(f"  class {n:#x} {game.class_name(n)}:")
        for m in lay.members:
            try:
                value = decode(m.cpp_type, mem.read(address + m.offset, m.size), game.enums)
            except Ps3MemError as e:
                value = f"<{e}>"
            label = m.field.name if m.field and m.field.name else ""
            runtime = " (runtime)" if m.cpp_type.startswith("Luna::ReadOnly<") else ""
            lines.append(f"    +{m.offset:#06x} {m.name:<24} {value}{runtime}" + (f"   \"{label}\"" if label else ""))
    return lines


def mobies(mem: Memory, game: Game) -> list[tuple[int, int, int, int]]:
    """(index, moby address, update object, class number) of every live moby."""
    table = game.address("Moby_Table")
    array, last = mem.u32(table), mem.s32(table + MOBY_TABLE_LAST)
    if last < 0:
        return []
    raw = mem.read(array, (last + 1) * MOBY_SIZE)
    out = []
    for i in range(last + 1):
        obj, handle = struct.unpack_from(">II", raw, i * MOBY_SIZE + MOBY_OBJECT)
        if obj and handle & 0xFFFF == i:
            try:
                number = mem.u32(obj + OBJECT_CLASS)
            except Ps3MemError:
                continue
            out.append((i, array + i * MOBY_SIZE, obj, number))
    return out


def find(mem: Memory, needle: bytes, start: int = 0, end: int = GUEST_SPAN, align: int = 1,
         limit: int = 100, chunk: int = 0x100000) -> list[int]:
    hits = []
    for rs, re_ in mem.regions():
        s, e = max(rs, start), min(re_, end)
        pos = s
        while pos < e:
            n = min(chunk + len(needle) - 1, e - pos)
            try:
                data = mem.read(pos, n)
            except Ps3MemError:
                pos += chunk
                continue
            i = data.find(needle)
            while i != -1:
                a = pos + i
                if a % align == 0 and a + len(needle) <= e and (not hits or hits[-1] != a):
                    hits.append(a)
                    if len(hits) >= limit:
                        return hits
                i = data.find(needle, i + 1)
            pos += chunk
    return hits


# ---------------------------------------------------------------- CLI


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    ap.add_argument("--pid", type=int)
    ap.add_argument("--game", default="acit")
    ap.add_argument("--symbols")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("info")
    p = sub.add_parser("read")
    p.add_argument("address")
    p.add_argument("length", nargs="?", default="0x100")
    p = sub.add_parser("dump")
    p.add_argument("address")
    p.add_argument("length")
    p.add_argument("-o", "--output", required=True)
    p = sub.add_parser("find")
    p.add_argument("hex")
    p.add_argument("--from", dest="start", default="0")
    p.add_argument("--to", dest="end", default=hex(GUEST_SPAN))
    p.add_argument("--align", type=int, default=1)
    p.add_argument("--limit", type=int, default=100)
    p = sub.add_parser("mobies")
    p.add_argument("--class", dest="cls")
    p.add_argument("--show", action="store_true")
    p = sub.add_parser("show")
    p.add_argument("address")
    args = ap.parse_args(argv)

    try:
        game = load_game(args.game, args.symbols)
        mem = ProcessMemory(args.pid or rpcs3_pid(), game.checks)
        if args.cmd == "info":
            print(f"rpcs3 pid {mem.pid}: PS3 memory at host {mem.base:#x} ({len(game.checks)} instructions match)")
            if "Level_Current" in game.symbols:
                lvl = mem.u32(game.address("Level_Current"))
                print(f"level {lvl:#x} {game.enums.get('Level', {}).get(lvl, '')}")
            if "Moby_Table" in game.symbols:
                live = mobies(mem, game)
                print(f"{len(live)} live mobies, {len({c for *_, c in live})} classes")
        elif args.cmd == "read":
            a = game.address(args.address)
            print("\n".join(hexdump(a, mem.read(a, int(args.length, 0)))))
        elif args.cmd == "dump":
            a, n = game.address(args.address), int(args.length, 0)
            with open(args.output, "wb") as fh:
                fh.write(mem.read(a, n))
            print(f"{n:#x} bytes from {a:#010x} -> {args.output}")
        elif args.cmd == "find":
            needle = bytes.fromhex(args.hex.replace(" ", ""))
            for a in find(mem, needle, game.address(args.start), game.address(args.end), args.align, args.limit):
                print(f"{a:#010x}")
        elif args.cmd == "mobies":
            want = game.class_number(args.cls) if args.cls else None
            for i, moby, obj, number in mobies(mem, game):
                if want is None or number == want:
                    print(f"{i:#06x}  moby {moby:#010x}  object {obj:#010x}  class {number:#x} {game.class_name(number)}")
                    if args.show:
                        print("\n".join(show_object(mem, game, obj)[1:]))
        elif args.cmd == "show":
            print("\n".join(show_object(mem, game, game.address(args.address))))
    except Ps3MemError as e:
        print(f"ps3mem: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
