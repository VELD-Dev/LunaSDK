"""Strict reader for decls/<game>/ (format: docs/decls-format.md).

Shared by tools/declslint (the lint) and tools/headergen (the headers).
load() reads the three YAML files into dataclasses and reports every problem
it finds as an Issue instead of stopping at the first; check() then resolves
types against the .fields names and lays out structs; check_symbols()
compares the declarations with one symbols/<game>/*.yaml file.

Nothing here knows C++ syntax beyond identifiers: the headers are written by
headergen from the resolved types.
"""

from __future__ import annotations

import dataclasses
import os
import re

import yaml

STATUSES = ("verified", "named", "unknown")
IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
UNKNOWN_NAME = re.compile(r"sub_([0-9A-F]+)")

CPP_KEYWORDS = set("""
alignas alignof and and_eq asm auto bitand bitor bool break case catch char char8_t char16_t
char32_t class compl concept const consteval constexpr constinit const_cast continue co_await
co_return co_yield decltype default delete do double dynamic_cast else enum explicit export
extern false float for friend goto if inline int long mutable namespace new noexcept not not_eq
nullptr operator or or_eq private protected public register reinterpret_cast requires return
short signed sizeof static static_assert static_cast struct switch template this thread_local
throw true try typedef typeid typename union unsigned using virtual void volatile wchar_t while
xor xor_eq
""".split())
# Names the generated headers use themselves.
RESERVED = {"Functions", "Globals", "ClassNumber", "Signature", "Type"}

# name: (C++ type, size, alignment). bool is a register value (signatures
# only); bool8/bool32 are the in-memory flags of the .fields.
SCALARS = {
    "u8": ("std::uint8_t", 1, 1), "u16": ("std::uint16_t", 2, 2),
    "u32": ("std::uint32_t", 4, 4), "u64": ("std::uint64_t", 8, 8),
    "s8": ("std::int8_t", 1, 1), "s16": ("std::int16_t", 2, 2),
    "s32": ("std::int32_t", 4, 4), "s64": ("std::int64_t", 8, 8),
    "float": ("float", 4, 4), "double": ("double", 8, 8),
    "bool8": ("std::uint8_t", 1, 1), "bool32": ("std::uint32_t", 4, 4),
    "char": ("char", 1, 1),
}
LUA_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(\.\.?[A-Za-z_][A-Za-z0-9_]*)*")
PTR_SIZE = 4   # every game pointer is 4 bytes (Luna::Ptr32)

TYPE_RE = re.compile(r"\s*([A-Za-z_][A-Za-z0-9_]*)\s*((?:\*\s*)*)(?:\[\s*(0[xX][0-9A-Fa-f]+|[0-9]+)\s*\])?\s*")
PARAM_RE = re.compile(r"\s*(.*?)\s*\b([A-Za-z_][A-Za-z0-9_]*)\s*")


@dataclasses.dataclass(frozen=True)
class Issue:
    where: str      # "decls/acit/functions.yaml: Class_SizeOf"
    message: str
    rule: str

    def __str__(self) -> str:
        return f"{self.where}: error: {self.message} [{self.rule}]"


class DeclsError(Exception):
    def __init__(self, issues: list[Issue]):
        super().__init__("\n".join(map(str, issues)))
        self.issues = issues


@dataclasses.dataclass(frozen=True)
class TypeRef:
    base: str           # scalar, void, bool, or a type name
    pointers: int = 0
    array: int | None = None

    @property
    def spelling(self) -> str:
        return self.base + "*" * self.pointers + (f"[{self.array:#x}]" if self.array is not None else "")


@dataclasses.dataclass
class Param:
    type: TypeRef
    name: str


@dataclasses.dataclass
class Signature:
    ret: TypeRef
    params: list[Param]


@dataclasses.dataclass
class Function:
    name: str                       # C++ name inside its class, if any
    cls: str | None                 # ClassNumber name of the owning class
    status: str
    signature: Signature | None     # None: raw
    hookable: bool
    doc: str
    evidence: str
    aliases: list[str]
    slot: int | None = None         # vtable slot this function fills
    classes: list[int] = dataclasses.field(default_factory=list)   # ... in these classes' vtables
    lua: str | None = None          # the Lua function it implements (tolua++ binding)
    glue: bool = False              # ... as the binding's glue (a lua_CFunction), not its native

    @property
    def symbol(self) -> str:
        """Name in the symbol files and in the descriptor's kName."""
        return f"{self.cls}::{self.name}" if self.cls else self.name


