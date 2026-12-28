"""Go to definition provider: where the name under the cursor is declared, in the same file.

It reads the text and knows no types. ``A::new`` goes to the ``new`` of ``A``, and ``a.get()`` to
the ``get`` of the type of ``a`` where the text says that type. Where it does not say it, each
``get`` of this file is offered. For a type of another file there is only what an
``impl<X> T for X`` of this file gives to every type.
"""

from __future__ import annotations

import re

from lsprotocol.types import Location, Position, Range

from rattle_lsp._scope import InFunctions, binding_of, parameter_of
from rattle_lsp._source import Block, Lines, _last_name, code_only, word_at
from rattle_lsp.rename import _NAME, _RESERVED, _Names
from rattle_lsp.semantic_tokens import _KEYWORDS, _TYPES

# Matches declarations: fn/struct/trait/impl/mod/const/type/enum <name>
_DECL_RE = re.compile(
    r"\b(?:pub\s+)?(?:fn|struct|trait|impl|mod|const|type|enum)\s+"
    r"(?P<name>[A-Za-z_][A-Za-z0-9_]*)"
)

# What a name can follow where a `{` comes after it: `if safe {`, `match spec {`, `mod pin {`
_BEFORE_A_NAME_RE = re.compile(
    r"\b(?:if|match|in|while|mod|struct|enum|union|trait|impl|for)$|[=!&|+/(,-]$"
)

# Matches let bindings: let [mut] <name>
_LET_RE = re.compile(r"\blet\s+(?:mut\s+)?(?P<name>[A-Za-z_][A-Za-z0-9_]*)")


def _build_index(text: str) -> dict[str, list[tuple[int, int]]]:
    """Build a simple name -> [(line, col)] index of all declarations and ``let`` bindings."""
    index: dict[str, list[tuple[int, int]]] = {}
    code, lines = code_only(text), Lines(text)
    for pattern in (_DECL_RE, _LET_RE):
        for m in pattern.finditer(code):
            index.setdefault(m["name"], []).append(lines.position(m.start("name")))
    return index


def get_definitions(text: str, uri: str, line: int, character: int) -> list[Location]:
    """The places that may declare the name at *line*:*character*; several if it is unclear."""
    lines = Lines(text)
    cursor = lines.offset(line, character)
    if cursor is None:
        return []
    start, end = word_at(text, cursor)
    word = text[start:end]
    if re.fullmatch(_NAME, word) is None or word in _KEYWORDS or word == "_":
        return []
    names = _Names(text, word)
    return [
        Location(
            uri=uri,
            range=Range(
                start=Position(*lines.position(at)),
                end=Position(*lines.position(at + len(word))),
            ),
        )
        for at in sorted(set(_declarations(names, start)))
    ]


def _is_a_word_of_the_language(names: _Names, at: int) -> bool:
    """Is ``spec``, ``pin`` or ``u8`` at *at* what the language means by it, and no name?"""
    after = names.code[at + len(names.word) :][:200].lstrip()
    if names.word in _TYPES or re.fullmatch(r"[iuf]\d+x\d+", names.word):
        return not after.startswith("(") and not _variable(names, at)
    if names.word not in _RESERVED or names.word == "main":
        return False
    before = names.code[max(0, at - 200) : at].rstrip()
    if after.startswith("{") and _BEFORE_A_NAME_RE.search(before):
        return False
    return re.match(r"[{*]|(?!(?:as|if|in|else)\b)[A-Za-z_]", after) is not None


def _declarations(names: _Names, at: int) -> list[int]:
    word, code = names.word, names.code
    if at in names.defined:
        return [at]
    if at not in names.places():
        return _in_attribute(names, at)
    before = code[max(0, at - 200) : at].rstrip()
    after = code[at + len(word) : at + len(word) + 200].lstrip()
    if at not in names.in_code:  # `{word}` in a format string
        return _variable(names, at) or _parameter(names, at) or _items(names, at)
    if before.endswith("$"):  # what the pattern of a macro calls `$x:expr`
        given = [m.start(1) for m in re.finditer(rf"\$\s*({word})\s*:(?!:)", code[: at + 200])]
        return [place for place in given if place <= at][-1:]
    if before.endswith("macro_rules!") or re.match(r"!(?!=)", after):
        return [m.start(1) for m in re.finditer(rf"\bmacro_rules!\s*({word})\b", code)]
    if before.endswith("::"):
        return _in_path(names, before[:-2].rstrip(), at)
    if before.endswith(".") and not before.endswith(".."):
        receiver = before[:-1].rstrip()
        if after.startswith(("(", "::")):
            return _method(names, receiver, at)
        return _field(names, receiver, at)
    fields = _fields(names)
    if at in [place for _, place in fields]:
        return [at]
    if re.match(r":(?!:)", after) and before.endswith(("{", ",")):
        owner = _literal_type(names, at)
        if owner is not None:
            return [
                place
                for name, place in fields
                if name == owner
                or (name.endswith(f"::{owner}") and _is_used(names, name.split("::")[0], owner))
            ]
    if _is_a_word_of_the_language(names, at):
        return []
    found = _parameter(names, at)
    if found:
        return found
    if word[0].isupper():  # in a pattern this is a constant or a variant
        return _items(names, at) or _seen_variants(names, at) or _variable(names, at)
    return _variable(names, at) or _items(names, at)


