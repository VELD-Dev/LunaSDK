#!/usr/bin/env python3
"""Generate the SDK's C++ headers for a game from ReLunacy's .fields and decls/.

Usage: headergen.py [--check] [--game GAME] [--out DIR]

Writes sdk/include/luna/games/<game>/: classes.h from the .fields (below), and
types.h, functions.h, globals.h and unsafe.h from decls/<game>/ (declsgen.py,
docs/decls-format.md).

classes.h holds one enum class per .fields
enum and one struct per class, named after the class (Ratchet, HeroCharacter), holding the class
object's settings data at the game's offsets (rule 9: class fields come only
from the .fields).

Layout rules (plan, phase 2, inheritance changed 2026-12-12):
- the parent struct is the C++ base class (single, non-virtual inheritance),
  so a child converts to its parents; a class whose parent is not in the
  .fields starts with padding;
- every struct ends with explicit padding up to its size, so a child never
  reuses a parent's tail padding (Itanium C++ ABI); offsetof on these
  non-standard-layout structs is supported by GCC and Clang, and the header
  silences -Winvalid-offsetof;
- explicit padding `_pad_0xNN`, never #pragma pack; static_assert(offsetof)
  on every field and sizeof on every component;
- a component(size) becomes a nested struct holding the fields inside it, as in
  ReLunacy (ClassFields.KeyOf); if its members cannot be laid out, raw bytes;
- `runtime` fields are Luna::ReadOnly<T>; references, ids and pointers are the
  4-byte wrappers of luna/types.h.

A field that cannot be placed at its offset is left
out with a comment giving the reason: misaligned, overlapping another field, in
the parent's bytes (inherited fields are the parent's), or crossing a component
edge. These are the cases fieldslint reports; the .fields are never changed.

--check compares with the committed headers instead of writing (exit 1 if
they differ). Names: PascalCase types, camelCase fields (decision of
2026-12-11); unnamed classes are Class_0xNN, unnamed fields unk_0xNN.
"""

from __future__ import annotations

import argparse
import dataclasses
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tools", "fieldslint"))
import fields as F  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import declsgen  # noqa: E402
from declsgen import D  # noqa: E402

CLASSES_DIR = os.path.join(ROOT, "external", "relunacy", "ReLunacy.Engine", "Resources", "Classes")

# Supported games: directory under luna/games, namespace, .fields file.
# Names the SDK already uses in Luna::Games::<Game> (hand-written namespaces and
# generated tables): a class with one of these names gets its number appended.
RESERVED_NAMES = {"Game", "Re", "Lua", "Functions", "Globals", "ClassInfo", "ClassNumber", "Pad",
                  "Controller", "Luna", "Unsafe"}

GAMES = {
    "acit": {"namespace": "ACIT", "fields": "ACrackInTime.fields",
             "title": "Ratchet & Clank Future: A Crack in Time"},
}
NAMES_DIR = os.path.join(ROOT, "tools", "headergen", "names")

CPP_KEYWORDS = set("""
alignas alignof and and_eq asm auto bitand bitor bool break case catch char char8_t char16_t
char32_t class compl concept const consteval constexpr constinit const_cast continue co_await
co_return co_yield decltype default delete do double dynamic_cast else enum explicit export
extern false float for friend goto if inline int long mutable namespace new noexcept not not_eq
nullptr operator or or_eq private protected public register reinterpret_cast requires return
short signed sizeof static static_assert static_cast struct switch template this thread_local
throw true try typedef typeid typename union unsigned using virtual void volatile wchar_t while
xor xor_eq base
""".split())

SCALARS = {
    "u8": ("std::uint8_t", 1), "u16": ("std::uint16_t", 2), "u32": ("std::uint32_t", 4),
    "s32": ("std::int32_t", 4), "float": ("float", 4),
}
ENUM_BASE = {1: "std::uint8_t", 2: "std::uint16_t", 4: "std::uint32_t"}


def hx(n: int) -> str:
    return f"0x{n:X}"


def words(text: str) -> list[str]:
    return re.findall(r"[A-Za-z0-9]+", text)


def type_name(text: str) -> str:
    """'swamp flyer / wasp' -> SwampFlyerWasp, 'zf_gear_hazard' -> ZfGearHazard,
    'NPCBase' -> NPCBase (inner capitals kept)."""
    name = "".join(w[0].upper() + w[1:] for w in words(text))
    if name and name[0].isdigit():
        name = "C" + name
    return name


def field_name(text: str) -> str:
    """'Far draw distance' -> farDrawDistance, 'NPC id' -> npcId,
    'b1 Rotation Direction?' -> b1RotationDirection."""
    ws = words(text)
    if not ws:
        return ""
    first = ws[0].lower() if ws[0].isupper() else ws[0][0].lower() + ws[0][1:]
    name = first + "".join(w[0].upper() + w[1:] for w in ws[1:])
    if name[0].isdigit():
        name = "f" + name
    if name in CPP_KEYWORDS:
        name += "_"
    return name


def entry_name(text: str) -> str:
    name = "_".join(words(text)) or "Entry"
    if name[0].isdigit() or name in CPP_KEYWORDS:
        name = "E" + name
    return name


