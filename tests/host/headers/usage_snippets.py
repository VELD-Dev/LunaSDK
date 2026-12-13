"""Compiles the "Use:" lines of every function in a generated functions.h.

Each function's doc comment shows how to call it and, when it is hookable,
how to hook it (tools/headergen/declsgen.py). This puts every call line in a
function taking the declared parameters, adds the hook lines as they are, and
compiles the result with -fsyntax-only, so a snippet that does not compile
fails the test.

  usage_snippets.py <c++ compiler> <sdk/include> <game> <scratch dir>
"""
import pathlib
import re
import subprocess
import sys

BLOCK = re.compile(r"/// ```cpp\n(.*?)/// ```\nstruct (?:LUNA_NAMED )?(\w+) \{(.*?)\n\s*\};", re.S)


def main() -> int:
    cxx, include, game, scratch = sys.argv[1:5]
    text = (pathlib.Path(include) / "luna/games" / game / "functions.h").read_text()
    ns = {"acit": "ACIT"}.get(game, game.upper())
    src = ["#define LUNA_ALLOW_NAMED", f"#include <luna/games/{game}/functions.h>", "#include <luna/luna.h>",
           f"using namespace Luna::Games::{ns};", f"using namespace Luna::Games::{ns}::Functions;"]
    blocks = BLOCK.findall(text)
    for block, name, body in blocks:
        lines = [line[4:] for line in block.strip().split("\n")]
        params = re.search(r"using Signature = .*?\((.*)\);", body).group(1)
        src.append(f"void use_{name}({params}) {{ {lines[0]} }}")
        src += lines[1:]
    if not blocks:
        print("no Use: blocks found")
        return 1
    out = pathlib.Path(scratch) / f"usage_{game}.cpp"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(src) + "\n")
    r = subprocess.run([cxx, "-std=c++17", "-fsyntax-only", "-Wall", "-Werror", "-Wno-unused-variable",
                        "-Wno-unused-but-set-variable", "-Wno-unused-parameter", "-I", include, str(out)])
    print(f"{len(blocks)} function(s), hook lines for {sum('LUNA_HOOK' in b for b, _, _ in blocks)}")
    return r.returncode


if __name__ == "__main__":
    sys.exit(main())