@dataclasses.dataclass
class Global:
    name: str
    status: str
    type: TypeRef
    doc: str
    evidence: str

    @property
    def symbol(self) -> str:
        return self.name


@dataclasses.dataclass
class Enum:
    name: str
    status: str
    size: int
    flags: bool
    entries: list[tuple[str, int]]
    doc: str
    evidence: str


@dataclasses.dataclass
class StructField:
    offset: int
    type: TypeRef
    name: str
    doc: str


@dataclasses.dataclass
class Struct:
    name: str
    status: str
    size: int
    fields: list[StructField]
    doc: str
    evidence: str
    align: int = 1      # set by check()


@dataclasses.dataclass
class Skeleton:
    """A class of the game's class table with no .fields entry (phase 3)."""
    number: int
    name: str                       # generated Class_0xNNN unless proven
    status: str
    parent: int | None
    size: int
    doc: str
    evidence: str


@dataclasses.dataclass
class Vtable:
    """The vtable of a class (.fields class or skeleton): its slot count and
    the names of the slots it introduces."""
    cls: int
    status: str
    slots: int
    names: dict[int, str]
    doc: str
    evidence: str
    # Signatures of named slots (the object first, as `self`): these slots
    # become member functions of the class (docs/decls-format.md, Vtables).
    signatures: dict[int, Signature] = dataclasses.field(default_factory=dict)


@dataclasses.dataclass
class Decls:
    game: str
    directory: str
    functions: list[Function]
    globals: list[Global]
    enums: list[Enum]
    structs: list[Struct]
    classes: list[Skeleton] = dataclasses.field(default_factory=list)
    vtables: list[Vtable] = dataclasses.field(default_factory=list)


@dataclasses.dataclass
class Known:
    """C++ names generated from the .fields, for type resolution and clashes."""
    enums: dict[str, int]                   # C++ enum name -> size
    classes: dict[str, tuple[int, int]]     # class struct name -> (size, align)
    class_names: set[str]                   # ClassNumber enumerators
    class_numbers: set[int] = dataclasses.field(default_factory=set)   # .fields classes only


def parse_type(text: str) -> TypeRef | None:
    m = TYPE_RE.fullmatch(text)
    if not m:
        return None
    array = int(m.group(3), 0) if m.group(3) else None
    return TypeRef(m.group(1), m.group(2).count("*"), array)


def parse_signature(text: str) -> Signature | None:
    """'RET (TYPE name, ...)'; None if it does not parse."""
    m = re.fullmatch(r"\s*(.+?)\s*\((.*)\)\s*", text)
    if not m:
        return None
    ret = parse_type(m.group(1))
    if ret is None or ret.array is not None:
        return None
    params: list[Param] = []
    body = m.group(2).strip()
    if body:
        for part in body.split(","):
            pm = PARAM_RE.fullmatch(part)
            if not pm or not pm.group(1):
                return None
            t = parse_type(pm.group(1))
            if t is None:
                return None
            params.append(Param(t, pm.group(2)))
    return Signature(ret, params)


def _int(value) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value, 0)
        except ValueError:
            return None
    return None


