"""Document symbol provider — outline of fn, struct, trait, impl, mod, const."""

from __future__ import annotations

import re

from lsprotocol.types import (
    DocumentSymbol,
    Position,
    Range,
    SymbolKind,
)

from rattle_lsp._source import Brackets, Lines, code_only

# ---------------------------------------------------------------------------
# Declaration patterns
# ---------------------------------------------------------------------------

# A declaration that begins a line of code
_DECL_RE = re.compile(
    r"^[ \t]*"
    r"(?:(?:pub(?:\([^)\n]*\))?|unsafe|async|asm|safe|final|extern|default|const)[ \t]+)*?"
    r"(?P<keyword>fn|struct|trait|impl|mod|const|type|enum)\b"
    r"(?:(?<=impl)\s*<[^{};]{0,1000}?(?<!-)>)?"
    r"\s+(?!(?:fn|unsafe|async|_)\b)(?P<name>[A-Za-z_][A-Za-z0-9_]*)",
    re.MULTILINE,
)

_KEYWORD_TO_KIND: dict[str, SymbolKind] = {
    "fn": SymbolKind.Function,
    "struct": SymbolKind.Struct,
    "trait": SymbolKind.Interface,
    "impl": SymbolKind.Class,
    "mod": SymbolKind.Module,
    "const": SymbolKind.Constant,
    "type": SymbolKind.TypeParameter,
    "enum": SymbolKind.Enum,
}


_CONTAINERS = frozenset({"struct", "trait", "impl", "mod", "enum"})


def get_document_symbols(text: str) -> list[DocumentSymbol]:
    """Extract document symbols (outline) from Rattle source text.

    What a struct, trait, impl, mod or enum holds is attached as its ``children``. Strings and
    comments declare nothing, and the braces in them close nothing.
    """
    code = code_only(text)
    brackets = Brackets(code)
    lines = Lines(text)
    symbols: list[DocumentSymbol] = []
    # the ends of the containers that are open, and what they hold
    inside: list[tuple[int, list[DocumentSymbol]]] = []

    for m in _DECL_RE.finditer(code):
        ends = brackets.statement_end if m["keyword"] in ("const", "type") else brackets.item_end
        end = ends(code, m.end())
        symbol = DocumentSymbol(
            name=m["name"],
            kind=_KEYWORD_TO_KIND[m["keyword"]],
            range=Range(
                start=Position(line=lines.position(m.start("keyword"))[0], character=0),
                end=Position(*lines.position(end)),
            ),
            selection_range=Range(
                start=Position(*lines.position(m.start("name"))),
                end=Position(*lines.position(m.end("name"))),
            ),
        )
        while inside and inside[-1][0] <= m.start("keyword"):
            inside.pop()
        (inside[-1][1] if inside else symbols).append(symbol)
        if m["keyword"] in _CONTAINERS:
            children: list[DocumentSymbol] = []
            symbol.children = children
            inside.append((end, children))

    return symbols