def load_names(path: str, ff: F.FieldsFile) -> dict[int, str]:
    """Read a names/<game>.csv override file (number,name). A name must be a
    C++ identifier spelling the .fields name with the same letters and digits,
    so it changes the case only, never the name (rules 2 and 9)."""
    names: dict[int, str] = {}
    if not os.path.exists(path):
        return names
    with open(path, encoding="utf-8") as fh:
        for lineno, line in enumerate(fh, 1):
            line = line.strip()
            if not line or line.startswith("#") or line == "number,name":
                continue
            where = f"{os.path.relpath(path, ROOT)}:{lineno}"
            try:
                number_text, name = (x.strip() for x in line.split(","))
                number = int(number_text, 16)
            except ValueError:
                raise ValueError(f"{where}: expected 'number,name', got {line!r}") from None
            cls = ff.classes.get(number)
            if cls is None or not cls.name:
                raise ValueError(f"{where}: class {hx(number)} is not a named class of the .fields")
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name) or name in CPP_KEYWORDS:
                raise ValueError(f"{where}: {name!r} is not a valid identifier")
            if "".join(words(name)).lower() != "".join(words(cls.name)).lower():
                raise ValueError(f"{where}: {name!r} does not spell the .fields name {cls.name!r}")
            if number in names:
                raise ValueError(f"{where}: class {hx(number)} is listed twice")
            names[number] = name
    return names


def doc_comment(lines: list[str], indent: str) -> list[str]:
    out = []
    for line in lines:
        for part in line.split("\n"):
            out.append(f"{indent}/// {part}".rstrip())
    return out


@dataclasses.dataclass
class Member:
    offset: int
    size: int
    align: int
    cpp_type: str
    name: str
    field: F.Field | None
    doc: list[str]


@dataclasses.dataclass
class Omitted:
    field: F.Field
    reason: str


@dataclasses.dataclass
class Layout:
    struct: str
    cls: F.Class
    parent: str | None          # parent struct name, if embedded
    parent_size: int
    members: list[Member]
    components: list[tuple[str, int, list[Member], list[Omitted]]]   # struct, size, members, omitted
    omitted: list[Omitted]
    size: int
    align: int
    note: str | None


@dataclasses.dataclass
class MemberFn:
    """A member function of a generated class (docs/decls-format.md, "Member
    functions"): a named vtable slot with a signature (virtual: it reads the
    object's own game vtable), or a function declared with `class`."""
    name: str
    ret: str                            # C++ return type
    params: list[tuple[str, str]]       # (C++ type, name), without self
    status: str
    slot: int | None                    # vtable slot (virtual), or None
    descriptor: str | None              # Functions:: path (function of a class), or None
    owner: int                          # class number that declares it
    doc: str