def _parameter(names: _Names, at: int) -> list[int]:
    found = parameter_of(names.code, names.brackets, names.word, at)
    return [] if found is None else [found]


def _variable(names: _Names, at: int) -> list[int]:
    found = binding_of(names.code, names.brackets, names.word, at)
    return [] if found is None else [found]


def _is_used(names: _Names, path: str, name: str) -> bool:
    """Does a ``use`` bring *name* from what *path*, a regular expression, matches?"""
    return names._says(
        rf"\buse\s[^;]*\b(?:{path})\s*::\s*(?:\*|{name}\b|\{{[^;]*(?:\*|\b{name}\b))"
    )


def _in_attribute(names: _Names, at: int) -> list[int]:
    """The item that an attribute is given, as in ``#[keyed_by(Key)]``."""
    before = names.code[max(0, at - 200) : at]
    found = re.search(rf"#!?\[\s*({_NAME})\s*\([^\]]*$", before)
    if (
        found is None
        or found[1] in ("cfg", "cfg_attr", "repr")
        or not names.code.startswith(names.word, at)
    ):
        return []
    items = _items(names, at)
    if found[1] != "derive":
        return items
    return [item for item in items if re.search(r"\btrait\s+$", names.code[:item][-200:])]


def _items(names: _Names, at: int, path: str = "") -> list[int]:
    """The items of this name that *at* sees, and are no members of an ``impl`` or a ``trait``.

    *path* is ``crate``, ``self``, ``super`` or ``super::super`` where that stands before the
    name. An item of another module is seen where a ``use`` of this file brings it.
    """
    named = rf"(?<!')\b(?:fn|struct|enum|union|trait|mod)\s+({names.word})\b"
    valued = rf"(?<!['*])(?<!\braw )\b(?:type|const|static)\s+(?:mut\s+)?({names.word})\s*[:=;<]"
    items = [
        m
        for item in (named, valued)
        for m in re.finditer(item, names.code)
        if m.start(1) not in names.defined
    ]
    if at in [m.start(1) for m in items]:
        return [at]
    modules = {opening: name for name, opening in names._bodies("mod")}
    around = _modules_around(names, modules, at)
    if path.endswith("super"):
        around = around[path.count("super") :]
    elif path == "crate":
        around = around[-1:]
    if not around:
        return []  # the parent of this file
    in_functions = InFunctions(names.code, names.brackets)
    seen: list[tuple[int, int]] = []  # the start of the block that it is in, and its place
    brought = []
    for m in items:
        block = names.brackets.around(m.start())
        if m.start() in in_functions:
            if not path and block is not None and block < at < names.brackets.close(block):
                seen.append((block, m.start(1)))
            continue
        module = _modules_around(names, modules, m.start())[0]
        if module == around[0]:
            seen.append((-1, m.start(1)))
        elif not path:
            called = [modules[module]] if module in modules else []
            called += ["super", "crate"] if module in around else []
            if called and _is_used(names, "|".join(called), names.word):
                brought.append(m.start(1))
    if not seen:
        return brought
    innermost = max(seen)[0]
    return [place for block, place in seen if block == innermost]


def _modules_around(names: _Names, modules: dict[int, str], at: int) -> list[int]:
    """Where each ``mod name { .. }`` around *at* opens, the innermost first; -1 for the file."""
    found = []
    opening = names.brackets.around(at)
    while opening is not None:
        if opening in modules:
            found.append(opening)
        opening = names.brackets.around(opening)
    return [*found, -1]


def _variants(names: _Names, enum: str | None = None) -> list[int]:
    openings = {opening for name, opening in names._bodies("enum") if enum is None or name == enum}
    return [
        at
        for at in names.in_code
        if names.brackets.around(at) in openings
        and names.code[:at].rstrip()[-1:] in ("{", ",", "]")
    ]


def _seen_variants(names: _Names, at: int) -> list[int]:
    """The variants that need no ``E::``: the one that *at* declares, or those of a ``use E::*``."""
    if at in _variants(names):
        return [at]
    here = names._type_here(at)
    return [
        place
        for enum in {name for name, _ in names._bodies("enum")}
        if _is_used(names, f"{enum}|Self" if enum == here else enum, names.word)
        for place in _variants(names, enum)
    ]


