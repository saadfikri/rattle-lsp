"""Find references provider — locate all usages of a symbol in a file."""

from __future__ import annotations

from lsprotocol.types import Location, Position, Range

from rattle_lsp._uses import uses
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
    found = uses(text, line, character)
    if found is None:
        return []
    word, places = found

    # The declarations to leave out
    declared: set[tuple[int, int]] = set()
    if not include_declaration:
        declared = set(_build_index(text).get(word, []))

    return [
        Location(
            uri=uri,
            range=Range(
                start=Position(line=row, character=column),
                end=Position(line=row, character=column + len(word)),
            ),
        )
        for row, column in places
        if (row, column) not in declared
    ]
