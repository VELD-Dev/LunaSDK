"""Properties of the committed symbol files that the SDK relies on.

Luna::Unsafe::CodeOf<Fn>() (sdk/include/luna/unsafe.h) takes a generated
descriptor's code address from its name: every function named sub_<hex>
must have exactly that code address.
"""

import pathlib
import re
import unittest

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


class GeneratedNames(unittest.TestCase):
    def test_sub_names_are_code_addresses(self):
        files = sorted(ROOT.glob("symbols/*/*.yaml"))
        self.assertTrue(files)
        for path in files:
            db = yaml.load(path.read_text(encoding="utf-8"), Loader=LOADER)
            bad = []
            count = 0
            for s in db.get("symbols", []):
                m = re.fullmatch(r"sub_([0-9A-Fa-f]+)", s.get("name", ""))
                if not m:
                    continue
                count += 1
                if s.get("kind") != "function" or s.get("code") != int(m.group(1), 16):
                    bad.append(s["name"])
            self.assertEqual(bad, [], f"{path.name}: sub_ names that are not their code address")
            if "NPUA80966" in path.name:
                self.assertGreater(count, 7000)


if __name__ == "__main__":
    unittest.main()