def _fields(names: _Names) -> list[tuple[str, int]]:
    """The type, or the variant as ``E::V``, and the place of each field of this name."""
    field = re.compile(rf"(?<!\w){names.word}\s*:(?!:)")
    found = []
    for name, opening in names._bodies("struct|enum|union"):
        for m in field.finditer(names.code, opening, names.brackets.close(opening)):
            around = names.brackets.around(m.start())
            variant = ""
            if around is not None and around != opening:
                variant = "::" + _last_name(names.code[max(0, around - 200) : around])
            found.append((name + variant, m.start()))
    return found


def _literal_type(names: _Names, at: int) -> str | None:
    """``X`` or ``E::V`` where *at* is directly in the braces of ``X { .. }`` or ``E::V { .. }``."""
    opening = names.brackets.around(at)
    if opening is None or names.code[opening] != "{":
        return None
    path = names._without_arguments(names.code[max(0, opening - 200) : opening].rstrip())
    found = re.search(rf"(?:({_NAME})\s*::\s*)?({_NAME})$", path)
    if found is None:
        return None
    first, last = (
        (names._type_here(at) or "") if name == "Self" else name for name in found.groups()
    )
    if first and any(name == first for name, _ in names._bodies("enum")):
        return f"{first}::{last}"
    return last


def _all_members(names: _Names) -> list[int]:
    return [at for block in names.blocks for name, at in block.members if name == names.word]


def _members(names: _Names, type_name: str, at: int | None = None) -> list[int]:
    """The members of this name of a type or trait.

    The ``X`` of ``impl<X> T for X`` is no type, but for ``self`` and ``Self`` in it, where *at* is.
    """
    ours = [
        block
        for block in names.blocks
        if block.type_name == type_name
        and (not block.for_any or (at is not None and block.start <= at < block.end))
    ]
    return _of_blocks(names, ours)


def _of_blocks(names: _Names, ours: list[Block]) -> list[int]:
    """The members in *ours*, or else those that their traits give without the impl saying so."""
    given = {block.trait_name for block in ours if block.trait_name}
    traits = [
        block
        for block in names.blocks
        if block.type_name in given and block.trait_name == block.type_name
    ]
    for some in (ours, traits):
        found = [at for block in some for name, at in block.members if name == names.word]
        if found:
            return found
    return []


def _maybe_members(names: _Names, type_name: str) -> list[int]:
    """What the member may be where no ``impl`` for *type_name* itself has it."""
    if (  # another name of a type here, or a parameter that stands for one
        type_name in names.aliases
        or names._is_pointer(type_name)
        or names._says(rf"\b{type_name}\s*:(?!:)")
    ):
        return _all_members(names)
    return _of_blocks(names, [block for block in names.blocks if block.for_any])


def _in_path(names: _Names, path: str, at: int) -> list[int]:
    path = names._without_arguments(path)
    found = re.search(rf"({_NAME})$", path)
    if found is None:  # `<A as T>::new`
        return _all_members(names)
    if found[1] in ("crate", "self", "super"):
        supers = re.search(r"(?:\bsuper\s*::\s*)+super$", path)
        return _items(names, at, supers[0] if supers else found[1])
    is_self = found[1] == "Self"
    type_name = names._type_here(at) if is_self else found[1]
    if type_name is None or type_name in ("core", "alloc", "std"):
        return []
    known = _members(names, type_name, at if is_self else None) or _variants(names, type_name)
    if known:
        return known
    for name, opening in names._bodies("mod"):
        if name == type_name:
            return _items(names, opening + 1, "self")
    return _maybe_members(names, type_name)


def _receiver_type(names: _Names, receiver: str, at: int) -> str | None:
    found = re.search(rf"(?<![\w.)\]?])({_NAME})$", receiver)
    if found is None:
        return None
    return names._type_here(at) if found[1] == "self" else names._type_of(found[1], at)


def _method(names: _Names, receiver: str, at: int) -> list[int]:
    type_name = _receiver_type(names, receiver, at)
    if type_name is None:
        return _all_members(names)
    is_self = re.search(r"(?<!\w)self$", receiver) is not None
    return _members(names, type_name, at if is_self else None) or _maybe_members(names, type_name)


def _field(names: _Names, receiver: str, at: int) -> list[int]:
    fields = _fields(names)
    type_name = _receiver_type(names, receiver, at)
    known = [place for name, place in fields if name == type_name]
    if known:
        return known
    return [place for _, place in fields] if names._is_our_field(receiver, at) else []