class _Reader:
    def __init__(self, directory: str, rel: str):
        self.directory = directory
        self.rel = rel
        self.issues: list[Issue] = []

    def issue(self, where: str, message: str, rule: str) -> None:
        self.issues.append(Issue(where, message, rule))

    def file(self, name: str, keys: tuple[str, ...]) -> dict:
        path = os.path.join(self.directory, name)
        where = f"{self.rel}/{name}"
        if not os.path.exists(path):
            return {k: [] for k in keys}
        try:
            with open(path, encoding="utf-8") as fh:
                data = yaml.load(fh, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader)) or {}
        except yaml.YAMLError as e:
            self.issue(where, f"YAML: {e}".replace("\n", " "), "syntax")
            return {k: [] for k in keys}
        if not isinstance(data, dict):
            self.issue(where, "expected a mapping at the top level", "syntax")
            return {k: [] for k in keys}
        game = os.path.basename(self.directory)
        if data.get("game") != game:
            self.issue(where, f"'game' must be '{game}', the directory name", "game")
        for k in set(data) - set(keys) - {"game"}:
            self.issue(where, f"unknown top-level key '{k}'", "unknown-key")
        out = {}
        for k in keys:
            v = data.get(k) or []
            if not isinstance(v, list) or not all(isinstance(e, dict) for e in v):
                self.issue(where, f"'{k}' must be a list of mappings", "syntax")
                v = []
            out[k] = v
        return out

    def common(self, where: str, e: dict, allowed: set[str], required: set[str]) -> tuple[str, str, str, str]:
        for k in sorted(set(e) - allowed):
            self.issue(where, f"unknown key '{k}'", "unknown-key")
        name = e.get("name")
        if not isinstance(name, str) or not IDENT.fullmatch(name) or name in CPP_KEYWORDS or name in RESERVED:
            self.issue(where, f"name {name!r} is not a valid identifier", "name")
            name = str(name)
        status = e.get("status")
        if status not in STATUSES:
            self.issue(where, f"status must be one of {', '.join(STATUSES)}", "status")
            status = "unknown"
        doc = e.get("doc", "")
        evidence = e.get("evidence", "")
        if not isinstance(doc, str) or not isinstance(evidence, str):
            self.issue(where, "doc and evidence must be strings", "syntax")
            doc, evidence = str(doc), str(evidence)
        for k in sorted(required - set(e)):
            self.issue(where, f"missing '{k}'", "missing-key")
        if status != "unknown":
            if not evidence.strip():
                self.issue(where, f"a {status} declaration needs 'evidence'", "evidence")
            if not doc.strip():
                self.issue(where, f"a {status} declaration needs 'doc'", "doc")
            if UNKNOWN_NAME.fullmatch(name):
                self.issue(where, f"a {status} declaration needs a real name, not {name}", "name")
        return name, status, doc, evidence


