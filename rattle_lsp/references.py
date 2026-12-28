"""Find references provider — locate all usages of a symbol in a file."""

from __future__ import annotations

from lsprotocol.types import Location, Position, Range

from rattle_lsp._source import Lines, word_at
from rattle_lsp._utils import IDENT_RE
from rattle_lsp.definition import _build_index


def get_references(
    text: str,
    uri: str,
    line: int,
    character: int,
    include_declaration: bool = True,
) -> list[Location]:
    """Return all references to the symbol at *line*:*character*.

    When *include_declaration* is False, declaration sites (fn, struct,
    let bindings, etc.) are excluded from the results.
    """
    lines = Lines(text)
    cursor = lines.offset(line, character)
    if cursor is None:
        return []
    start, end = word_at(text, cursor)
    word = text[start:end]

    # The declarations to leave out
    declared: set[tuple[int, int]] = set()
    if not include_declaration:
        declared = set(_build_index(text).get(word, []))

    locations: list[Location] = []
    for m in IDENT_RE.finditer(text):
        place = lines.position(m.start())
        if m["name"] == word and place not in declared:
            row, column = place
            locations.append(
                Location(
                    uri=uri,
                    range=Range(
                        start=Position(line=row, character=column),
                        end=Position(line=row, character=column + len(word)),
                    ),
                )
            )

    return locations
