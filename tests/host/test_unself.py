"""Host tests for tools/prx/unself.py (RPCS3's fake-SELF extraction).

The fixture hello.sprx is fself's wrapping of prxgen's output for hello.elf;
`cmake --build --preset ppu -t update-fixtures` regenerates both.
"""

import pathlib
import struct
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "prx"))

import prxgen  # noqa: E402
import unself  # noqa: E402

FIXTURES = ROOT / "tests" / "host" / "fixtures"


def fixture_prx() -> bytes:
    return prxgen.build_prx(prxgen.Elf((FIXTURES / "hello.elf").read_bytes()))


class FixtureRoundTrip(unittest.TestCase):
    def setUp(self):
        self.sprx = (FIXTURES / "hello.sprx").read_bytes()

    def test_rpcs3_extracts_exactly_the_prx(self):
        self.assertEqual(unself.rpcs3_unself(self.sprx), fixture_prx())

    def test_is_a_fake_self(self):
        magic, _hver, flags = struct.unpack_from(">IIH", self.sprx, 0)
        self.assertEqual(magic, unself.SCE_MAGIC)
        self.assertTrue(flags & unself.FAKE_SELF_FLAG)

    def test_program_headers_come_only_from_gap_fill(self):
        # RPCS3's WriteElf never writes program headers; with no section
        # header offset the gap fill is skipped and they are lost.
        data = bytearray(self.sprx)
        struct.pack_into(">Q", data, 0x20 + 4 * 8, 0)   # ext_hdr.shdr_offset
        self.assertNotEqual(unself.rpcs3_unself(bytes(data)), fixture_prx())


class Refusals(unittest.TestCase):
    def setUp(self):
        self.sprx = bytearray((FIXTURES / "hello.sprx").read_bytes())

    def test_plain_elf(self):
        with self.assertRaisesRegex(unself.SelfError, "magic"):
            unself.rpcs3_unself(fixture_prx())

    def test_signed_self(self):
        struct.pack_into(">H", self.sprx, 8, 0x0001)
        with self.assertRaisesRegex(unself.SelfError, "fake"):
            unself.rpcs3_unself(bytes(self.sprx))

    def test_compressed_segment(self):
        _ver, _pid, _eh, _ph, _sh, seg_ext = struct.unpack_from(">6Q", self.sprx, 0x20)
        struct.pack_into(">I", self.sprx, seg_ext + 0x10, 2)
        with self.assertRaisesRegex(unself.SelfError, "compressed"):
            unself.rpcs3_unself(bytes(self.sprx))


if __name__ == "__main__":
    unittest.main()