def load(directory: str, rel: str | None = None) -> tuple[Decls, list[Issue]]:
    """Read decls/<game>/; returns what could be read and the problems found."""
    rel = rel or os.path.join("decls", os.path.basename(directory))
    r = _Reader(directory, rel)
    fdata = r.file("functions.yaml", ("functions",))
    gdata = r.file("globals.yaml", ("globals",))
    tdata = r.file("types.yaml", ("enums", "structs", "classes", "vtables"))

    functions = []
    for i, e in enumerate(fdata["functions"]):
        where = f"{rel}/functions.yaml: {e.get('name', f'#{i}')}"
        name, status, doc, evidence = r.common(
            where, e, {"name", "class", "status", "signature", "hookable", "doc", "evidence", "aliases",
                       "slot", "classes", "lua", "glue"},
            {"name", "status", "signature"})
        cls = e.get("class")
        if cls is not None and (not isinstance(cls, str) or not IDENT.fullmatch(cls)):
            r.issue(where, f"class {cls!r} must be a class name (a ClassNumber enumerator)", "class")
            cls = None
        if cls:
            where = f"{rel}/functions.yaml: {cls}::{name}"
        text = e.get("signature")
        sig = None
        if text == "raw":
            if status != "unknown":
                r.issue(where, f"a {status} function needs a real signature, not raw", "signature")
        elif not isinstance(text, str) or (sig := parse_signature(text)) is None:
            r.issue(where, f"signature {text!r} does not parse as 'RET (TYPE name, ...)'", "signature")
        elif status == "unknown":
            r.issue(where, "an unknown function uses 'signature: raw'", "signature")
            sig = None
        hookable = e.get("hookable", False)
        if not isinstance(hookable, bool):
            r.issue(where, "'hookable' must be true or false", "syntax")
            hookable = False
        aliases = e.get("aliases") or []
        if not isinstance(aliases, list) or not all(isinstance(a, str) and UNKNOWN_NAME.fullmatch(a) for a in aliases):
            r.issue(where, "'aliases' must be a list of sub_<HEX> names", "alias")
            aliases = []
        if status == "unknown" and not UNKNOWN_NAME.fullmatch(name):
            r.issue(where, "an unknown function is named sub_<code address in hex>", "name")
        if status == "unknown" and cls:
            r.issue(where, "an unknown function has no class", "class")
        slot, in_classes = None, []
        if "slot" in e or "classes" in e:
            slot = _int(e.get("slot"))
            in_classes = [_int(c) for c in e.get("classes") or []] if isinstance(e.get("classes"), list) else []
            if slot is None or slot < 0:
                r.issue(where, "slot must be a non-negative integer", "slot")
                slot = None
            if not in_classes or None in in_classes:
                r.issue(where, "a slot function lists the class numbers whose vtable holds it ('classes')", "slot")
                in_classes = [c for c in in_classes if c is not None]
            if cls:
                r.issue(where, "a slot function has no 'class': it belongs to every class in 'classes'", "slot")
        lua = e.get("lua")
        if lua is not None and (not isinstance(lua, str) or not LUA_NAME.fullmatch(lua)):
            r.issue(where, f"lua {lua!r} must be a Lua name (module.function)", "lua")
            lua = None
        glue = e.get("glue", False)
        if not isinstance(glue, bool):
            r.issue(where, "'glue' must be true or false", "syntax")
            glue = False
        if glue and lua is None:
            r.issue(where, "a glue names the Lua function it binds ('lua')", "lua")
        functions.append(Function(name, cls, status, sig, hookable, doc, evidence, aliases, slot, in_classes,
                                  lua, glue))

    globals_ = []
    for i, e in enumerate(gdata["globals"]):
        where = f"{rel}/globals.yaml: {e.get('name', f'#{i}')}"
        name, status, doc, evidence = r.common(where, e, {"name", "status", "type", "doc", "evidence"},
                                               {"name", "status", "type"})
        t = parse_type(e["type"]) if isinstance(e.get("type"), str) else None
        if t is None:
            r.issue(where, f"type {e.get('type')!r} does not parse", "type")
            t = TypeRef("u8")
        globals_.append(Global(name, status, t, doc, evidence))

    enums = []
    for i, e in enumerate(tdata["enums"]):
        where = f"{rel}/types.yaml: {e.get('name', f'#{i}')}"
        name, status, doc, evidence = r.common(
            where, e, {"name", "status", "size", "flags", "entries", "doc", "evidence"},
            {"name", "status", "size", "entries"})
        size = e.get("size")
        if size not in (1, 2, 4):
            r.issue(where, "size must be 1, 2 or 4", "size")
            size = 4
        flags = e.get("flags", False)
        if not isinstance(flags, bool):
            r.issue(where, "'flags' must be true or false", "syntax")
            flags = False
        entries = []
        raw_entries = e.get("entries") or {}
        if not isinstance(raw_entries, dict):
            r.issue(where, "'entries' must be a mapping Name: value", "syntax")
            raw_entries = {}
        for k, v in raw_entries.items():
            value = _int(v)
            if not isinstance(k, str) or not IDENT.fullmatch(k) or k in CPP_KEYWORDS:
                r.issue(where, f"entry name {k!r} is not a valid identifier", "name")
            elif value is None or not 0 <= value < (1 << (8 * size)):
                r.issue(where, f"entry {k}: value {v!r} does not fit in {size} byte(s)", "enum-entry")
            else:
                entries.append((k, value))
        enums.append(Enum(name, status, size, flags, entries, doc, evidence))

    structs = []
    for i, e in enumerate(tdata["structs"]):
        where = f"{rel}/types.yaml: {e.get('name', f'#{i}')}"
        name, status, doc, evidence = r.common(
            where, e, {"name", "status", "size", "fields", "doc", "evidence"}, {"name", "status", "size"})
        size = _int(e.get("size"))
        if size is None or size <= 0:
            r.issue(where, "size must be a positive integer", "size")
            size = 1
        fields = []
        for j, f in enumerate(e.get("fields") or []):
            fwhere = f"{where}.{f.get('name', f'#{j}') if isinstance(f, dict) else f'#{j}'}"
            if not isinstance(f, dict):
                r.issue(fwhere, "a field is a mapping {offset, type, name}", "syntax")
                continue
            for k in sorted(set(f) - {"offset", "type", "name", "doc"}):
                r.issue(fwhere, f"unknown key '{k}'", "unknown-key")
            offset = _int(f.get("offset"))
            t = parse_type(f["type"]) if isinstance(f.get("type"), str) else None
            fname = f.get("name")
            if offset is None or offset < 0:
                r.issue(fwhere, "offset must be a non-negative integer", "syntax")
                continue
            if t is None:
                r.issue(fwhere, f"type {f.get('type')!r} does not parse", "type")
                continue
            if not isinstance(fname, str) or not IDENT.fullmatch(fname) or fname in CPP_KEYWORDS:
                r.issue(fwhere, f"field name {fname!r} is not a valid identifier", "name")
                continue
            fields.append(StructField(offset, t, fname, str(f.get("doc", ""))))
        structs.append(Struct(name, status, size, fields, doc, evidence))

    classes = []
    for i, e in enumerate(tdata["classes"]):
        number = _int(e.get("number"))
        where = f"{rel}/types.yaml: class {number:#x}" if number is not None else f"{rel}/types.yaml: classes #{i}"
        if number is None or number < 0:
            r.issue(where, "number must be a non-negative integer", "syntax")
            continue
        e = dict(e)
        if "name" not in e and e.get("status") in ("verified", "named"):
            r.issue(where, f"a {e['status']} class needs a real name, not the generated one", "name")
        e.setdefault("name", f"Class_{number:#X}".replace("0X", "0x"))
        name, status, doc, evidence = r.common(
            where, e, {"number", "name", "status", "parent", "size", "doc", "evidence"},
            {"number", "status", "size"})
        parent = _int(e["parent"]) if "parent" in e else None
        if "parent" in e and (parent is None or parent < 0):
            r.issue(where, "parent must be a class number (leave it out for none)", "syntax")
            parent = None
        size = _int(e.get("size"))
        if size is None or size <= 0:
            r.issue(where, "size must be a positive integer", "size")
            size = 1
        classes.append(Skeleton(number, name, status, parent, size, doc, evidence))

    vtables = []
    for i, e in enumerate(tdata["vtables"]):
        number = _int(e.get("class"))
        where = f"{rel}/types.yaml: vtable {number:#x}" if number is not None else f"{rel}/types.yaml: vtables #{i}"
        if number is None or number < 0:
            r.issue(where, "class must be a class number", "syntax")
            continue
        e = dict(e)
        e["name"] = "vtable"    # for common(): no name of its own
        e.setdefault("doc", f"Vtable of class {number:#x}.")   # nothing more to say unless given
        _, status, doc, evidence = r.common(where, e, {"class", "name", "status", "slots", "names", "signatures", "doc", "evidence"},
                                            {"class", "status", "slots"})
        slots = _int(e.get("slots"))
        if slots is None or slots <= 0:
            r.issue(where, "slots must be a positive integer", "slot")
            slots = 1
        names = {}
        raw = e.get("names") or {}
        if not isinstance(raw, dict):
            r.issue(where, "'names' must be a mapping slot: Name", "syntax")
            raw = {}
        for k, v in raw.items():
            n = _int(k)
            if n is None or not 0 <= n < slots:
                r.issue(where, f"slot {k!r} is not in the vtable", "slot")
            elif not isinstance(v, str) or not IDENT.fullmatch(v) or v in CPP_KEYWORDS:
                r.issue(where, f"slot name {v!r} is not a valid identifier", "name")
            else:
                names[n] = v
        sigs = {}
        raw = e.get("signatures") or {}
        if not isinstance(raw, dict):
            r.issue(where, "'signatures' must be a mapping slot: \"RET (TYPE self, ...)\"", "syntax")
            raw = {}
        for k, v in raw.items():
            n = _int(k)
            sig = parse_signature(v) if isinstance(v, str) else None
            if n is None or n not in names:
                r.issue(where, f"signature of slot {k!r}: the slot has no name here ('names')", "slot")
            elif sig is None:
                r.issue(where, f"signature of slot {n} does not parse: {v!r}", "signature")
            elif not sig.params or sig.params[0].name != "self" or sig.params[0].type.pointers != 1 \
                    or sig.params[0].type.array is not None:
                r.issue(where, f"signature of slot {n}: the object comes first, as a pointer named 'self'", "self")
            else:
                sigs[n] = sig
        vtables.append(Vtable(number, status, slots, names, doc, evidence, sigs))

    return (Decls(os.path.basename(directory), rel, functions, globals_, enums, structs, classes, vtables),
            r.issues)


