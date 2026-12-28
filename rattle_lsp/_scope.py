"""Where a variable is bound, and from where to where it can be seen.

This reads patterns, not types: parameters, ``let``, ``for``, the arms of ``match`` and closures.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from typing import NamedTuple

from rattle_lsp._source import Brackets

_LONGEST = 2000  # how far the `>` of an item can be; text that lacks it is not read to its end


class Binding(NamedTuple):
    at: int  # the offset of the name
    start: int  # the variable can be seen from here
    end: int  # to here


def function_around(code: str, brackets: Brackets, at: int) -> tuple[int, int] | None:
    """Where the innermost ``fn`` that *at* is in begins and ends, its contract included."""
    inside: list[tuple[int, int]] = []
    for m in re.compile(r"\bfn\s+\w+").finditer(code, 0, at):
        while inside and inside[-1][1] <= m.start():
            inside.pop()
        inside.append((m.end(), brackets.item_end(code, m.end())))
    while inside and inside[-1][1] <= at:
        inside.pop()
    return inside[-1] if inside else None


class InFunctions:
    """Says of many places whether each is in a function."""

    def __init__(self, code: str, brackets: Brackets) -> None:
        self._starts: list[int] = []
        self._ends: list[int] = []  # the furthest end of the functions up to each
        for m in re.finditer(r"\bfn\s+\w+", code):
            end = brackets.item_end(code, m.end())
            self._starts.append(m.end())
            self._ends.append(max(end, self._ends[-1] if self._ends else 0))

    def __contains__(self, at: int) -> bool:
        i = bisect_right(self._starts, at) - 1
        return i >= 0 and at < self._ends[i]


def bindings(code: str, brackets: Brackets, name: str, at: int) -> list[Binding]:
    """The bindings of *name* in the function around *at*, or in the whole text outside of one."""
    function = function_around(code, brackets, at)
    first, last = function or (0, len(code))
    found = _Reader(code, brackets, name, first, last)
    if function is not None:
        found.parameters()
    found.lets()
    found.loops()
    found.arms()
    found.closures()
    return found.bindings


def binding_of(code: str, brackets: Brackets, name: str, at: int) -> int | None:
    """The offset where the variable *name* that stands at *at* is bound."""
    seen = [b for b in bindings(code, brackets, name, at) if b.at == at or b.start <= at < b.end]
    return max(seen, key=lambda b: (b.at == at, b.start, b.at)).at if seen else None


def parameter_of(code: str, brackets: Brackets, name: str, at: int) -> int | None:
    """The offset of *name* in the ``<...>`` of the innermost item around *at* that declares it."""
    opening = re.compile(
        r"\b(?:(?:fn|struct|enum|union|trait|type)\s+[A-Za-z_]\w*|impl)\s*<", re.ASCII
    )
    for m in reversed(list(opening.finditer(code, 0, at + 1))):
        place = _in_generics(code, name, m.end())
        if place is not None and at < brackets.item_end(code, m.end()):
            return place
    return None


def _in_generics(code: str, name: str, start: int) -> int | None:
    """Where the ``<...>`` whose inside begins at *start* declares *name*; bounds do not count."""
    declared = re.compile(rf"\s*(?:#\[[^\]]*\]\s*)*(?:const\s+)?({name})(?!\w)")
    depth = 1
    for i in range(start, min(start + _LONGEST, len(code))):
        ch = code[i]
        if depth == 1 and (i == start or code[i - 1] == ","):
            m = declared.match(code, i)
            if m is not None:
                return m.start(1)
        depth += (ch in "<([") - (ch in ")]" or (ch == ">" and code[i - 1] != "-"))
        if depth == 0 or ch in "{;":
            return None
    return None


class _Reader:
    def __init__(self, code: str, brackets: Brackets, name: str, first: int, last: int) -> None:
        self.code = code
        self.brackets = brackets
        self.first, self.last = first, last
        # In a pattern, `name(`, `name::` and `name {` are no variables, nor is the field in `name:`
        self.name = re.compile(rf"(?<![\w.':]){name}(?!\w|\s*(?:\(|\{{|::|!|:))")
        # A name like `None` or `MAX` in a pattern is a variant or a constant, but for `let MAX = `
        self.is_constant = name[0].isupper()
        self.bindings: list[Binding] = []

    def _next(
        self,
        signs: str,
        start: int,
        end: int,
        known: dict[int, int] | None = None,
        way: str = r"\blet\b",
    ) -> int:
        """The first of *signs*, a regular expression, outside of brackets that open later.

        *known* says it for each *way* further on, so that a text is not read again for each.
        """
        on = "" if known is None else f"|(?P<way>{way})"
        pattern = re.compile(rf"(?P<sign>{signs})|[(\[{{]|[)\]}}]{on}")
        while m := pattern.search(self.code, start, end):
            if known is not None and m["way"] is not None:
                if m.start() in known:
                    return known[m.start()]
                start = m.end()
                continue
            if m["sign"] is not None or m[0] in ")]}":
                return m.start()
            start = self.brackets.close(m.start()) + 1
        return end

    def _block_end(self, at: int) -> int:
        opening = self.brackets.around(at)
        return self.last if opening is None else min(self.brackets.close(opening), self.last)

    def parameters(self) -> None:
        opening = self._after_generics(self.first)
        if self.code[opening : opening + 1] != "(":
            return
        close = self.brackets.close(opening)
        self._typed_patterns(opening + 1, close, close, self.last)

    def _after_generics(self, at: int) -> int:
        depth = 0
        while at < self.last:
            ch = self.code[at]
            if depth == 0 and ch == "(":
                return at
            depth += (ch == "<") - (ch == ">" and self.code[at - 1] != "-")
            at += 1
        return at

    def _typed_patterns(self, start: int, close: int, seen_from: int, seen_to: int) -> None:
        """``pattern: Type, pattern: Type``, where a type may hold commas in ``<...>``."""
        while start < close:
            colon = self._next(r"(?<!:):(?!:)|,", start, close)
            self._pattern(start, colon, seen_from, seen_to)
            start, depth = colon, 0
            while start < close and (depth > 0 or self.code[start] != ","):
                ch = self.code[start]
                if ch in "([{":
                    start = self.brackets.close(start)
                depth += (ch == "<") - (ch == ">" and self.code[start - 1] != "-")
                start += 1
            start += 1

    def lets(self) -> None:
        equal = r"(?<![=!<>])=(?![=>])|;"
        equals: dict[int, int] = {}
        colons: dict[int, int] = {}
        ends: dict[int, int] = {}
        conditions: dict[int, int] = {}
        bodies: dict[int, int] = {}
        following = self.last  # no pattern goes on to the next `let`
        for m in reversed(list(re.compile(r"\blet\b").finditer(self.code, self.first, self.last))):
            at, last = m.start(), self.last
            equals[at] = self._next(equal, m.end(), last, equals)
            colons[at] = min(following, self._next(rf"(?<!:):(?!:)|{equal}", m.end(), last, colons))
            ends[at] = self._next(";", m.end(), last, ends)
            conditions[at] = self._next(r"&&|\{|=>", equals[at], last, conditions)
            bodies[at] = self._next(r"\{|=>", equals[at], last, bodies)
            before = self.code[max(self.first, at - 20) : at].rstrip()
            if re.search(r"\b(?:if|while)$|&&$", before):
                # what is matched does not see it; the conditions after `&&` do
                body, end = self._what_follows(equals[at] + 1, bodies[at], at)
                seen_from = conditions[at] if self.code.startswith("&", conditions[at]) else body
                if not self.is_constant:
                    self._pattern(m.end(), colons[at], seen_from, end)
            elif not self.is_constant or self._is_alone(m.end(), colons[at], ends[at]):
                self._pattern(m.end(), colons[at], ends[at], self._block_end(at))
            following = at

    def _is_alone(self, start: int, colon: int, end: int) -> bool:
        """Is what ``let`` binds one name, and no pattern that may fail?"""
        alone = re.fullmatch(r"\s*(?:mut\s+)?\w+\s*", self.code[start:colon]) is not None
        return alone and self._next(r"\belse\s*\{", colon, end) == end

    def _what_follows(self, start: int, body: int, at: int) -> tuple[int, int]:
        """What the conditions at *at* are for: a block, or the value of an arm that they guard."""
        if self.code.startswith("{", body):
            body = self._last_block(start, body)
            close = self.brackets.close(body)
            arrow = re.compile(r"\s*=>").match(self.code, close + 1)
            if arrow is None:
                return body, close
            body = arrow.end() - 2
        return body, self._arm_end(body + 2, self._block_end(at))

    def _last_block(self, start: int, opening: int) -> int:
        """The ``{`` after what begins at *start*, where the first one that follows is *opening*.

        In ``match { .. } {``, ``if let x = match y { .. }.z() {`` and ``if let x = if y { .. }
        else { .. } {`` the first belongs to what is matched.
        """
        while re.search(
            r"^\s*$|\b(?:match|unsafe|if|else|loop)\b",
            self.code[max(start, opening - 200) : opening],
        ):
            start = self.brackets.close(opening) + 1
            after = re.compile(r"\s*(?:(\{)|else\b|[.?])").match(self.code, start)
            following = self._next("[{;,]", start, self.last)
            if after is None or not self.code.startswith("{", following):
                break
            opening = following
            if after[1]:
                break
        return opening

    def _pattern(self, start: int, end: int, seen_from: int, seen_to: int) -> None:
        """Every variable of the name in the pattern from *start* to *end*, where the text ends."""
        for m in self.name.finditer(self.code, start, end):
            self.bindings.append(Binding(m.start(), seen_from, seen_to))

    def loops(self) -> None:
        for m in re.compile(r"\bfor\b(?!\s*<)").finditer(self.code, self.first, self.last):
            into = self._next(r"\bin\b|\bfor\b|;", m.end(), self.last)
            if self.code.startswith("in", into) and not self.is_constant:
                body = self._last_block(into + 2, self._next(r"\bfor\b|[{;]", into, self.last))
                self._pattern(m.end(), into, body, self.brackets.close(body))

    def arms(self) -> None:
        if self.is_constant:
            return
        for m in re.compile(r"\bmatch\b").finditer(self.code, self.first, self.last):
            opening = self._next(r"\bmatch\b|[{;]", m.end(), self.last)
            if self.code[opening : opening + 1] != "{":
                continue
            opening = self._last_block(m.end(), opening)
            start, close = opening + 1, self.brackets.close(opening)
            while (arrow := self._next("=>", start, close)) < close:
                guard = self._next(r"\bif\b|=>", start, close)
                end = self._arm_end(arrow + 2, close)
                self._pattern(start, guard, guard, end)
                start = end

    def _arm_end(self, start: int, close: int) -> int:
        """Where the arm whose value begins at *start* ends; a block needs no comma after it."""
        block = re.compile(r"\s*(?:\{|(?:unsafe|if|match|loop|while|for)\b)").match(
            self.code, start
        )
        end = start
        while block is not None:
            opening = self._next(r"[{,]", end, close)
            if not self.code.startswith("{", opening):
                return opening
            end = self.brackets.close(self._last_block(end, opening)) + 1
            block = re.compile(r"\s*else\b").match(self.code, end)
            if block is None and re.compile(r"\s*[.?]").match(self.code, end) is None:
                return min(end, close)
        return self._next(",", end, close)  # also where `match x { .. }.y()` goes on

    def closures(self) -> None:
        opening = re.compile(r"(?:[(,=:{;&>\[]|\b(?:move|return)|^)\s*\|(?!\|)|(?<=\|)\s+\|(?!\|)")
        ends: dict[int, int] = {}  # where each closure ends if its body is no block
        for m in reversed(list(opening.finditer(self.code, self.first, self.last))):
            close = self._next(r"\|", m.end(), self.last)
            if self.code[close : close + 1] != "|":
                continue
            body = re.compile(r"\s*(?:->[^{]*)?").match(self.code, close + 1)
            begin = body.end() if body else close + 1
            end = ends[m.end() - 1] = self._next("[,;]", begin, self.last, ends, r"\|")
            if self.code[begin : begin + 1] == "{":
                end = self.brackets.close(begin)
            self._typed_patterns(m.end(), close, close, end)
