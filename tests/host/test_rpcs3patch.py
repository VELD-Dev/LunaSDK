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
        # blob, displaced instruction, branch over the directory, empty directory
        self.assertEqual(entries[0], ["calloc", 0x10280, 9])
        self.assertEqual([e[2] for e in entries[1:]],
                         [0x48000008, 0x2F646576, 0x60000000, 0x38400000, 0x48000014,
                          rpcs3patch.DIRECTORY_MAGIC, 1, 0, 0])
        self.assertTrue(all(e[0] == "be32" for e in entries[1:]))
        self.assertNotIn("alloc,", text.replace("calloc,", ""))  # no table without hooks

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


class Cpu:
    """Just the instructions of a hook stub and its relocated entries."""

    def __init__(self, mem: dict[int, int], pc: int, lr: int):
        self.mem, self.pc, self.lr = mem, pc, lr
        self.r = [0] * 32
        self.ctr = 0
        self.eq = False
        self.trace = []

    def step(self):
        pc, insn = self.pc, self.mem[self.pc]
        self.trace.append(pc)
        op, rt, ra = insn >> 26, (insn >> 21) & 31, (insn >> 16) & 31
        simm = insn & 0xFFFF
        simm = simm - 0x10000 if simm & 0x8000 else simm
        nxt = pc + 4
        if insn & 0xFC1FFFFF == 0x7C0802A6:
            self.r[rt] = self.lr
        elif insn & 0xFC1FFFFF == 0x7C0803A6:
            self.lr = self.r[rt]
        elif insn & 0xFC1FFFFF == 0x7C0903A6:
            self.ctr = self.r[rt]
        elif op == 15:
            self.r[rt] = (simm << 16) & 0xFFFFFFFF
        elif op == 14:
            self.r[rt] = ((self.r[ra] if ra else 0) + simm) & 0xFFFFFFFF
        elif op == 24:
            self.r[ra] = self.r[rt] | (insn & 0xFFFF)
        elif op == 32:
            self.r[rt] = self.mem.get((self.r[ra] if ra else 0) + simm, 0)
        elif op == 11:
            self.eq = self.r[ra] == simm
        elif op == 16:
            bo, bi = rt, ra
            taken = bo == 20 or (bo == 12 and bi == 2 and self.eq)
            if insn & 1:
                self.lr = nxt
            if taken:
                nxt = pc + (simm & ~3)
        elif op == 18:
            disp = insn & 0x03FFFFFC
            disp = disp - 0x04000000 if disp & 0x02000000 else disp
            if insn & 1:
                self.lr = nxt
            nxt = pc + disp
        elif insn in (0x4E800420, 0x4E800421):
            if insn & 1:
                self.lr = nxt
            nxt = self.ctr
        else:
            raise AssertionError(f"0x{pc:x}: 0x{insn:08x} not simulated")
        self.pc = nxt & 0xFFFFFFFF


def place_stub(code, insn, slot, cave=0x2000000):
    """The cave as RPCS3 lays it out: stub words, then a branch to code + 4."""
    words = rpcs3patch.hook_stub(code, insn, slot)
    mem = {cave + 4 * i: w for i, w in enumerate(words)}
    back = code + 4 - (cave + 4 * len(words))
    mem[cave + 4 * len(words)] = 0x48000000 | (back & 0x03FFFFFC)
    return mem, words


