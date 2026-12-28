"""Folding range provider — collapse blocks, comments and contract clauses."""

from __future__ import annotations

import re

from lsprotocol.types import FoldingRange, FoldingRangeKind

from rattle_lsp._source import Brackets, Lines, code_only, zones

_USE_RE = re.compile(r"^[ \t]*use ", re.MULTILINE)


def get_folding_ranges(text: str) -> list[FoldingRange]:
    """Compute folding ranges for Rattle source *text*.

    Folds:
    - Brace-delimited blocks ``{ ... }``
    - Consecutive single-line comment runs ``// ...``
    - Import groups ``use ...;``

    What a string or a comment says is none of these.
    """
    ranges: list[FoldingRange] = []
    code = code_only(text)
    brackets = Brackets(code)
    lines = Lines(text)
    for m in re.finditer("{", code):
        close = brackets.close(m.start())
        start, end = lines.position(m.start())[0], lines.position(close)[0]
        if close < len(code) and end > start:
            ranges.append(
                FoldingRange(start_line=start, end_line=end, kind=FoldingRangeKind.Region)
            )

    comments = set()
    for start, _ in zones(text)[1]:
        line = lines.position(start)[0]
        if text.startswith("//", start) and not text[lines.starting(line) : start].strip():
            comments.add(line)
    imports = {lines.position(m.end())[0] for m in _USE_RE.finditer(code)}
    for found, kind in (
        (comments, FoldingRangeKind.Comment),
        (imports, FoldingRangeKind.Imports),
    ):
        for start in sorted(found):
            if start - 1 not in found and start + 1 in found:
                end = start + 1
                while end + 1 in found:
                    end += 1
                ranges.append(FoldingRange(start_line=start, end_line=end, kind=kind))

    return ranges
