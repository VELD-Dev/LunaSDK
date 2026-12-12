"""Host tests for tools/ps3mem (no RPCS3: memory is faked with byte strings)."""

import pathlib
import struct
import sys
import types
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "ps3mem"))

import ps3mem as M  # noqa: E402


def member(offset, size, cpp_type, name, label=""):
    return types.SimpleNamespace(offset=offset, size=size, cpp_type=cpp_type, name=name,
                                 field=types.SimpleNamespace(name=label) if label else None)


def layout(struct_name, parent, members):
    return types.SimpleNamespace(struct=struct_name, cls=types.SimpleNamespace(parent=parent), members=members)


LAYOUTS = {
    0x6: layout("BaseSettings", None, [member(4, 4, "Luna::ReadOnly<std::uint32_t>", "classNumber", "Class number")]),
    0x337: layout("FollowerSettings", 0x6, [member(0x10, 4, "float", "speed", "Speed"),
                                            member(0x14, 4, "Level", "level")]),
}
SYMBOLS = {"symbols": [
    {"name": "Moby_Table", "kind": "global", "address": 0x1000},
    {"name": "F", "kind": "function", "code": 0x2000, "first_insn": 0xF821FF81},
]}
TABLE = {0x6: (-1, 8, 0x5000), 0x337: (0x6, 0x20, 0x5100), 0x400: (0x6, 0x10, 0)}


def game():
    return M.Game(SYMBOLS, TABLE, LAYOUTS, {"Level": {2: "ZolarForest"}})


def obj(vtable, number, speed, level):
    return struct.pack(">II8xfI", vtable, number, speed, level) + bytes(8)


class Process(unittest.TestCase):
    def test_maps_and_base(self):
        maps = M.parse_maps("300000000-300100000 r--p 0 00:00 0 \n"
                            "400010000-400020000 rw-p 0 00:00 0 /memfd\n"
                            "500000000-600000000 ---p 0 00:00 0\n")
        self.assertEqual(maps[0], (0x300000000, 0x300100000, "r--p"))
        self.assertEqual(M.base_candidates(maps), [0x300000000, 0x400000000])
        host = {0x400002000: struct.pack(">I", 0xF821FF81)}
        read = lambda a, n: host.get(a)
        self.assertEqual(M.find_base(read, [0x300000000, 0x400000000], [(0x2000, 0xF821FF81)]), 0x400000000)
        self.assertIsNone(M.find_base(read, [0x400000000], [(0x2000, 0x12345678)]))


class Game(unittest.TestCase):
    def test_addresses_and_classes(self):
        g = game()
        self.assertEqual(g.address("Moby_Table"), 0x1000)
        self.assertEqual(g.address("Moby_Table+0x18"), 0x1018)
        self.assertEqual(g.address("0xF5CE00"), 0xF5CE00)
        self.assertEqual(g.address("0x4AB1FA80+0x44"), 0x4AB1FAC4)
        self.assertEqual(g.address("Moby_Table + 0x20 - 8"), 0x1018)
        self.assertEqual(g.checks, [(0x2000, 0xF821FF81)])
        for bad in ("Nope", "+", "Moby_Table*2", "", "0x10 0x20", "Moby_Table+"):
            with self.assertRaises(M.Ps3MemError):
                g.address(bad)
        self.assertEqual(g.class_name(0x337), "Follower")
        self.assertEqual(g.class_name(0x400), "Class_0x400 (no .fields)")
        self.assertEqual(g.class_number("follower"), 0x337)
        self.assertEqual(g.class_number("0x400"), 0x400)
        self.assertEqual(g.chain(0x337), [0x6, 0x337])

    def test_decode(self):
        d = lambda t, b: M.decode(t, b, {"Level": {2: "ZolarForest"}})
        self.assertEqual(d("float", struct.pack(">f", 5.0)), "5")
        self.assertEqual(d("Luna::ReadOnly<std::int32_t>", b"\xff\xff\xff\xff"), "0xffffffff (-1)")
        self.assertEqual(d("std::uint8_t", b"\x01"), "1")
        self.assertEqual(d("Level", b"\0\0\0\x02"), "0x2 ZolarForest")
        self.assertEqual(d("Luna::Handle<Luna::Ref::Path>", b"\x00\x3e\x00\x3d"), "0x003e003d")
        self.assertEqual(d("std::uint8_t[0x3]", b"\x01\x02\x03"), "01 02 03")

    def test_hexdump(self):
        self.assertEqual(M.hexdump(0xF5CE00, b"J\xad\xc2\x80" + bytes(4)),
                         ["00F5CE00  4aadc280 00000000                    J......."])


class Walk(unittest.TestCase):
    def memory(self):
        mobies = bytearray(3 * M.MOBY_SIZE)
        struct.pack_into(">II", mobies, 0x40, 0x9000, 0x00010000)                 # live, class 0x337
        struct.pack_into(">II", mobies, M.MOBY_SIZE + 0x40, 0, 0)                 # empty slot
        struct.pack_into(">II", mobies, 2 * M.MOBY_SIZE + 0x40, 0x9100, 0x00050002)
        table = struct.pack(">I20xi", 0x8000, 2)
        objects = obj(0x5100, 0x337, 5.0, 2) + bytes(0xE0) + obj(0x5000, 0x400, 0, 0)
        return M.BytesMemory({0x1000: table, 0x8000: bytes(mobies), 0x9000: objects})

    def test_mobies(self):
        self.assertEqual(M.mobies(self.memory(), game()),
                         [(0, 0x8000, 0x9000, 0x337), (2, 0x8000 + 2 * M.MOBY_SIZE, 0x9100, 0x400)])

    def test_show(self):
        lines = M.show_object(self.memory(), game(), 0x9000)
        self.assertEqual(lines[0], "0x00009000: class 0x337 Follower, size 0x20, vtable 0x00005100")
        text = "\n".join(lines)
        self.assertIn("+0x0010 speed                    5   \"Speed\"", text)
        self.assertIn("+0x0014 level                    0x2 ZolarForest", text)
        self.assertIn("(runtime)", text)

    def test_find_across_chunks(self):
        mem = M.BytesMemory({0x100: bytes(30) + b"\xAB\xCD" + bytes(30) + b"\xAB\xCD"})
        self.assertEqual(M.find(mem, b"\xAB\xCD", chunk=31), [0x11E, 0x13E])
        self.assertEqual(M.find(mem, b"\xAB\xCD", chunk=31, align=4), [])
        self.assertEqual(M.find(mem, b"\xAB\xCD", limit=1), [0x11E])

    def test_read_errors(self):
        with self.assertRaises(M.Ps3MemError):
            M.BytesMemory({}).read(0x10, 4)
        with self.assertRaises(M.Ps3MemError):
            M.BytesMemory({}).read(0xFFFFFFFE, 4)


if __name__ == "__main__":
    unittest.main()
