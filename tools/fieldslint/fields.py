"""Strict reader for ReLunacy's .fields files (shared by fieldslint and headergen).

The grammar is ReLunacy's own (external/relunacy, ReLunacy.Engine/Assets/
LevelElements/ClassFields.cs, `Parse` and `TypeOf`, unchanged up to the pinned commit 0165d20):

    enum Name : u32 { Entry = 1; }       flags Name : u8 { Bit = 0x1; }
    class 0xNUMBER Name : 0xPARENT
    {
        [offset, type] Name = "description";
        [offset, type, runtime, default 256] Name = "description";
        icon Name;   size 0x44;   label "Wait";
    }

ReLunacy's reader is lenient: it skips lines it cannot read, lets a repeated
class or field replace the earlier one, and takes any unknown type word for an
enum. This reader accepts the same files but records every such case as a
`Problem` (with its line), so the lint can report it. It never changes what
ReLunacy would understand from a valid file.
"""

from __future__ import annotations

import dataclasses
import re

# ClassFields.ReferenceKinds
REFERENCE_KINDS = ("Moby", "Path", "Volume", "Clue", "Controller", "Scent", "Area", "Pod")

# ClassFields.TypeOf: fixed-size types -> (kind, length)
SCALAR_TYPES = {
    "u8": ("u8", 1), "u16": ("u16", 2), "u32": ("u32", 4), "s32": ("s32", 4),
    "float": ("float", 4), "f32": ("float", 4),
    "bool": ("bool", 1), "bool32": ("bool", 4),
    "text": ("text", 4), "sound": ("sound", 4), "effect": ("effect", 4),
    "mobyclass": ("mobyclass", 4), "ref": ("ref", 4),
}

ENUM_SIZES = {"u8": 1, "u16": 2, "u32": 4}


@dataclasses.dataclass
class Problem:
    line: int
    rule: str
    message: str


@dataclasses.dataclass
class FieldType:
    kind: str             # u8 u16 u32 s32 float bool text sound effect mobyclass
                          # ref reflist ptr component enum
    length: int
    name: str | None      # ref/reflist kind, ptr pointee, enum name
    spelling: str         # as written in the file


@dataclasses.dataclass
class Field:
    owner: int
    offset: int
    type: FieldType
    name: str
    description: str
    runtime: bool
    default: str | None
    line: int

    @property
    def end(self) -> int:
        return self.offset + self.type.length

    @property
    def is_component(self) -> bool:
        return self.type.kind == "component"


@dataclasses.dataclass
class Enum:
    name: str
    flags: bool
    size: int
    size_spelling: str
    entries: list[tuple[str, int, int]]   # name, value, line
    line: int


@dataclasses.dataclass
class Class:
    number: int
    name: str
    parent: int | None
    line: int
    fields: list[Field] = dataclasses.field(default_factory=list)
    icon: str | None = None
    size: int | None = None
    label: str | None = None


@dataclasses.dataclass
class FieldsFile:
    path: str
    header: list[str]
    enums: dict[str, Enum]
    classes: dict[int, Class]             # first declaration of each number
    class_decls: list[Class]              # every declaration, in file order
    problems: list[Problem]

    def chain(self, number: int) -> list[int]:
        """The class and its declared ancestors, nearest first; stops at a loop
        or an undeclared parent (ClassFields.Chain without the game registry)."""
        chain = [number]
        current = number
        while True:
            cls = self.classes.get(current)
            if cls is None or cls.parent is None or cls.parent in chain:
                return chain
            current = cls.parent
            chain.append(current)


def parse_number(text: str) -> int | None:
    """ClassFields.TryNumber: 0x-prefixed hex or a decimal integer."""
    text = text.strip()
    try:
        if text[:2].lower() == "0x":
            return int(text[2:], 16) if re.fullmatch(r"[0-9A-Fa-f]+", text[2:]) else None
        return int(text, 10) if re.fullmatch(r"[+-]?[0-9]+", text) else None
    except ValueError:
        return None


def unquote(text: str) -> str:
    """ClassFields.Unquote."""
    text = text.strip().rstrip(";").strip()
    if len(text) >= 2 and text[0] == '"' and text[-1] == '"':
        text = text[1:-1]
    return text.replace("\\n", "\n").replace('\\"', '"').replace("\\\\", "\\")


def parse_type(text: str) -> FieldType | None:
    """ClassFields.TypeOf, except that an unknown word stays an enum name to be
    checked once the whole file is read. None: ReLunacy would skip the field."""
    if text in SCALAR_TYPES:
        kind, length = SCALAR_TYPES[text]
        return FieldType(kind, length, None, text)
    if text.startswith("ptr ") and text[4:].strip():
        return FieldType("ptr", 4, text[4:].strip(), text)
    if text in REFERENCE_KINDS:
        return FieldType("ref", 4, text, text)
    if text.endswith(" list"):
        listed = text[:-5].strip()
        if listed == "ref" or listed in REFERENCE_KINDS:
            return FieldType("reflist", 4, None if listed == "ref" else listed, text)
    if text.startswith("component(") and text.endswith(")"):
        size = parse_number(text[10:-1])
        if size is not None:
            return FieldType("component", size, None, text)
    if not text or not (text[0].isalpha() or text[0] == "_"):
        return None
    return FieldType("enum", 4, text, text)