class Generator:
    def __init__(self, ff: F.FieldsFile, namespace: str, title: str, source: str,
                 names: dict[int, str] | None = None, skeletons: list[D.Skeleton] | None = None,
                 vtables: list[D.Vtable] | None = None, functions: list[D.Function] | None = None,
                 globals_: list[D.Global] | None = None):
        self.ff = ff
        self.functions = functions or []
        self.global_names = {g.name for g in globals_ or []}
        self.names = names or {}
        self.fields_numbers = set(ff.classes)
        self.vtables = {v.cls: v for v in vtables or []}
        # Skeletons (decls/<game>/types.yaml) join the .fields classes, so that
        # .fields classes can inherit from them; their body is opaque.
        self.skeletons = {k.number: k for k in skeletons or [] if k.number not in ff.classes}
        for k in self.skeletons.values():
            ff.classes[k.number] = F.Class(k.number, "", k.parent, 0, size=k.size)
        self.namespace = namespace
        self.title = title
        self.source = source
        self.enum_names = {e.name: type_name(e.name) for e in ff.enums.values()}
        self.struct_names = self._struct_names()
        self.layouts: dict[int, Layout] = {}
        self.game_dir = namespace.lower()
        self.members: dict[int, list[MemberFn]] = {}    # by class number: member functions (plan_members)
        self.impl: dict[int, list[MemberFn]] = {}       # by class number: its Impl (named slots of its chain)
        self.member_notes: dict[int, list[str]] = {}    # by class number: functions not made members

    def _struct_names(self) -> dict[int, str]:
        names: dict[int, str] = {}
        used: dict[str, int] = {}
        for cls in self.ff.class_decls:
            if cls.number in names:
                continue
            base = self.names.get(cls.number) or (type_name(cls.name) if cls.name else "")
            name = base or f"Class_{hx(cls.number)}"
            if name in used or name in self.enum_names.values() or name in RESERVED_NAMES:
                name = f"{base}_{hx(cls.number)}"
            used[name] = cls.number
            names[cls.number] = name
        for k in self.skeletons.values():
            names[k.number] = k.name
        return names

    # Types.
    def cpp_type(self, t: F.FieldType) -> str | None:
        if t.kind in SCALARS:
            return SCALARS[t.kind][0]
        if t.kind == "bool":
            return "std::uint8_t" if t.length == 1 else "std::uint32_t"
        if t.kind == "ref":
            return f"Luna::Handle<Luna::Ref::{t.name or 'Any'}>"
        if t.kind == "reflist":
            return f"Luna::RefList<Luna::Ref::{t.name or 'Any'}>"
        if t.kind == "ptr":
            return "Luna::Ptr32<void>"
        if t.kind in ("text", "sound", "effect"):
            return f"Luna::{t.kind.capitalize()}Id"
        if t.kind == "mobyclass":
            return "Luna::MobyClassId"
        if t.kind == "enum":
            return self.enum_names.get(t.name)
        return None

    def member_for(self, f: F.Field, used: set[str], rel: int) -> Member:
        cpp = self.cpp_type(f.type)
        if f.runtime:
            cpp = f"Luna::ReadOnly<{cpp}>"
        name = field_name(f.name) if f.name else ""
        if not name:
            name = f"unk_{hx(f.offset)}"
        elif name in used:
            name = f"{name}_{hx(f.offset)}"
        used.add(name)
        doc = []
        if f.description:
            doc.append(f.description)
        label = f"Offset {hx(f.offset)}, {f.type.spelling}" + (f" \"{f.name}\"" if f.name else "")
        doc.append(label + ("; written by the game (runtime)." if f.runtime else "."))
        if f.default is not None:
            doc.append(f"Default: {f.default}.")
        return Member(rel, f.type.length, max(1, f.type.length if f.type.length in (2, 4) else 1),
                      cpp, name, f, doc)

    # Layout.
    def place(self, fields: list[F.Field], start: int, end: int | None, used: set[str],
              base: int = 0, prior: list[Member] | None = None) -> tuple[list[Member], list[Omitted]]:
        """Lay out plain (non-component) fields at offsets >= start (relative to
        base), keeping file order on ties; returns members and omissions."""
        members: list[Member] = []
        omitted: list[Omitted] = []
        cursor = start
        for f in sorted(fields, key=lambda f: (f.offset, f.line)):
            rel = f.offset - base
            if self.cpp_type(f.type) is None:
                omitted.append(Omitted(f, f"type '{f.type.spelling}' is not declared"))
                continue
            align = f.type.length if f.type.length in (2, 4) else 1
            if f.offset % align:
                omitted.append(Omitted(f, f"misaligned: a {f.type.length}-byte field at {hx(f.offset)}"))
                continue
            if rel < cursor:
                placed = (prior or []) + members
                prev = placed[-1] if placed else None
                if prev is not None and rel >= prev.offset:
                    omitted.append(Omitted(f, f"overlaps [{hx(prev.offset + base)}, "
                                              f"{prev.field.type.spelling if prev.field else prev.cpp_type}]"))
                else:
                    omitted.append(Omitted(f, "in the parent's bytes (inherited fields belong to the parent)"))
                continue
            if end is not None and rel + f.type.length > end:
                omitted.append(Omitted(f, f"crosses the component's end ({hx(end + base)})"))
                continue
            members.append(self.member_for(f, used, rel))
            cursor = rel + f.type.length
        return members, omitted

    def layout(self, number: int) -> Layout:
        if number in self.layouts:
            return self.layouts[number]
        cls = self.ff.classes[number]
        parent = cls.parent
        note = None
        if parent is not None and (parent == number or number in self.ff.chain(parent)):
            note, parent = f"parent {hx(cls.parent)} loops back to this class; not embedded", None
        elif parent is not None and parent not in self.ff.classes:
            note, parent = f"parent {hx(cls.parent)} is not in the .fields; its bytes are padding", None
        p = self.layout(parent) if parent is not None else None
        parent_size = p.size if p else 0
        if number in self.skeletons:
            return self.skeleton_layout(number, cls, p, parent_size, note)
        used: set[str] = {"base"}

        comps = [f for f in cls.fields if f.is_component]
        plain = [f for f in cls.fields if not f.is_component]
        # Components first claim their members; a field crossing an edge is omitted.
        components = []
        comp_members: dict[int, F.Field] = {}
        inside: set[int] = set()
        omitted: list[Omitted] = []
        for c in sorted(comps, key=lambda f: (f.offset, f.line)):
            if any(o.offset <= c.offset < o.end for o in comps if o is not c and o.line < c.line):
                continue   # nested or overlapping component: handled by the placement below
            members_of = [f for f in plain if c.offset <= f.offset < c.end]
            for f in members_of:
                inside.add(id(f))
            comp_members[id(c)] = c
            sub_used: set[str] = set()
            ok_members, sub_omitted = self.place(
                [f for f in members_of if f.end <= c.end], 0, c.type.length, sub_used, base=c.offset)
            sub_omitted += [Omitted(f, f"crosses the component's end ({hx(c.end)})")
                            for f in members_of if f.end > c.end]
            align = max([m.align for m in ok_members], default=1)
            raw = bool(ok_members) and (c.type.length % align or c.offset % align)
            components.append((c, ok_members if not raw else [], sub_omitted, align if not raw else 1))
        # Components and plain fields together, in offset order.
        top: list[F.Field] = [c for c, *_ in components] + [f for f in plain if id(f) not in inside]
        members, top_omitted = self.place_with_components(top, parent_size, used, components)
        omitted += top_omitted
        comp_structs = []
        for c, ms, sub_omitted, align in components:
            m = next((m for m in members if m.field is c), None)
            if m is None:
                omitted.extend(sub_omitted)
                continue
            if ms:
                comp_structs.append((m.cpp_type, c.type.length, ms, sub_omitted))
            else:
                omitted.extend(sub_omitted)
        end = max([m.offset + m.size for m in members], default=parent_size)
        align = max([m.align for m in members] + [p.align if p else 1])
        size = -(-end // align) * align or 1   # an empty struct has sizeof 1 (_empty)
        lay = Layout(self.struct_names[number], cls, p.struct if p else None, parent_size,
                     members, comp_structs, omitted, size, align, note)
        self.layouts[number] = lay
        return lay

    def skeleton_layout(self, number: int, cls: F.Class, p: Layout | None, parent_size: int,
                        note: str | None) -> Layout:
        """Parent as base, then the rest of the class table's size as one
        opaque array: nothing of the body is known (decls-format.md)."""
        k = self.skeletons[number]
        members = []
        if k.size > parent_size:
            members.append(Member(parent_size, k.size - parent_size, 1, f"std::uint8_t[{hx(k.size - parent_size)}]",
                                  "unk", None, [f"Not understood yet: bytes {hx(parent_size)} to {hx(k.size)}."]))
        elif k.size < parent_size:
            note = (note + "; " if note else "") + f"size {hx(k.size)} is smaller than its parent's ({hx(parent_size)})"
        size = max(k.size, parent_size, 1)
        align = p.align if p else 1
        size = -(-size // align) * align
        lay = Layout(self.struct_names[number], cls, p.struct if p else None, parent_size,
                     members, [], [], size, align, note)
        self.layouts[number] = lay
        return lay

    def place_with_components(self, top, parent_size, used, components):
        info = {id(c): (ms, align) for c, ms, _, align in components}
        members, omitted = [], []
        cursor = parent_size
        for f in sorted(top, key=lambda f: (f.offset, f.line)):
            if f.is_component:
                ms, align = info[id(f)]
                if f.offset % align:
                    omitted.append(Omitted(f, f"misaligned component at {hx(f.offset)}"))
                    continue
                if f.offset < cursor:
                    omitted.append(Omitted(f, "overlaps the parent's bytes or a previous field"))
                    continue
                name = field_name(f.name) if f.name else f"unk_{hx(f.offset)}"
                if not name or name in used:
                    name = f"{name or 'unk'}_{hx(f.offset)}"
                used.add(name)
                cpp = f"Component_{hx(f.offset)}" if ms else f"std::uint8_t[{hx(f.type.length)}]"
                doc = ([f.description] if f.description else []) + [
                    f"Offset {hx(f.offset)}, component({hx(f.type.length)})" + (f" \"{f.name}\"" if f.name else "") + "."]
                members.append(Member(f.offset, f.type.length, align, cpp, name, f, doc))
                cursor = f.end
            else:
                ms, om = self.place([f], cursor, None, used, prior=members)
                members += ms
                omitted += om
                if ms:
                    cursor = f.end
        return members, omitted

    # Output.
    def sig_type(self, t: D.TypeRef, ret: bool) -> str | None:
        """C++ spelling of a signature type that classes.h can name (builtins,
        .fields enums, class structs); None for a types.yaml type (declared
        after classes.h) or anything else."""
        structs = set(self.struct_names.values())
        enums = set(self.enum_names.values())
        if t.array is not None:
            return None
        if t.pointers:
            if t.base == "void":
                cpp = "void"
            elif t.base in D.SCALARS:
                cpp = D.SCALARS[t.base][0]
            elif t.base in structs or t.base in enums:
                cpp = t.base
            else:
                return None
            for _ in range(t.pointers):
                cpp = f"Luna::Ptr32<{cpp}>"
            return cpp
        if t.base == "void":
            return "void" if ret else None
        if t.base == "bool":
            return "bool"
        if t.base in D.SCALARS:
            return D.SCALARS[t.base][0]
        if t.base in enums:
            return t.base
        return None

    def chain_names(self, number: int) -> set[str]:
        """C++ names a class and its parents already use (fields, components, constants)."""
        used = {"Parent", "Impl", "Super", "kClassNumber", "kVtableSlots"}
        for n in dict.fromkeys([number] + self.ff.chain(number)):
            lay = self.layouts.get(n)
            if not lay:
                continue
            used.update(m.name for m in lay.members)
            used.update(cpp for cpp, *_ in lay.components)
            vt = self.vtables.get(n)
            if vt:
                used.update(f"kSlot{x}" for x in vt.names.values())
        return used

    def plan_members(self) -> None:
        """Which classes get which member functions. Call after the layouts."""
        def build(name, sig, status, slot, descriptor, owner, doc, where):
            params, ok = [], True
            for prm in sig.params[1:]:
                cpp = self.sig_type(prm.type, False)
                if cpp is None:
                    ok = False
                    break
                params.append((cpp, prm.name))
            ret = self.sig_type(sig.ret, True)
            if not ok or ret is None:
                self.member_notes.setdefault(owner, []).append(
                    f"{name}: not a member: its signature uses a type classes.h cannot name ({where}).")
                return None
            return MemberFn(name, ret, params, status, slot, descriptor, owner, doc)

        for number, vt in sorted(self.vtables.items()):
            lay = self.layouts.get(number)
            if not lay:
                continue
            for slot, sig in sorted(vt.signatures.items()):
                name = vt.names[slot]
                if sig.params[0].type.base != lay.struct:
                    raise ValueError(f"vtable {hx(number)} slot {slot}: self must be {lay.struct}*")
                if name in self.chain_names(number):
                    raise ValueError(f"vtable {hx(number)} slot {slot}: '{name}' is already a member name")
                m = build(name, sig, vt.status, slot, None, number, "", f"vtable {hx(number)} slot {slot}")
                if m:
                    self.members.setdefault(number, []).append(m)
        by_name = {lay.struct: n for n, lay in self.layouts.items()}
        for f in self.functions:
            if not f.cls or f.status == "unknown" or f.signature is None or f.slot is not None or f.glue:
                continue
            number = by_name.get(f.cls)
            if number is None:
                continue
            lay = self.layouts[number]
            self_t = f.signature.params[0].type
            if self_t.base != lay.struct or self_t.pointers != 1:
                self.member_notes.setdefault(number, []).append(
                    f"{f.name}: not a member: takes {self_t.spelling} as self "
                    f"(call Functions::{f.cls}::{f.name}).")
                continue
            taken = self.chain_names(number) | {x.name for x in self.members.get(number, [])}
            if f.name in taken:
                self.member_notes.setdefault(number, []).append(
                    f"{f.name}: not a member: the name is already used in the class.")
                continue
            m = build(f.name, f.signature, f.status, None, f"Functions::{f.cls}::{f.name}", number, f.doc,
                      f"Functions::{f.cls}::{f.name}")
            if m:
                self.members.setdefault(number, []).append(m)
        # Impl: every class whose chain introduces virtual members, if the class
        # table's vtables can be read (global ClassTable_Vtables).
        if "ClassTable_Vtables" not in self.global_names:
            return
        for number in self.layouts:
            chain = list(dict.fromkeys([number] + self.ff.chain(number)))
            virt = [m for n in reversed(chain) for m in self.members.get(n, []) if m.slot is not None]
            if virt:
                self.impl[number] = virt

    def emit_member_decls(self, lay: Layout, out: list[str]) -> None:
        number = lay.cls.number
        ms = self.members.get(number, [])
        impl = self.impl.get(number, [])
        notes = self.member_notes.get(number, [])
        if not (ms or impl or notes):
            return
        s = lay.struct
        for m in ms:
            out.append("")
            doc = [m.doc] if m.doc else []
            if m.slot is not None:
                doc.append(f"Virtual (game vtable slot {m.slot}, +{hx(4 * m.slot)}): runs the object's own "
                           f"implementation, as a C++ virtual call does. One class's implementation: "
                           f"<Class>::Impl::{m.name}(obj), or Super::{m.name}(this) for the parent's.")
            else:
                doc.append(f"Calls {m.descriptor} with this object as self.")
            doc.append(f"Status: {m.status}. Defined in members.h (included by functions.h).")
            out.extend(doc_comment(doc, "    "))
            named = "LUNA_NAMED " if m.status == "named" else ""
            args = ", ".join(f"{t} {n}" for t, n in m.params)
            out.append(f"    {named}{m.ret} {m.name}({args});")
        if impl:
            out.append("")
            out.append(f"    /// This class's own implementations of its virtual functions (its game vtable,")
            out.append(f"    /// from the class table), like {s}::F() in C++.")
            out.append("    struct Impl {")
            for m in impl:
                named = "LUNA_NAMED " if m.status == "named" else ""
                rest = "".join(f", {t} {n}" for t, n in m.params)
                out.append(f"        {named}static {m.ret} {m.name}(Luna::Ptr32<{s}> self{rest});")
                out.append(f"        {named}static {m.ret} {m.name}({s}* self{rest});")
            out.append("    };")
        parent = lay.cls.parent
        if impl and parent is not None and parent in self.impl:
            out.append("    /// The parent's implementations: Super::F(this) runs the parent's version of F.")
            out.append(f"    using Super = {lay.parent}::Impl;")
        for note in notes:
            out.append(f"    // {note}")

    def members_h(self) -> str:
        """members.h: the definitions of the member functions classes.h declares."""
        ns = self.namespace
        out = [
            "// Generated by tools/headergen/headergen.py. Do not edit: the members come from",
            "// decls/<game>/ (vtable 'signatures', functions with 'class'), regenerate.",
            f"// Game: {self.title}.",
            "//",
            "// Definitions of the member functions declared in classes.h. Included at the end",
            "// of functions.h: a mod that calls a member includes functions.h (or game.h).",
            "",
            f"#ifndef LUNA_GAMES_{ns}_MEMBERS_H",
            f"#define LUNA_GAMES_{ns}_MEMBERS_H",
            "",
            "#include <cstdint>",
            "",
            "#include <luna/luna.h>",
            f"#include <luna/games/{self.game_dir}/classes.h>",
            f"#include <luna/games/{self.game_dir}/functions.h>",
            f"#include <luna/games/{self.game_dir}/globals.h>",
            "",
            "// Members of named declarations are LUNA_NAMED; defining them is not a use.",
            "#pragma GCC diagnostic push",
            "#pragma GCC diagnostic ignored \"-Wdeprecated-declarations\"",
            "",
            f"namespace Luna::Games::{ns} {{",
            "",
        ]
        if self.impl:
            out += [
                "namespace detail {",
                "/// Vtable address of a class, from the class table (0 if unknown).",
                "inline std::uint32_t class_vtable(std::uint32_t number) {",
                "    auto table = ::Luna::GlobalPtr<Globals::ClassTable_Vtables>();",
                "    constexpr std::uint32_t count = sizeof(Globals::ClassTable_Vtables::Type) / 4;",
                "    return table && number < count ? (*table)[number] : 0;",
                "}",
                "}  // namespace detail",
                "",
            ]
        for number in sorted(self.layouts):
            s = self.layouts[number].struct
            for m in self.members.get(number, []):
                params = ", ".join(f"{t} {n}" for t, n in m.params)
                fwd = "".join(f", {n}" for _, n in m.params)
                out.append(f"inline {m.ret} {s}::{m.name}({params}) {{")
                if m.slot is not None:
                    sig = f"{m.ret}(Luna::Ptr32<{s}>" + "".join(f", {t}" for t, _ in m.params) + ")"
                    out.append(f"    auto self = ::Luna::AddressOf(*this);")
                    out.append(f"    return ::Luna::detail::SlotCall<{sig}>::at(::Luna::detail::read_word(self.address()), "
                               f"{m.slot}, self{fwd});")
                else:
                    out.append(f"    return ::Luna::Call<{m.descriptor}>(::Luna::AddressOf(*this){fwd});")
                out.append("}")
            for m in self.impl.get(number, []):
                rest = "".join(f", {t} {n}" for t, n in m.params)
                fwd = "".join(f", {n}" for _, n in m.params)
                sig = f"{m.ret}(Luna::Ptr32<{s}>" + "".join(f", {t}" for t, _ in m.params) + ")"
                out.append(f"inline {m.ret} {s}::Impl::{m.name}(Luna::Ptr32<{s}> self{rest}) {{")
                out.append(f"    return ::Luna::detail::SlotCall<{sig}>::at(detail::class_vtable({hx(number)}), "
                           f"{m.slot}, self{fwd});")
                out.append("}")
                out.append(f"inline {m.ret} {s}::Impl::{m.name}({s}* self{rest}) {{")
                out.append(f"    return {m.name}(::Luna::AddressOf(*self){fwd});")
                out.append("}")
        out += ["", f"}}  // namespace Luna::Games::{ns}", "", "#pragma GCC diagnostic pop", "",
                f"#endif  // LUNA_GAMES_{ns}_MEMBERS_H"]
        return "\n".join(out) + "\n"

    def emit_members(self, members: list[Member], start: int, indent: str, out: list[str]) -> None:
        cursor = start
        for m in members:
            if m.offset > cursor:
                out.append(f"{indent}std::uint8_t _pad_{hx(cursor)}[{hx(m.offset - cursor)}];")
            out.extend(doc_comment(m.doc, indent))
            if m.cpp_type.startswith("std::uint8_t["):
                out.append(f"{indent}std::uint8_t {m.name}[{hx(m.size)}];")
            else:
                out.append(f"{indent}{m.cpp_type} {m.name};")
            cursor = m.offset + m.size

    def emit_class(self, lay: Layout, out: list[str]) -> None:
        cls = lay.cls
        k = self.skeletons.get(cls.number)
        if k:
            doc = [f"Class {hx(cls.number)}, skeleton (decls/types.yaml, status {k.status}): no .fields entry; "
                   f"size {hx(k.size)} and parent from the class table"
                   + (f", parent {hx(cls.parent)}." if cls.parent is not None else ", no parent.")]
            if k.doc:
                doc.append(k.doc)
        else:
            doc = [f"Class {hx(cls.number)}" + (f" \"{cls.name}\"" if cls.name else " (unnamed in the .fields)")
                   + (f", parent {hx(cls.parent)}." if cls.parent is not None else ", no parent.")]
        if cls.label:
            doc.append(f"Editor label: {cls.label}.")
        if lay.note:
            doc.append(f"Note: {lay.note}.")
        out.extend(doc_comment(doc, ""))
        out.append(f"struct {lay.struct}" + (f" : {lay.parent}" if lay.parent else "") + " {")
        out.append(f"    static constexpr std::uint32_t kClassNumber = {hx(cls.number)};")
        if lay.parent:
            out.append(f"    using Parent = {lay.parent};")
        vt = self.vtables.get(cls.number)
        if vt:
            out.append(f"    /// Entries in this class's game vtable (decls/types.yaml, status {vt.status}).")
            out.append(f"    static constexpr std::uint32_t kVtableSlots = {vt.slots};")
            for slot, name in sorted(vt.names.items()):
                out.append(f"    /// Vtable slot introduced by this class (+{hx(4 * slot)}).")
                out.append(f"    static constexpr std::uint32_t kSlot{name} = {slot};")
        for cpp, size, ms, _ in lay.components:
            out.append("")
            out.append(f"    struct {cpp} {{")
            self.emit_members(ms, 0, "        ", out)
            end = ms[-1].offset + ms[-1].size if ms else 0
            if end < size:
                out.append(f"        std::uint8_t _pad_{hx(end)}[{hx(size - end)}];")
            out.append("    };")
        out.append("")
        self.emit_members(lay.members, lay.parent_size, "    ", out)
        end = lay.members[-1].offset + lay.members[-1].size if lay.members else lay.parent_size
        if lay.members and end < lay.size:
            out.append(f"    std::uint8_t _pad_{hx(end)}[{hx(lay.size - end)}];  // explicit tail padding")
        omitted = sorted(lay.omitted + [o for *_, om in lay.components for o in om],
                         key=lambda o: (o.field.offset, o.field.line))
        if omitted:
            out.append("")
            for o in omitted:
                f = o.field
                out.append(f"    // Omitted [{hx(f.offset)}, {f.type.spelling}]"
                           + (f" \"{f.name}\"" if f.name else "") + f": {o.reason} (.fields line {f.line}).")
        if not lay.members and not lay.parent:
            out.append("    std::uint8_t _empty[1];  // no field known yet")
        self.emit_member_decls(lay, out)
        out.append("};")
        # Checks.
        s = lay.struct
        for cpp, size, ms, _ in lay.components:
            out.append(f"static_assert(sizeof({s}::{cpp}) == {hx(size)}, \"{s}::{cpp} size\");")
            for m in ms:
                out.append(f"static_assert(offsetof({s}::{cpp}, {m.name}) == {hx(m.offset)}, "
                           f"\"{s}::{cpp}::{m.name}\");")
        for m in lay.members:
            out.append(f"static_assert(offsetof({s}, {m.name}) == {hx(m.offset)}, \"{s}::{m.name}\");")
        out.append(f"static_assert(sizeof({s}) == {hx(lay.size)}, \"{s} size\");")
        out.append("")

    def emit_enum(self, e: F.Enum, out: list[str]) -> None:
        name = self.enum_names[e.name]
        out.extend(doc_comment([f"{'Flags' if e.flags else 'Enum'} {e.name} : {e.size_spelling} "
                                f"(.fields line {e.line})."], ""))
        out.append(f"enum class {name} : {ENUM_BASE[e.size]} {{")
        seen = set()
        for entry, value, line in e.entries:
            n = entry_name(entry)
            if n in seen:
                out.append(f"    // Omitted {entry} = {value}: name repeated (.fields line {line}).")
                continue
            seen.add(n)
            out.append(f"    {n} = {hx(value) if value >= 0 else value},")
        out.append("};")
        if e.flags:
            out.append(f"LUNA_FLAGS({name})")
        out.append("")

    def generate(self) -> str:
        order: list[int] = []
        seen: set[int] = set()

        def visit(n: int) -> None:
            if n in seen or n not in self.ff.classes:
                return
            seen.add(n)
            p = self.ff.classes[n].parent
            if p is not None and p != n and n not in self.ff.chain(p):
                visit(p)
            order.append(n)

        for cls in sorted(self.ff.classes.values(), key=lambda c: c.number):
            visit(cls.number)
        layouts = [self.layout(n) for n in order]
        self.plan_members()

        out = [
            "// Generated by tools/headergen/headergen.py from ReLunacy's .fields. Do not edit:",
            "// fix the .fields upstream (ReLunacy), bump the submodule, then regenerate.",
            f"// Source: {self.source}",
            f"// Game: {self.title}.",
            "//",
            "// One struct per class: the settings data of a class object, at the game's",
            "// offsets. Classes missing from the .fields are skeletons from decls/<game>/types.yaml:",
            "// parent and size from the class table, body opaque (docs/decls-format.md).",
            "//",
            "// offsets. A class's parent is its C++ base class; fields that cannot be placed are",
            "// listed as \"Omitted\" with the reason (see docs/headergen.md).",
            "",
            f"#ifndef LUNA_GAMES_{self.namespace}_CLASSES_H",
            f"#define LUNA_GAMES_{self.namespace}_CLASSES_H",
            "",
            "#include <cstddef>",
            "#include <cstdint>",
            "#include <type_traits>",
            "",
            "#include <luna/decl.h>",
            "#include <luna/types.h>",
            "",
            "// offsetof on a class with a base class: supported by GCC and Clang for",
            "// single, non-virtual inheritance (docs/headergen.md).",
            "#if defined(__GNUC__)",
            "#pragma GCC diagnostic push",
            "#pragma GCC diagnostic ignored \"-Winvalid-offsetof\"",
            "#endif",
            "",
            f"namespace Luna::Games::{self.namespace} {{",
            "",
        ]
        for e in self.ff.enums.values():
            self.emit_enum(e, out)
        out.append("/// Class numbers of the classes declared in the .fields, and of the skeletons.")
        out.append("enum class ClassNumber : std::uint32_t {")
        for lay in sorted(layouts, key=lambda l: l.cls.number):
            out.append(f"    {lay.struct} = {hx(lay.cls.number)},")
        out.append("};")
        out.append("")
        for lay in layouts:
            self.emit_class(lay, out)
        out.append(f"}}  // namespace Luna::Games::{self.namespace}")
        out.append("")
        out.append("#if defined(__GNUC__)")
        out.append("#pragma GCC diagnostic pop")
        out.append("#endif")
        out.append("")
        out.append(f"#endif  // LUNA_GAMES_{self.namespace}_CLASSES_H")
        return "\n".join(out) + "\n"


REFLECT_KIND = {"u8": "U8", "u16": "U16", "u32": "U32", "s32": "S32", "float": "F32", "bool": "Bool",
                "ref": "Handle", "reflist": "RefList", "ptr": "Ptr", "text": "Id", "sound": "Id",
                "effect": "Id", "mobyclass": "Id", "enum": "Enum", "component": "Bytes"}


def reflect_fields(lay: Layout) -> list[tuple[int, int, str, str, str]]:
    """(offset, size, kind, name, type) of a layout's own known fields, in
    offset order; component members expanded as "component.member". The
    opaque bytes of skeletons are not fields."""
    comps = {cpp: ms for cpp, _, ms, _ in lay.components}
    out = []
    for m in lay.members:
        if m.field is None:
            continue
        if m.cpp_type in comps:
            for s in comps[m.cpp_type]:
                out.append((m.offset + s.offset, s.size, REFLECT_KIND[s.field.type.kind], f"{m.name}.{s.name}",
                            s.field.type.spelling))
        else:
            out.append((m.offset, m.size, REFLECT_KIND[m.field.type.kind], m.name, m.field.type.spelling))
    return out


def classinfo_h(gen: "Generator", game: str) -> str:
    """luna/games/<game>/classinfo.h: the field table of luna/reflect.h."""
    ns = gen.namespace
    numbers = sorted(gen.ff.classes)
    layouts = [gen.layout(n) for n in numbers]
    out = [
        "// Generated by tools/headergen/headergen.py from ReLunacy's .fields. Do not edit:",
        "// fix the .fields upstream (ReLunacy), bump the submodule, then regenerate.",
        f"// Source: {gen.source}",
        f"// Game: {gen.title}.",
        "//",
        "// The classes of classes.h as data, for the RE helpers (luna/reflect.h,",
        f"// luna/games/{game}/re.h): each class's own fields with their offset, size,",
        "// kind and name. Same layout as classes.h: omitted fields are not here either.",
        "",
        f"#ifndef LUNA_GAMES_{ns}_CLASSINFO_H",
        f"#define LUNA_GAMES_{ns}_CLASSINFO_H",
        "",
        "#include <luna/reflect.h>",
        "",
        f"namespace Luna::Games::{ns}::ClassInfo {{",
        "",
        "using K = ::Luna::Reflect::Kind;",
        "",
        "inline constexpr ::Luna::Reflect::Field kFields[] = {",
    ]
    rows = []
    first = 0
    for lay in layouts:
        fields = reflect_fields(lay)
        for off, size, kind, name, spelling in fields:
            out.append(f"    {{{hx(off)}, {hx(size)}, K::{kind}, \"{name}\", \"{spelling}\"}},")
        parent = hx(lay.cls.parent) if lay.cls.parent is not None else "::Luna::Reflect::kNoClass"
        rows.append(f"    {{{hx(lay.cls.number)}, {parent}, {hx(lay.size)}, \"{lay.struct}\", "
                    f"{first}, {len(fields)}}},")
        first += len(fields)
    if first == 0:
        out.append("    {0, 0, K::Bytes, \"\", \"\"},   // no field: keeps the array non-empty")
    out += ["};", "", "inline constexpr ::Luna::Reflect::Class kClasses[] = {"] + rows + [
        "};", "",
        "inline constexpr ::Luna::Reflect::Table kTable{kClasses, sizeof kClasses / sizeof kClasses[0], kFields};",
        "", f"}}  // namespace Luna::Games::{ns}::ClassInfo", "",
        f"#endif  // LUNA_GAMES_{ns}_CLASSINFO_H"]
    return "\n".join(out) + "\n"


def source_line(path: str) -> str:
    rel = os.path.relpath(path, ROOT)
    head = os.path.join(ROOT, "external", "relunacy")
    rev = "unknown"
    try:
        import subprocess
        rev = subprocess.run(["git", "-C", head, "rev-parse", "--short", "HEAD"], capture_output=True,
                             text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        pass
    return f"{rel} (ReLunacy {rev})"


def known_from(gen: Generator) -> D.Known:
    """The C++ names classes.h declares, for the decls/ types and clashes.
    Call after gen.generate() (which lays out every class)."""
    return D.Known(
        enums={gen.enum_names[e.name]: e.size for e in gen.ff.enums.values()},
        classes={lay.struct: (lay.size, lay.align) for lay in gen.layouts.values()},
        class_names={lay.struct for lay in gen.layouts.values()},
        class_numbers=set(gen.fields_numbers))


def class_generator(game: str, classes_dir: str = CLASSES_DIR, source: str | None = None,
                    decls_dir: str | None = None) -> Generator:
    info = GAMES[game]
    path = os.path.join(classes_dir, info["fields"])
    ff = F.load(path)
    names = load_names(os.path.join(NAMES_DIR, f"{game}.csv"), ff)
    d, _ = D.load(decls_dir or os.path.join(ROOT, "decls", game))   # errors: reported by generate_game
    gen = Generator(ff, info["namespace"], info["title"], source or source_line(path), names, d.classes,
                    d.vtables, d.functions, d.globals)
    gen.game_dir = game
    return gen


def generate_game(game: str, classes_dir: str = CLASSES_DIR, source: str | None = None,
                  decls_dir: str | None = None) -> dict[str, str]:
    """Every header of the game, by file name. Raises D.DeclsError if decls/
    has errors (tools/declslint reports the same ones)."""
    gen = class_generator(game, classes_dir, source, decls_dir)
    out = {"classes.h": gen.generate(), "classinfo.h": classinfo_h(gen, game), "members.h": gen.members_h()}
    d, issues = D.load(decls_dir or os.path.join(ROOT, "decls", game))
    if issues:
        raise D.DeclsError(issues)
    info = GAMES[game]
    out.update(declsgen.DeclsGenerator(d, known_from(gen), info["namespace"], info["title"]).generate())
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--game", choices=sorted(GAMES), action="append",
                    help="game to generate (default: all)")
    ap.add_argument("--out", default=os.path.join(ROOT, "sdk", "include", "luna", "games"))
    ap.add_argument("--check", action="store_true", help="fail if the committed headers differ")
    args = ap.parse_args(argv)
    stale = False
    for game in args.game or sorted(GAMES):
        try:
            headers = generate_game(game)
        except D.DeclsError as e:
            print(e, file=sys.stderr)
            print(f"headergen: decls/{game} has errors; nothing written", file=sys.stderr)
            return 1
        for name, text in headers.items():
            stale |= write_or_check(os.path.join(args.out, game, name), text, args.check)
    return 1 if stale else 0


def write_or_check(path: str, text: str, check: bool) -> bool:
    """Write the header, or with check compare it; True if it is stale."""
    if check:
        try:
            with open(path, encoding="utf-8") as fh:
                current = fh.read()
        except OSError:
            current = None
        if current != text:
            print(f"headergen: {os.path.relpath(path, ROOT)} is out of date; "
                  f"run tools/headergen/headergen.py", file=sys.stderr)
            return True
        return False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    print(f"headergen: wrote {os.path.relpath(path, ROOT)}")
    return False


if __name__ == "__main__":
    sys.exit(main())
