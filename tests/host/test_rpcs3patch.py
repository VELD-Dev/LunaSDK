"""Host tests for tools/rpcs3patch/rpcs3patch.py."""

import hashlib
import pathlib
import struct
import sys
import unittest

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "rpcs3patch"))

import rpcs3patch  # noqa: E402

DB = {
    "title": "Test Game",
    "title_id": "NPXX00000",
    "app_ver": "01.00",
    "rpcs3_ppu_hash": "PPU-0123456789abcdef0123456789abcdef01234567",
    "symbols": [{"name": "process_entry", "code": 0x10280, "first_insn": 0x38400000}],
}


def make_elf(segments):
    """ELF64 BE with the given (p_type, p_flags, vaddr, data, memsz) segments."""
    phoff = 0x40
    data_off = phoff + 0x38 * len(segments)
    hdr = b"\x7fELF" + bytes([2, 2, 1, 0x66]) + bytes(8)
    hdr += struct.pack(">HHIQQQIHHHHHH", 2, 21, 1, 0, phoff, 0, 0, 0x40, 0x38,
                       len(segments), 0x40, 0, 0)
    phdrs, blobs, off = b"", b"", data_off
    for p_type, flags, vaddr, data, memsz in segments:
        phdrs += struct.pack(">IIQQQQQQ", p_type, flags, off, vaddr, vaddr, len(data), memsz, 0x10)
        blobs += data
        off += len(data)
    return hdr + phdrs + blobs


class PpuHash(unittest.TestCase):
    def test_matches_rpcs3_definition(self):
        segs = [(1, 5, 0x10000, b"\x01\x02\x03\x04", 0x8),
                (1, 6, 0x20000, b"", 0),          # empty LOAD: header only
                (0x60000001, 0, 0x30000, b"xx", 2)]  # non-LOAD: header only
        expected = hashlib.sha1()
        expected.update(struct.pack(">II", 1, 5) + struct.pack(">QQ", 0x10000, 8) + b"\x01\x02\x03\x04")
        expected.update(struct.pack(">II", 1, 6))
        expected.update(struct.pack(">II", 0x60000001, 0))
        self.assertEqual(rpcs3patch.ppu_hash(make_elf(segs)), "PPU-" + expected.hexdigest())

    def test_rejects_non_elf(self):
        with self.assertRaises(ValueError):
            rpcs3patch.ppu_hash(b"SCE\0" + bytes(60))


class PcRelative(unittest.TestCase):
    def test_classification(self):
        self.assertFalse(rpcs3patch.is_pc_relative(0x38400000))  # li r2, 0
        self.assertFalse(rpcs3patch.is_pc_relative(0xF821FF91))  # stdu r1, -0x70(r1)
        self.assertTrue(rpcs3patch.is_pc_relative(0x48000115))   # bl
        self.assertTrue(rpcs3patch.is_pc_relative(0x41820010))   # beq
        self.assertTrue(rpcs3patch.is_pc_relative(0x4E800020))   # blr
        self.assertTrue(rpcs3patch.is_pc_relative(0x4E800420))   # bctr
        self.assertTrue(rpcs3patch.is_pc_relative(0x7C0802A6))   # mflr r0


class BootstrapPatch(unittest.TestCase):
    def test_layout(self):
        blob = struct.pack(">3I", 0x48000008, 0x2F646576, 0x60000000)
        text = rpcs3patch.bootstrap_patch(blob, DB)
        # Versions stay unquoted, as in RPCS3's own patch files: yaml-cpp reads
        # every scalar as a string, PyYAML would turn them into floats.
        self.assertTrue(text.startswith("Version: 1.2\n"))
        self.assertIn("NPXX00000: [ 01.00 ]", text)
        doc = yaml.safe_load(text)
        patch = doc[DB["rpcs3_ppu_hash"]]["LunaModLoader bootstrap"]
        entries = patch["Patch"]
        self.assertEqual(entries[0], ["calloc", 0x10280, 4])
        self.assertEqual([e[2] for e in entries[1:]],
                         [0x48000008, 0x2F646576, 0x60000000, 0x38400000])
        self.assertTrue(all(e[0] == "be32" for e in entries[1:]))

    def test_refuses_branch_as_displaced_instruction(self):
        db = dict(DB, symbols=[{"name": "process_entry", "code": 0x10280, "first_insn": 0x48000115}])
        with self.assertRaisesRegex(ValueError, "PC-relative"):
            rpcs3patch.bootstrap_patch(b"\0\0\0\0", db)

    def test_loader_path_must_be_in_blob(self):
        path = "/dev_hdd0/game/NPXX00000/USRDIR/LunaModLoader.sprx"
        blob = b"\x48\0\0\x08" + path.encode() + b"\0"
        blob += b"\0" * (-len(blob) % 4)
        text = rpcs3patch.bootstrap_patch(blob, DB, path)
        self.assertIn(f'Notes: "Loads {path} before', text)
        with self.assertRaisesRegex(ValueError, "loader path"):
            rpcs3patch.bootstrap_patch(blob, DB, "/dev_hdd0/game/OTHER/USRDIR/LunaModLoader.sprx")

    def test_refuses_unaligned_blob(self):
        with self.assertRaises(ValueError):
            rpcs3patch.bootstrap_patch(b"\0\0\0", DB)


class PilotSymbols(unittest.TestCase):
    def test_pilot_symbol_file_is_complete(self):
        path = ROOT / "symbols" / "acit" / "NPUA80966-01.20.yaml"
        db = yaml.safe_load(path.read_text(encoding="utf-8"))
        for key in ("title", "title_id", "app_ver", "eboot_sha1", "rpcs3_ppu_hash"):
            self.assertIn(key, db)
        entry = rpcs3patch.find_symbol(db, "process_entry")
        self.assertFalse(rpcs3patch.is_pc_relative(entry["first_insn"]))
        self.assertIn(entry["status"], ("verified", "named", "unknown"))


if __name__ == "__main__":
    unittest.main()