def parse(text: str, path: str = "<fields>") -> FieldsFile:
    out = FieldsFile(path, [], {}, {}, [], [])
    problem = lambda line, rule, msg: out.problems.append(Problem(line, rule, msg))
    current_enum: Enum | None = None
    current_class: Class | None = None
    header = True

    for lineno, raw in enumerate(text.split("\n"), start=1):
        line = raw.strip()
        comment = line.startswith("#") or line.startswith("//")
        if header:
            if comment:
                out.header.append(line)
                continue
            header = False
            if not line:
                continue
        if comment or not line or line == "{":
            continue
        if line == "}":
            current_enum = current_class = None
            continue
        if line.endswith("{"):
            line = line[:-1].rstrip()

        if line.startswith("enum ") or line.startswith("flags "):
            flags = line[0] == "f"
            name, _, size = line[6 if flags else 5:].partition(":")
            name, size = name.strip(), size.strip() or "u32"
            if size not in ENUM_SIZES:
                problem(lineno, "syntax", f"enum {name}: size '{size}' is not u8, u16 or u32 "
                                          f"(ReLunacy reads it as u32)")
            if name in out.enums:
                problem(lineno, "duplicate-enum",
                        f"enum {name} already declared at line {out.enums[name].line} "
                        f"(ReLunacy keeps the later one)")
            current_class = None
            current_enum = Enum(name, flags, ENUM_SIZES.get(size, 4), size, [], lineno)
            out.enums[name] = current_enum
            continue

        if line.startswith("class "):
            rest = line[6:].strip()
            parent = None
            colon = rest.rfind(" : ")
            if colon >= 0:
                parent = parse_number(rest[colon + 3:])
                if parent is None:
                    problem(lineno, "syntax", f"parent '{rest[colon + 3:].strip()}' is not a number "
                                              f"(ReLunacy keeps it as part of the name)")
                else:
                    rest = rest[:colon].strip()
            number_text, _, name = rest.partition(" ")
            number = parse_number(number_text)
            current_enum = None
            if number is None:
                problem(lineno, "syntax", f"class number '{number_text}' is not a number "
                                          f"(ReLunacy ignores the class and its fields)")
                current_class = None
                continue
            current_class = Class(number, name.strip(), parent, lineno)
            out.class_decls.append(current_class)
            if number in out.classes:
                first = out.classes[number]
                problem(lineno, "duplicate-class",
                        f"class 0x{number:X} already declared at line {first.line} "
                        f"(ReLunacy merges both into one)")
            else:
                out.classes[number] = current_class
            continue

        if current_enum is not None:
            name, eq, value_text = line.partition("=")
            value = parse_number(value_text.rstrip(";").strip()) if eq else None
            if not name.strip() or value is None:
                problem(lineno, "syntax", f"enum {current_enum.name}: unreadable entry '{line}' "
                                          f"(ReLunacy skips it)")
                continue
            current_enum.entries.append((name.strip(), value, lineno))
            continue

        if current_class is not None and line.startswith("icon "):
            current_class.icon = line[5:].rstrip(";").strip() or None
            continue
        if current_class is not None and line.startswith("size "):
            size = parse_number(line[5:].rstrip(";"))
            if size is None:
                problem(lineno, "syntax", f"unreadable size '{line}' (ReLunacy skips it)")
            current_class.size = size
            continue
        if current_class is not None and line.startswith("label "):
            current_class.label = unquote(line[6:])
            continue

        if current_class is not None and line.startswith("["):
            close = line.find("]")
            if close < 0:
                problem(lineno, "syntax", "field without ']' (ReLunacy skips it)")
                continue
            head = [h.strip() for h in line[1:close].split(",")]
            offset = parse_number(head[0]) if head else None
            if len(head) < 2 or offset is None:
                problem(lineno, "syntax", f"field head '[{line[1:close]}]' needs an offset and a type "
                                          f"(ReLunacy skips it)")
                continue
            ftype = parse_type(head[1])
            if ftype is None:
                problem(lineno, "unknown-type", f"type '{head[1]}' cannot be read (ReLunacy skips the field)")
                continue
            runtime, default = False, None
            for extra in head[2:]:
                if extra.lower() == "runtime":
                    runtime = True
                elif extra.lower().startswith("default "):
                    default = extra[8:].strip() or None
                else:
                    problem(lineno, "syntax", f"unknown field attribute '{extra}' (ReLunacy ignores it)")
            rest = line[close + 1:].strip()
            name, eq, desc = rest.partition("=")
            if eq:
                name, description = name.strip(), unquote(desc)
            else:
                name, description = rest.rstrip(";").strip(), ""
            current_class.fields.append(
                Field(current_class.number, offset, ftype, name, description, runtime, default, lineno))
            continue

        where = f"class 0x{current_class.number:X}" if current_class else "top level"
        problem(lineno, "syntax", f"unrecognised line at {where}: '{line}' (ReLunacy ignores it)")

    # An enum's size is known once the whole file is read (ClassFields.Parse, last loop).
    for cls in out.class_decls:
        for f in cls.fields:
            if f.type.kind == "enum" and f.type.name in out.enums:
                f.type.length = out.enums[f.type.name].size
    return out


def load(path: str) -> FieldsFile:
    with open(path, encoding="utf-8") as fh:
        return parse(fh.read(), path)
