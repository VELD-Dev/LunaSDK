#!/usr/bin/env python3
"""Lint decls/<game>/ against the .fields and the game's symbol files.

Usage: declslint.py [--game GAME]...

For each game (default: every game headergen supports) and each of its symbol
files symbols/<game>/*.yaml, reports (docs/decls-format.md, "Lint"):

  syntax, unknown-key, missing-key, game   the files parse and have the
                                           fields their status requires
  name, duplicate, clash                   valid, unique names that do not
                                           clash with the .fields headers
  status, evidence, doc, alias             status rules (evidence for
                                           verified/named, sub_ names)
  signature, type, unknown-type, self,     every type exists, every signature
  class                                    parses; class functions take `self`
  misaligned, overlap, out-of-size,        struct layouts
  size, struct-cycle
  parent                                   a skeleton's parent is a .fields
                                           class or a skeleton
  missing-symbol, symbol-kind,             every declared function has opd,
  symbol-field, unknown-name               code and toc in every version (a mod
                                           can call it), plus first_insn if
                                           hookable; every global an address
  verified                                 a verified declaration has a
                                           verified address in some version

Exit status: 0 clean, 1 errors, 2 usage error.
"""

from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "tools", "headergen"))
import decls as D  # noqa: E402
import headergen as H  # noqa: E402


def lint_game(game: str, root: str = ROOT, known: D.Known | None = None) -> list[D.Issue]:
    if known is None:
        gen = H.class_generator(game)
        gen.generate()
        known = H.known_from(gen)
    directory = os.path.join(root, "decls", game)
    d, issues = D.load(directory, os.path.relpath(directory, root))
    issues += D.check(d, known)
    verified: set[str] = set()
    files = D.symbol_files(root, game)
    if not files:
        issues.append(D.Issue(f"symbols/{game}", "no symbol file for this game", "missing-symbol"))
    for path in files:
        found, ok = D.check_symbols(d, path, os.path.relpath(path, root))
        issues += found
        verified |= ok
    issues += D.check_verified(d, verified)
    return issues


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--game", choices=sorted(H.GAMES), action="append",
                    help="game to lint (default: all)")
    args = ap.parse_args(argv)
    total = 0
    for game in args.game or sorted(H.GAMES):
        issues = lint_game(game)
        for i in issues:
            print(i)
        total += len(issues)
        print(f"declslint: {game}: {len(issues)} error(s)", file=sys.stderr)
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
