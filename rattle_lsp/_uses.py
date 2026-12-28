"""Where the name under the cursor is used in a file, for references and highlights.

It reads the text and knows no types. Where rename can tell what the name belongs to, these are the
places that it would change: the calls of ``A::new`` and not those of ``B::new``. Where it cannot
tell, they are all the places of the word. What strings and comments say is no use of a name, but
for ``{name}`` in the string of a macro such as ``println!``.
"""

from __future__ import annotations

import re

from rattle_lsp._source import Lines, code_only, word_at
from rattle_lsp.rename import _NAME, _same_name, names_of


def uses(text: str, line: int, character: int) -> tuple[str, list[tuple[int, int]]] | None:
    """The name at *line*:*character*, and the line and column of each of its places in order.

    None in a string or a comment, and where there is no name.
    """
    lines = Lines(text)
    cursor = lines.offset(line, character)
    if cursor is None:
        return None
    start, end = word_at(text, cursor)
    word = text[start:end]
    if re.fullmatch(_NAME, word) is None:
        return None
    if text[start - 1 : start] == "'":  # a lifetime or a label
        lifetimes = [m.end() - len(word) for m in re.finditer(rf"'{word}(?!\w)", code_only(text))]
        return (word, [lines.position(at) for at in lifetimes]) if start in lifetimes else None
    same = _same_name(text, line, character)
    if same is not None:
        return word, same[2]
    names = names_of(text, word)
    # `places` leaves out attributes, which name items too: `#[keyed_by(Key)]`
    in_code = {m.start() for m in re.finditer(rf"(?<![\w']){word}(?!\w)", names.code)}
    places = sorted(in_code.union(names.places()))
    return (word, [lines.position(at) for at in places]) if start in places else None