class HookStubs(unittest.TestCase):
    CODE, CAVE, CALLER_LR = 0x1705C4, 0x2000000, 0x2A1E2C

    def run_until(self, cpu, stop, limit=40):
        for _ in range(limit):
            if cpu.pc in stop:
                return cpu.pc
            cpu.step()
        self.fail(f"did not reach {stop}")

    def test_unhooked_runs_entry_then_function(self):
        mem, words = place_stub(self.CODE, 0x7C0802A6, 3)      # mflr r0
        cpu = Cpu(mem, self.CAVE, self.CALLER_LR)
        mem[self.CODE + 4] = 0                                  # stop there
        self.assertEqual(self.run_until(cpu, {self.CODE + 4}), self.CODE + 4)
        self.assertEqual(cpu.r[0], self.CALLER_LR)              # the entry's mflr saw the caller's LR
        self.assertEqual(cpu.lr, self.CALLER_LR)

    def test_hooked_jumps_to_loader_with_r11_r12(self):
        loader = 0x1230000
        mem, words = place_stub(self.CODE, 0x7C0802A6, 3)
        slot = rpcs3patch.HOOK_TABLE + 12
        mem[slot] = loader
        cpu = Cpu(mem, self.CAVE, self.CALLER_LR)
        self.run_until(cpu, {loader})
        self.assertEqual(cpu.r[12], slot)
        self.assertEqual(cpu.lr, self.CALLER_LR)                # untouched: the loader returns to the caller
        original = cpu.r[11] + rpcs3patch.R11_TO_ORIGINAL
        self.assertEqual(original, self.CAVE + 44)
        self.assertEqual(mem[original], 0x7C0802A6)
        # The loader calls the original: entry instruction, then the function.
        cpu2 = Cpu(mem, original, loader + 0x40)
        mem[self.CODE + 4] = 0
        self.run_until(cpu2, {self.CODE + 4})
        self.assertEqual(cpu2.r[0], loader + 0x40)

    def test_slot_address_high_half_adjusted(self):
        # A slot past 0x8000 into the table needs @ha, not @h.
        words = rpcs3patch.hook_stub(self.CODE, 0x60000000, 0x2100)
        cpu = Cpu({self.CAVE + 4 * i: w for i, w in enumerate(words)}, self.CAVE + 16, 0)
        cpu.step(); cpu.step()
        self.assertEqual(cpu.r[12], rpcs3patch.HOOK_TABLE + 4 * 0x2100)

    def test_entry_branch_relocated(self):
        # b -0x100 and bl +0x2000 at the entry become absolute jumps.
        for insn, target, link in ((0x4BFFFF00, self.CODE - 0x100, False),
                                   (0x48002001, self.CODE + 0x2000, True)):
            mem, words = place_stub(self.CODE, insn, 0)
            self.assertEqual(len(words), 15)
            cpu = Cpu(mem, self.CAVE, self.CALLER_LR)
            self.run_until(cpu, {target})
            if link:   # returns to the branch back, i.e. continues at code + 4
                self.assertEqual(cpu.lr, self.CAVE + 4 * len(words))
            else:
                self.assertEqual(cpu.lr, self.CALLER_LR)

    def test_relocation_rules(self):
        self.assertEqual(rpcs3patch.relocate_entry(0x4E800020, 0x100), [0x4E800020])   # blr
        self.assertEqual(rpcs3patch.relocate_entry(0x48000102, 0x100), [0x48000102])   # ba (absolute)
        self.assertEqual(rpcs3patch.relocate_entry(0xF821FF91, 0x100), [0xF821FF91])   # stdu
        with self.assertRaisesRegex(rpcs3patch.HookError, "conditional"):
            rpcs3patch.relocate_entry(0x41820010, 0x100)                              # beq
        with self.assertRaises(rpcs3patch.HookError):
            rpcs3patch.hook_stub(0x100, 0x60000000, rpcs3patch.HOOK_MAX)

    def test_patch_with_hooks(self):
        db = dict(DB, symbols=DB["symbols"] + [
            {"name": "B_func", "kind": "function", "code": 0x20000, "first_insn": 0x7C0802A6, "status": "named"},
            {"name": "A_func", "kind": "function", "code": 0x30000, "first_insn": 0xF821FF91, "status": "verified"},
            {"name": "U_func", "kind": "function", "code": 0x40000, "first_insn": 0x60000000, "status": "unknown"},
            {"name": "C_func", "kind": "function", "code": 0x50000, "first_insn": 0x41820010, "status": "named"},
        ])
        blob = struct.pack(">I", 0x60000000)
        text = rpcs3patch.bootstrap_patch(blob, db, hooks=["B_func", "A_func", "B_func"])
        entries = yaml.safe_load(text)[DB["rpcs3_ppu_hash"]]["LunaModLoader bootstrap"]["Patch"]
        self.assertEqual(entries[0], ["alloc", rpcs3patch.HOOK_TABLE | 3, rpcs3patch.HOOK_TABLE_SIZE])
        self.assertEqual(entries[1], ["calloc", 0x10280, 1 + 2 + 6])
        # Sorted by name: A_func is slot 0.
        self.assertEqual(entries[4][2], 0x48000000 | 4 * 7)        # after the displaced word
        self.assertEqual([e[2] for e in entries[5:11]],
                         [rpcs3patch.DIRECTORY_MAGIC, 1, rpcs3patch.HOOK_TABLE, 2, 0x30000, 0x20000])
        self.assertEqual(entries[11], ["calloc", 0x30000, 12])
        self.assertEqual([e[2] for e in entries[12:24]], rpcs3patch.hook_stub(0x30000, 0xF821FF91, 0))
        self.assertEqual(entries[24], ["calloc", 0x20000, 12])
        self.assertIn("Hook stubs: 2.", text)
        with self.assertRaisesRegex(ValueError, "U_func: status 'unknown'"):
            rpcs3patch.bootstrap_patch(blob, db, hooks=["U_func"])
        with self.assertRaisesRegex(ValueError, "C_func: .*conditional"):
            rpcs3patch.bootstrap_patch(blob, db, hooks=["C_func"])
        with self.assertRaises(KeyError):
            rpcs3patch.bootstrap_patch(blob, db, hooks=["Missing"])

    def test_raw_stubs(self):
        # Unsafe targets come with their code and first instruction (luna sync
        # checks them); they follow the named stubs, by address.
        db = dict(DB, symbols=DB["symbols"] + [
            {"name": "A_func", "kind": "function", "code": 0x30000, "first_insn": 0xF821FF91, "status": "verified"},
        ])
        blob = struct.pack(">I", 0x60000000)
        text = rpcs3patch.bootstrap_patch(blob, db, hooks=["A_func"],
                                          raw=[("0x00060000", 0x60000, 0x7C0802A6), ("sub_40000", 0x40000, 0x60000000)])
        entries = yaml.safe_load(text)[DB["rpcs3_ppu_hash"]]["LunaModLoader bootstrap"]["Patch"]
        self.assertEqual([e[2] for e in entries[5:12]],
                         [rpcs3patch.DIRECTORY_MAGIC, 1, rpcs3patch.HOOK_TABLE, 3, 0x30000, 0x40000, 0x60000])
        self.assertIn("Hook stubs: 3.", text)
        self.assertIn([ "calloc", 0x40000, 12], entries)
        with self.assertRaisesRegex(ValueError, "same function"):
            rpcs3patch.bootstrap_patch(blob, db, hooks=["A_func"], raw=[("0x00030000", 0x30000, 0xF821FF91)])
        with self.assertRaisesRegex(ValueError, "0x00050000: .*conditional"):
            rpcs3patch.bootstrap_patch(blob, db, raw=[("0x00050000", 0x50000, 0x41820010)])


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
