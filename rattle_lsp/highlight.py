"""Document highlight provider — highlight all occurrences of a symbol."""

from __future__ import annotations

from lsprotocol.types import DocumentHighlight, DocumentHighlightKind, Position, Range

from rattle_lsp._uses import uses


def get_document_highlights(text: str, line: int, character: int) -> list[DocumentHighlight]:
    """Return all highlights for the symbol at *line*:*character*.

    These are the places that references gives, the declaration included.
    """
    found = uses(text, line, character)
    if found is None:
        return []
    word, places = found
    return [
        DocumentHighlight(
            range=Range(
                start=Position(line=row, character=column),
                end=Position(line=row, character=column + len(word)),
            ),
            kind=DocumentHighlightKind.Text,
        )
        for row, column in places
    ]
