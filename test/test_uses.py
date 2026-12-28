"""References and highlights: strings and comments use no name, and members are told apart."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from rattle_lsp._source import code_only
from rattle_lsp._uses import uses
from rattle_lsp.highlight import get_document_highlights
from rattle_lsp.references import get_references

IMPLS = (Path(__file__).parent / "cases" / "impls.rt").read_text(encoding="utf-8")


def used(marked: str) -> str:
    """*marked* with ``^`` before each reference to the name after ``@``; highlights are the same."""
    at = marked.index("@")
    text = marked.replace("@", "")
    line = marked.count("\n", 0, at)
    column = len(marked[marked.rfind("\n", 0, at) + 1 : at].encode("utf-16-le")) // 2
    ranges = [place.range for place in get_references(text, "u", line, column)]
    assert ranges == [place.range for place in get_document_highlights(text, line, column)]
    rows = [row.encode("utf-16-le") for row in text.split("\n")]
    for place in reversed(ranges):
        row, start = place.start.line, 2 * place.start.character
        rows[row] = rows[row][:start] + "^".encode("utf-16-le") + rows[row][start:]
    return "\n".join(row.decode("utf-16-le") for row in rows)


@pytest.mark.parametrize(
    ("line", "column", "expected"),
    [(15, 16, [5, 15]), (16, 16, [10, 16]), (19, 25, [6, 19]), (19, 34, [11, 19])],
    ids=["A::new", "B::new", "a.get", "b.get"],
)
def test_members_of_two_impl_blocks(line, column, expected):
    found = get_references(IMPLS, "u", line - 1, column - 1)
    assert [place.range.start.line + 1 for place in found] == expected


@pytest.mark.parametrize(("line", "column"), [(17, 15), (18, 9)], ids=["string", "comment"])
def test_text_is_no_name(line, column):
    assert "new" in IMPLS.splitlines()[line - 1][column - 2 : column + 3]
    assert get_references(IMPLS, "u", line - 1, column - 1) == []
    assert get_document_highlights(IMPLS, line - 1, column - 1) == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ('let @x = 1; "x"; /* x */ x // x', 'let ^x = 1; "x"; /* x */ ^x // x'),
        ('let x = 1; println!("{@x} x {x:?}")', 'let ^x = 1; println!("{^x} x {^x:?}")'),
        ("let x = 1; '\U0001f600'; @x", "let ^x = 1; '\U0001f600'; ^x"),
        ("struct K; #[keyed_by(@K)] struct A(K);", "struct ^K; #[keyed_by(^K)] struct A(^K);"),
        ("use o::f; fn g() { @f(); f() }", "use o::^f; fn g() { ^f(); ^f() }"),
        ('let a = 1; @let b = 2; "let"', '^let a = 1; ^let b = 2; "let"'),
        ('use o::X; println!("{@X} X")', 'use o::^X; println!("{^X} X")'),
        ("fn f<'@a>(a: &'a u8) { 'a'; /* 'a */ a }", "fn f<'^a>(a: &'^a u8) { 'a'; /* 'a */ a }"),
        ("fn f<'@a, 'ab>(a: &'a u8, b: &'ab u8) {}", "fn f<'^a, 'ab>(a: &'^a u8, b: &'ab u8) {}"),
        ("fn f<'a>(a: &'a u8) { @a }", "fn f<'a>(^a: &'a u8) { ^a }"),
        ("use o::x; f(&'x y, @x)", "use o::^x; f(&'x y, ^x)"),
        ("let x = 1; f(&'x y, @x)", "let ^x = 1; f(&'x y, ^x)"),
        (
            "impl A { fn f() {} } impl B { fn f() {} } fn g() { h().@f() }",
            "impl A { fn ^f() {} } impl B { fn ^f() {} } fn g() { h().^f() }",
        ),
    ],
)
def test_places(text, expected):
    assert used(text) == expected


@pytest.mark.parametrize(("line", "column"), [(0, 11), (5, 0)], ids=["a sign", "past the text"])
def test_no_name(line, column):
    assert get_references("let x = 1; + 2", "u", line, column) == []


def test_crlf():
    found = get_references("let x = 1;\r\nx;\r\n// x\r\nx", "u", 1, 0)
    assert [(p.range.start.line, p.range.start.character) for p in found] == [
        (0, 4),
        (1, 0),
        (3, 0),
    ]


def test_time_grows_with_the_text():
    def best(count: int) -> float:
        text = "fn f() { let x = 1; x + x }\n" * count
        times = []
        for _ in range(3):
            start = time.perf_counter()
            get_references(text, "u", 0, 13)
            times.append(time.perf_counter() - start)
        return min(times)

    assert min(best(2000) / best(500) for _ in range(2)) < 9


@pytest.mark.parametrize(
    "text", ["fn f<'a>() { '@a'; }", "fn f<'a>() { \"'@a\"; }", "fn f<'a>() {} // '@a"]
)
def test_no_lifetime_outside_code(text):
    assert uses(text.replace("@", ""), 0, text.index("@")) is None


def test_code_only_keeps_the_ends_of_lines():
    assert code_only('a /* b\r\nc */ "d\ne" f') == "a     \r\n       \n   f"
