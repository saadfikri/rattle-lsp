"""Rename provider — rename all occurrences of a symbol in a file."""

from __future__ import annotations

import re

from lsprotocol.types import Position, Range, TextEdit, WorkspaceEdit

from rattle_lsp._utils import IDENT_RE, word_at_position, word_range_at

# Keywords and built-in types that cannot be renamed
_RESERVED = frozenset(
    {
        "fn",
        "let",
        "mut",
        "if",
        "else",
        "while",
        "for",
        "in",
        "return",
        "match",
        "struct",
        "trait",
        "impl",
        "mod",
        "const",
        "type",
        "enum",
        "pub",
        "use",
        "true",
        "false",
        "break",
        "continue",
        "loop",
        "as",
        "self",
        "super",
        "where",
        "async",
        "await",
        "move",
        "ref",
        "static",
        "requires",
        "ensures",
        "invariant",
        "ghost",
        "assert",
        "i8",
        "i16",
        "i32",
        "i64",
        "i128",
        "u8",
        "u16",
        "u32",
        "u64",
        "u128",
        "usize",
        "isize",
        "bool",
        "str",
        "void",
        "f32",
        "f64",
        "char",
        "String",
    }
)


def prepare_rename(text: str, line: int, character: int) -> Range | None:
    """Check if the symbol at *line*:*character* can be renamed.

    Returns the Range of the symbol if it can be renamed, or None if
    the symbol is a keyword/built-in type.
    """
    info = word_range_at(text, line, character)
    if info is None:
        return None
    word, start_col, end_col = info
    if word in _RESERVED:
        return None

    return Range(
        start=Position(line=line, character=start_col),
        end=Position(line=line, character=end_col),
    )


def get_rename_edits(
    text: str, uri: str, line: int, character: int, new_name: str
) -> WorkspaceEdit | None:
    """Compute a WorkspaceEdit that renames the symbol at *line*:*character*.

    Returns None if the symbol cannot be renamed (keyword/built-in).
    """
    word = word_at_position(text, line, character)
    if word is None or word in _RESERVED:
        return None

    # Validate new name is a valid identifier
    if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", new_name):
        return None

    edits: list[TextEdit] = []
    for i, src_line in enumerate(text.splitlines()):
        for m in IDENT_RE.finditer(src_line):
            if m.group("name") == word:
                start_col = m.start("name")
                edits.append(
                    TextEdit(
                        range=Range(
                            start=Position(line=i, character=start_col),
                            end=Position(line=i, character=start_col + len(word)),
                        ),
                        new_text=new_name,
                    )
                )

    if not edits:
        return None

    return WorkspaceEdit(changes={uri: edits})