@dataclasses.dataclass
class Resolved:
    """A type resolved against the declarations: C++ spelling, size, alignment."""
    cpp: str
    size: int
    align: int


class Checker:
    def __init__(self, d: Decls, known: Known, prefix: str = "", class_prefix: str | None = None):
        self.d = d
        self.known = known
        self.prefix = prefix    # qualifies game type names (unsafe.h lives in another namespace)
        # Class structs share their name with the class's function namespace
        # (Functions::Ratchet), so generated code names them fully qualified.
        self.class_prefix = prefix if class_prefix is None else class_prefix
        self.enums = {e.name: e for e in d.enums}
        self.structs = {s.name: s for s in d.structs}
        self.issues: list[Issue] = []
        self._sizes: dict[str, tuple[int, int] | None] = {}

    def issue(self, where: str, message: str, rule: str) -> None:
        self.issues.append(Issue(where, message, rule))

    def element(self, base: str, where: str, stack: tuple[str, ...]) -> Resolved | None:
        """Resolve a non-pointer, non-array type name (size known)."""
        if base in SCALARS:
            cpp, size, align = SCALARS[base]
            return Resolved(cpp, size, align)
        if base in self.enums:
            n = self.enums[base].size
            return Resolved(self.prefix + base, n, n)
        if base in self.known.enums:
            n = self.known.enums[base]
            return Resolved(self.prefix + base, n, n)
        if base in self.known.classes:
            size, align = self.known.classes[base]
            return Resolved(self.class_prefix + base, size, align)
        if base in self.structs:
            if base in stack:
                self.issue(where, f"struct {base} contains itself", "struct-cycle")
                return None
            s = self.structs[base]
            self.layout(s, stack + (base,))
            return Resolved(self.prefix + base, s.size, s.align)
        return None

    def resolve(self, t: TypeRef, where: str, context: str, stack: tuple[str, ...] = ()) -> Resolved | None:
        """context: 'return', 'param', 'global' or 'field'."""
        if t.array is not None and context in ("return", "param"):
            self.issue(where, f"{t.spelling}: no array in a signature (pass a pointer)", "type")
            return None
        if t.array is not None and t.array <= 0:
            self.issue(where, f"{t.spelling}: array length must be positive", "type")
            return None
        if t.pointers:
            pointee = t.base
            if pointee in ("void",) or pointee in SCALARS or pointee in self.enums or pointee in self.structs \
                    or pointee in self.known.enums or pointee in self.known.classes:
                cpp = "void" if pointee == "void" else (
                    SCALARS[pointee][0] if pointee in SCALARS
                    else (self.class_prefix if pointee in self.known.classes else self.prefix) + pointee)
                for _ in range(t.pointers):
                    cpp = f"Luna::Ptr32<{cpp}>"
                r = Resolved(cpp, PTR_SIZE, PTR_SIZE)
            else:
                self.issue(where, f"unknown type '{pointee}' in {t.spelling}", "unknown-type")
                return None
        elif t.base == "void":
            if context != "return":
                self.issue(where, "void is only a return type (or void*)", "type")
                return None
            return Resolved("void", 0, 1)
        elif t.base == "bool":
            if context not in ("return", "param"):
                self.issue(where, "bool is a register value: use bool8 or bool32 in memory", "type")
                return None
            return Resolved("bool", 1, 1)
        else:
            r = self.element(t.base, where, stack)
            if r is None:
                if t.base not in self.structs:
                    self.issue(where, f"unknown type '{t.base}'", "unknown-type")
                return None
        if t.array is not None:
            return Resolved(r.cpp, r.size * t.array, r.align)
        return r

    def layout(self, s: Struct, stack: tuple[str, ...] = ()) -> None:
        if s.name in self._sizes:
            return
        self._sizes[s.name] = None
        stack = stack or (s.name,)
        where = f"{self.d.directory}/types.yaml: {s.name}"
        cursor, prev, align, names = 0, None, 1, set()
        for f in sorted(s.fields, key=lambda f: f.offset):
            fwhere = f"{where}.{f.name}"
            if f.name in names:
                self.issue(fwhere, f"field name '{f.name}' repeated", "duplicate")
            names.add(f.name)
            r = self.resolve(f.type, fwhere, "field", stack)
            if r is None:
                continue
            if f.offset % r.align:
                self.issue(fwhere, f"misaligned: {f.type.spelling} (align {r.align}) at {f.offset:#x}", "misaligned")
            elif f.offset < cursor:
                self.issue(fwhere, f"overlaps '{prev}'", "overlap")
            elif f.offset + r.size > s.size:
                self.issue(fwhere, f"ends at {f.offset + r.size:#x}, past the size {s.size:#x}", "out-of-size")
            else:
                cursor, prev = f.offset + r.size, f.name
                align = max(align, r.align)
        if s.size % align:
            self.issue(where, f"size {s.size:#x} is not a multiple of the alignment {align}", "size")
        s.align = align
        self._sizes[s.name] = (s.size, align)

    def run(self) -> list[Issue]:
        d, rel = self.d, self.d.directory
        # One namespace for type names; one for function and global symbols.
        taken: dict[str, str] = {}
        for kind, names in (("enum", [e.name for e in d.enums]), ("struct", [s.name for s in d.structs])):
            for n in names:
                where = f"{rel}/types.yaml: {n}"
                if n in taken:
                    self.issue(where, f"name already used by a {taken[n]}", "duplicate")
                elif n in self.known.enums or n in self.known.classes:
                    self.issue(where, "name already used by the .fields headers (classes.h)", "clash")
                taken[n] = kind
        symbols: dict[str, str] = {}
        for f in d.functions:
            where = f"{rel}/functions.yaml: {f.symbol}"
            for n in [f.symbol] + f.aliases:
                if n in symbols:
                    self.issue(where, f"'{n}' already declared ({symbols[n]})", "duplicate")
                symbols[n] = "function"
            if f.cls and f.cls not in self.known.class_names:
                self.issue(where, f"class '{f.cls}' is not in ClassNumber", "class")
            if f.cls and f.status != "unknown" and f.signature is not None and (
                    not f.signature.params or f.signature.params[0].name != "self"
                    or not f.signature.params[0].type.pointers):
                self.issue(where, "a class function takes the object first, as a pointer named 'self'", "self")
            if f.signature is not None:
                self.resolve(f.signature.ret, where, "return")
                seen = set()
                for p in f.signature.params:
                    if p.name in seen or p.name in CPP_KEYWORDS:
                        self.issue(where, f"parameter name '{p.name}' is repeated or a keyword", "name")
                    seen.add(p.name)
                    self.resolve(p.type, f"{where}({p.name})", "param")
        # Functions with a class live in a namespace named after it; a
        # descriptor named like a type would hide that type in signatures.
        classes = {g.cls for g in d.functions if g.cls}
        type_names = set(taken) | set(self.known.enums) | set(self.known.classes)
        for x, kind in [(f, "functions") for f in d.functions if not f.cls] + [(g, "globals") for g in d.globals]:
            if x.name in classes:
                self.issue(f"{rel}/{kind}.yaml: {x.name}", "name already used by a class namespace", "clash")
            elif x.name in type_names:
                self.issue(f"{rel}/{kind}.yaml: {x.name}", "name already used by a type", "clash")
        for g in d.globals:
            where = f"{rel}/globals.yaml: {g.name}"
            if g.name in symbols:
                self.issue(where, f"'{g.name}' already declared ({symbols[g.name]})", "duplicate")
            symbols[g.name] = "global"
            self.resolve(g.type, where, "global")
        for s in d.structs:
            self.layout(s)
        numbers: set[int] = set()
        for k in d.classes:
            where = f"{rel}/types.yaml: class {k.number:#x}"
            if k.number in numbers:
                self.issue(where, "class declared twice", "duplicate")
            elif self.known.class_numbers and k.number in self.known.class_numbers:
                self.issue(where, "class is in the .fields: they describe it, not a skeleton", "clash")
            numbers.add(k.number)
        vt = {}
        for v in d.vtables:
            where = f"{rel}/types.yaml: vtable {v.cls:#x}"
            if v.cls in vt:
                self.issue(where, "vtable declared twice", "duplicate")
            elif self.known.class_numbers and v.cls not in self.known.class_numbers and v.cls not in numbers:
                self.issue(where, "class is neither a .fields class nor a skeleton", "slot")
            vt[v.cls] = v
            for n, sig in sorted(v.signatures.items()):
                self.resolve(sig.ret, f"{where} slot {n}", "return")
                seen = set()
                for p in sig.params:
                    if p.name in seen or p.name in CPP_KEYWORDS:
                        self.issue(where, f"slot {n}: parameter name '{p.name}' is repeated or a keyword", "name")
                    seen.add(p.name)
                    self.resolve(p.type, f"{where} slot {n}({p.name})", "param")
        for f in d.functions:
            if f.slot is None:
                continue
            where = f"{rel}/functions.yaml: {f.symbol}"
            for c in f.classes:
                if c not in vt:
                    self.issue(where, f"class {c:#x} has no vtable declared", "slot")
                elif f.slot >= vt[c].slots:
                    self.issue(where, f"slot {f.slot} is past the end of class {c:#x}'s vtable "
                                      f"({vt[c].slots} slots)", "slot")
        for k in d.classes:
            if k.parent is not None and self.known.class_numbers \
                    and k.parent not in numbers and k.parent not in self.known.class_numbers:
                self.issue(f"{rel}/types.yaml: class {k.number:#x}",
                           f"parent {k.parent:#x} is neither a .fields class nor a skeleton", "parent")
        return self.issues


def check(d: Decls, known: Known) -> list[Issue]:
    """Types, signatures, layouts and names (everything but the symbol files)."""
    return Checker(d, known).run()


def check_symbols(d: Decls, path: str, rel: str | None = None) -> tuple[list[Issue], set[str]]:
    """Check the declarations against one symbol file. Returns the problems and
    the names whose address is verified in that file."""
    rel = rel or path
    issues: list[Issue] = []
    with open(path, encoding="utf-8") as fh:
        data = yaml.load(fh, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader)) or {}
    entries: dict[str, dict] = {}
    for e in data.get("symbols") or []:
        if isinstance(e, dict) and isinstance(e.get("name"), str):
            if e["name"] in entries:
                issues.append(Issue(f"{rel}: {e['name']}", "symbol listed twice", "duplicate"))
            entries[e["name"]] = e
    verified = {n for n, e in entries.items() if e.get("status") == "verified"}
    for f in d.functions:
        where = f"{rel}: {f.symbol}"
        e = entries.get(f.symbol)
        if e is None:
            issues.append(Issue(where, "declared function missing from this version: mods could not call it",
                                "missing-symbol"))
            continue
        if e.get("kind") != "function":
            issues.append(Issue(where, "entry is not kind: function", "symbol-kind"))
            continue
        need = ["opd", "code", "toc"] + (["first_insn"] if f.hookable else [])
        for k in need:
            if _int(e.get(k)) is None:
                issues.append(Issue(where, f"missing '{k}'" + (" (hookable)" if k == "first_insn" else
                                                               " (needed to call it)"), "symbol-field"))
        m = UNKNOWN_NAME.fullmatch(f.name)
        if f.status == "unknown" and m and _int(e.get("code")) not in (None, int(m.group(1), 16)):
            issues.append(Issue(where, f"name says code 0x{m.group(1)}, entry says {_int(e['code']):#x}",
                                "unknown-name"))
    for g in d.globals:
        where = f"{rel}: {g.symbol}"
        e = entries.get(g.symbol)
        if e is None:
            issues.append(Issue(where, "declared global missing from this version", "missing-symbol"))
        elif e.get("kind") != "global":
            issues.append(Issue(where, "entry is not kind: global", "symbol-kind"))
        elif _int(e.get("address")) is None:
            issues.append(Issue(where, "missing 'address'", "symbol-field"))
    return issues, verified


def symbol_files(root: str, game: str) -> list[str]:
    directory = os.path.join(root, "symbols", game)
    if not os.path.isdir(directory):
        return []
    return sorted(os.path.join(directory, n) for n in os.listdir(directory) if n.endswith(".yaml"))


def check_verified(d: Decls, verified_anywhere: set[str]) -> list[Issue]:
    """A verified declaration needs a verified address in at least one version."""
    out = []
    for kind, items in (("functions", d.functions), ("globals", d.globals)):
        for x in items:
            if x.status == "verified" and x.symbol not in verified_anywhere:
                out.append(Issue(f"{d.directory}/{kind}.yaml: {x.symbol}",
                                 "verified declaration without a verified address in any version", "verified"))
    return out
