"""Outline, folding, colors and definition on code whose strings and comments look like code.

The files in ``cases/`` are those of rattle-foundation/vscode-rattle; lines are counted from 1 here.
"""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from rattle_lsp.definition import get_definitions
from rattle_lsp.folding import get_folding_ranges
from rattle_lsp.references import get_references
from rattle_lsp.semantic_tokens import TOKEN_TYPES, encode_tokens
from rattle_lsp.symbols import get_document_symbols

IMPLS, STRINGS, MULTILINE, MACROS = (
    (Path(__file__).parent / "cases" / f"{name}.rt").read_text(encoding="utf-8")
    for name in ("impls", "strings", "multiline", "macros")
)


def outline(text: str) -> list[tuple[str, int, int]]:
    """Name, first and last line of every symbol, the inner ones after what they are in."""
    found = []
    todo = list(get_document_symbols(text))
    while todo:
        symbol = todo.pop(0)
        found.append((symbol.name, symbol.range.start.line + 1, symbol.range.end.line + 1))
        todo = [*(symbol.children or []), *todo]
    return found


def colors(text: str) -> list[tuple[int, str, str]]:
    """Line, text and type of every token."""
    data, lines = encode_tokens(text), text.splitlines()
    found, line, column = [], 0, 0
    for i in range(0, len(data), 5):
        column = data[i + 1] + (column if data[i] == 0 else 0)
        line += data[i]
        units = lines[line].encode("utf-16-le")[2 * column : 2 * (column + data[i + 2])]
        found.append((line + 1, units.decode("utf-16-le"), TOKEN_TYPES[data[i + 3]]))
    return found


def goes_to(marked: str) -> list[str]:
    """The lines that the name after ``@`` is declared in, each with ``^`` before the name."""
    at = marked.index("@")
    text = marked.replace("@", "")
    line = marked.count("\n", 0, at)
    column = at - (marked.rfind("\n", 0, at) + 1)
    rows = text.split("\n")
    found = []
    for place in get_definitions(text, "file:///a.rt", line, column):
        row, start = rows[place.range.start.line], place.range.start.character
        found.append((row[:start] + "^" + row[start:]).strip())
    return found


class TestSharedCases:
    def test_outline_of_strings(self):
        assert outline(STRINGS) == [("greet", 1, 13), ("after", 15, 17)]

    def test_outline_of_contracts(self):
        assert outline(MULTILINE) == [("max", 3, 13), ("plus_zero", 15, 22)]

    def test_outline_of_impls(self):
        assert outline(IMPLS) == [
            ("A", 1, 1),
            ("B", 2, 2),
            ("A", 4, 7),
            ("new", 5, 5),
            ("get", 6, 6),
            ("B", 9, 12),
            ("new", 10, 10),
            ("get", 11, 11),
            ("main", 14, 20),
        ]

    def test_outline_of_macros(self):
        assert outline(MACROS) == [("use_macro", 7, 12), ("last", 14, 14)]

    def test_folding_of_strings(self):
        assert [(r.start_line + 1, r.end_line + 1) for r in get_folding_ranges(STRINGS)] == [
            (1, 13),
            (15, 17),
        ]

    def test_colors_of_strings(self):
        words = [(line, word) for line, word, kind in colors(STRINGS) if kind == "keyword"]
        assert words == [(1, "fn"), (2, "let"), (3, "let"), (4, "let"), (5, "let"), (15, "fn")]
        assert [word for _, word, kind in colors(STRINGS) if kind == "function"] == [
            "greet",
            "after",
        ]

    def test_colors_of_contracts(self):
        assert [(n, w) for n, w, kind in colors(MULTILINE) if kind in ("keyword", "function")] == [
            (3, "fn"),
            (3, "max"),
            (12, "if"),
            (12, "else"),
            (15, "fn"),
            (15, "plus_zero"),
        ]

    @pytest.mark.parametrize(
        ("line", "column", "expected"),
        [(15, 16, 5), (16, 16, 10), (19, 25, 6), (19, 34, 11)],
        ids=["A::new", "B::new", "a.get", "b.get"],
    )
    def test_definition_of_members(self, line, column, expected):
        found = get_definitions(IMPLS, "u", line - 1, column - 1)
        assert [place.range.start.line + 1 for place in found] == [expected]

    @pytest.mark.parametrize(("line", "column"), [(17, 15), (18, 9)], ids=["string", "comment"])
    def test_no_definition_in_text(self, line, column):
        assert "new" in IMPLS.splitlines()[line - 1][column - 2 : column + 3]
        assert get_definitions(IMPLS, "u", line - 1, column - 1) == []


class TestOutline:
    def test_an_item_without_braces_ends_at_its_semicolon(self):
        text = "const A: [u8; 2] = [1, 2];\ntype B = u8;\nstruct C(u8);\nfn d() {\n}\n"
        assert outline(text) == [("A", 1, 1), ("B", 2, 2), ("C", 3, 3), ("d", 4, 5)]

    @pytest.mark.parametrize(
        "clause",
        [
            "requires { a }",
            "requires* { a }",
            "ensures named { a }",
            "ghost Value = { a }",
            "ghost it: { a }",
            "total_if { a }",
            "panics_only_if { a }",
            "always { a }",
            "canceled { a }",
            "spec { a }",
            'for "x86-64-v3" { a }',
            "where T: Copy",
        ],
    )
    def test_a_clause_is_not_the_body(self, clause):
        assert outline(f"fn f<T>(a: T)\n{clause}\n{{\n}}\nfn g() {{}}") == [
            ("f", 1, 4),
            ("g", 5, 5),
        ]

    def test_a_clause_of_a_method_without_a_body(self):
        text = "trait T {\n    fn a()\n        ensures { x };\n    fn b();\n}\n"
        assert outline(text) == [("T", 1, 5), ("a", 2, 3), ("b", 4, 4)]

    @pytest.mark.parametrize(
        "head",
        ["pub(crate) fn", "unsafe fn", "pub const fn", "async fn", "impl<T: Fn() -> u8>"],
    )
    def test_words_before_the_name(self, head):
        assert outline(f"{head} name() {{\n}}") == [("name", 1, 2)]

    def test_what_is_in_an_item_of_an_item(self):
        text = "mod m {\n    impl A {\n        fn f() {\n        }\n    }\n    fn g() {}\n}"
        (m,) = get_document_symbols(text)
        assert [s.name for s in m.children] == ["A", "g"]
        assert [s.name for s in m.children[0].children] == ["f"]

    def test_what_is_in_a_function_stands_beside_it(self):
        assert [s.name for s in get_document_symbols("fn f() {\n    struct A;\n}")] == ["f", "A"]

    def test_the_end_is_after_the_last_character(self):
        ends = [
            s.range.end.character for s in get_document_symbols("const A: u8 = 1; \nfn f() {} ")
        ]
        assert ends == [16, 9]
        (t,) = get_document_symbols("trait T {\nfn a() }")
        assert t.children[0].range.end.character == 7

    def test_columns_are_in_utf_16(self):
        (f,) = get_document_symbols("/* 😀 */\nfn f() { '😀' }")
        assert (f.selection_range.start.character, f.range.end.character) == (3, 15)

    def test_an_open_brace_goes_to_the_end(self):
        assert outline("fn f() {\n    a\n") == [("f", 1, 3)]


class TestFolding:
    def test_a_brace_in_a_char_or_a_comment(self):
        text = "fn f() {\n    '}';\n    // }\n    /* } */\n    \"}\"\n}"
        assert [(r.start_line, r.end_line) for r in get_folding_ranges(text)] == [(0, 5)]

    def test_a_brace_that_nothing_closes(self):
        assert get_folding_ranges("fn f() {\n    a\n") == []


class TestColors:
    def test_a_comment_over_lines(self):
        assert colors("/* a\n   fn b */ fn") == [
            (1, "/* a", "comment"),
            (2, "   fn b */", "comment"),
            (2, "fn", "keyword"),
        ]

    def test_a_string_over_lines_and_a_raw_one(self):
        assert colors('"a\nlet" r#"b " fn"#') == [
            (1, '"a', "string"),
            (2, 'let"', "string"),
            (2, 'r#"b " fn"#', "string"),
        ]

    def test_only_a_function_name_has_modifiers(self):
        assert encode_tokens("fn f") == [0, 0, 2, 0, 0, 0, 3, 1, 2, 3]

    def test_a_char_is_no_comment(self):
        assert colors("'\"' b'x' 1") == [
            (1, "'\"'", "string"),
            (1, "b'x'", "string"),
            (1, "1", "number"),
        ]

    def test_columns_are_in_utf_16(self):
        assert colors('"😀" fn') == [(1, '"😀"', "string"), (1, "fn", "keyword")]

    def test_crlf(self):
        assert colors("/* a\r\nb */\r\nfn") == [
            (1, "/* a", "comment"),
            (2, "b */", "comment"),
            (3, "fn", "keyword"),
        ]


class TestVariables:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("fn f() { let x = 1; }\nfn g() {\nlet x = 2;\n@x }", ["let ^x = 2;"]),
            ("fn f() {\nlet x = 1;\nlet x =\n@x; }", ["let ^x = 1;"]),
            ("fn f() {\nlet x = 1;\n{ let x = 2; }\n@x }", ["let ^x = 1;"]),
            ("fn f(x: u8,\ny: B<u8, u8>, z: u8) {\n@z }", ["y: B<u8, u8>, ^z: u8) {"]),
            ("fn f(\nx: u8)\nensures { @x }\n{ }", ["^x: u8)"]),
            ("fn f<F: Fn(u8) -> u8>(\nx: F) {\n@x }", ["^x: F) {"]),
            ("fn f() {\nlet (a, mut x) = y;\n@x }", ["let (a, mut ^x) = y;"]),
            ("fn f() {\nlet P { x: a } = y;\n@a }", ["let P { x: ^a } = y;"]),
            ("fn f() {\nlet x: B<A = u8> = y;\n@x }", ["let ^x: B<A = u8> = y;"]),
            ("fn f(\nx: A) {\nif let Some(x) = y { }\n@x }", ["^x: A) {"]),
            ("fn f(x: A) {\nif let Some(x) = y {\n@x } }", ["if let Some(^x) = y {"]),
            ("fn f(x: A) {\nfor x in y {\n@x } }", ["for ^x in y {"]),
            ("fn f(\nx: A) {\nfor x in\n@x { } }", ["^x: A) {"]),
            ("fn f(x: A) { match y {\nSome(x) => \n@x, _ => 1 } }", ["Some(^x) =>"]),
            ("fn f(\nx: A) { match y {\nSome(x) => 1,\n_ => @x } }", ["^x: A) { match y {"]),
            ("fn f() { match y { A => {}\nx if @x > 1 => 2 } }", ["^x if x > 1 => 2 } }"]),
            ("fn f() { match { 1 } {\nx => @x } }", ["^x => x } }"]),
            ("fn f(x: A) { y(\n|x| @x) }", ["|^x| x) }"]),
            ("fn f(\nx: A) { y(|x| 1,\n@x) }", ["^x: A) { y(|x| 1,"]),
            ("fn f(x: A) { y(\n|a, x: B| { @x }) }", ["|a, ^x: B| { x }) }"]),
            ('fn f(\nx: A) { print!("{@x}") }', ['^x: A) { print!("{x}") }']),
        ],
    )
    def test_the_binding_that_is_seen(self, text, expected):
        assert goes_to(text) == expected

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("fn f(a: (u8, u8),\nx: A) { @x }", ["^x: A) { x }"]),
            ("fn f(y: fn(u8) -> B<C>,\nx: A) { @x }", ["^x: A) { x }"]),
            ("fn f(y: B<C, x>,\nx: A) { @x }", ["^x: A) { x }"]),
            ("fn f() { match y { A => { 1 },\nx => @x } }", ["^x => x } }"]),
            ("fn f() { match y { A => { 1 }\nx => @x } }", ["^x => x } }"]),
            ("fn f() { match y { A => b(1, 2),\nx => @x } }", ["^x => x } }"]),
            (
                "fn f(\nx: A) { match y { x => { 1 }, _ => @x } }",
                ["^x: A) { match y { x => { 1 }, _ => x } }"],
            ),
            ("fn f() { y(\n|x| -> u8 { @x }) }", ["|^x| -> u8 { x }) }"]),
            ("fn f(\nx: A) { y(|x| { 1 } + @x) }", ["^x: A) { y(|x| { 1 } + x) }"]),
            ("fn f(\nx: A) { a || b; @x }", ["^x: A) { a || b; x }"]),
            ("fn f(\nx: A) { 0..@x }", ["^x: A) { 0..x }"]),
            ("fn x() {}\nfn f(\nx: A) { @x }", ["^x: A) { x }"]),
            ("fn f(\nx: A,\ny: B<C, x>) { @x }", ["^x: A,"]),
            ("fn f(\nx: A,\ny: (C, x)) { @x }", ["^x: A,"]),
            ("fn f(\nx: A,\ny: B<fn() -> C, x>) { @x }", ["^x: A,"]),
            ("fn f(\nx: A) { y(|x| 1) + @x }", ["^x: A) { y(|x| 1) + x }"]),
            ("fn f(\nx: A) { match { 1 } { x => 1 } @x }", ["^x: A) { match { 1 } { x => 1 } x }"]),
            ("fn f(x: A) {\nlet @x = 1; }", ["let ^x = 1; }"]),
            ("fn f() -> C {\nlet @x: A = 1; }", ["let ^x: A = 1; }"]),
            ("fn f() {\nlet A = 1; @A }", ["let ^A = 1; A }"]),
            ("fn f(\nx: A) { fn g() { let x = 1; } @x }", ["^x: A) { fn g() { let x = 1; } x }"]),
        ],
    )
    def test_where_a_binding_begins_and_ends(self, text, expected):
        assert goes_to(text) == expected

    @pytest.mark.parametrize(
        "text",
        [
            "fn f(x: A) {}\nconst B: u8 = @x;",
            'fn f(x: A) { "@x" }',
            "fn f(x: A) { /* @x */ }",
            "fn f(x: A) { y.@x }",
            "fn f(x: A) { C { @x: 1 } }",
            "fn f(x: A) { fn g() { @x } }",
        ],
    )
    def test_what_is_no_use_of_the_variable(self, text):
        assert goes_to(text) == []

    def test_past_the_text(self):
        assert get_definitions("let x = 1;", "u", 9, 0) == []

    def test_a_let_of_another_function_is_not_seen(self):
        assert goes_to("fn f() { let x = 1; }\nfn g() { @x }") == []


class TestItems:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("fn f() {}\nfn g() { @f() }", ["fn ^f() {}"]),
            ("static S: u8 = 1;\nfn g() { @S }", ["static ^S: u8 = 1;"]),
            (
                "macro_rules! m { () => {} }\nfn m() {}\nfn g() { @m!() }",
                ["macro_rules! ^m { () => {} }"],
            ),
            ("fn f<T>(a: T) {}\nfn g<A, T: B>(a: @T) {}", ["fn g<A, ^T: B>(a: T) {}"]),
            ("impl<const N: usize> A<@N> {}", ["impl<const ^N: usize> A<N> {}"]),
            ("fn f<A: B<C>>() {}\nstruct C;\nfn g(a: @C) {}", ["struct ^C;"]),
            (
                "fn f() { let a = &raw const b; }\nconst b: u8 = 1;\nfn g() { @b }",
                ["const ^b: u8 = 1;"],
            ),
            ("enum E {\nA, B }\nfn f() { E::@B }", ["A, ^B }"]),
            ("use E::*;\nenum E {\nA }\nfn f() { match e { @A => 1 } }", ["^A }"]),
            ("mod m {\nfn f() {} }\nfn f() {}\nfn g() { m::@f() }", ["fn ^f() {} }"]),
            ("fn new() {}\nfn f() { Vec::@new() }", []),
            ("fn f<A: B<D, C>>(a: @C) {}\nstruct C;", ["struct ^C;"]),
            ("fn f<F: Fn(u8, C) -> u8,\nT>(a: @T) {}", ["^T>(a: T) {}"]),
            ("fn f<T>(a: @T) {}", ["fn f<^T>(a: T) {}"]),
            ("fn f<A: C>(a: @C) {}\nstruct C;", ["struct ^C;"]),
            ("fn f<A: B<C>, T>(a: @T) {}", ["fn f<A: B<C>, ^T>(a: T) {}"]),
            ("enum E { A = B }\nfn f() { E::@B }", []),
            ("impl<X> T for X { fn cmp() {} }\nuse core::@cmp::Ordering;", []),
            ("impl<A> B<C, @T> {}\nstruct T;", ["struct ^T;"]),
            ("fn f<T>() {}\nstruct T;\nfn g(a: @T) {}", ["struct ^T;"]),
            ("fn f(a: @T) {}\nfn g<T>() {}\nstruct T;", ["struct ^T;"]),
            ("fn f(a: u8, b: @T) {}\nstruct T;", ["struct ^T;"]),
            ("macro_rules! @m { () => {} }\nfn m() {}", ["macro_rules! ^m { () => {} }"]),
            ("impl A { fn new() {} }\nfn f() { @new() }", []),
            ("fn f() {}\nfn g() { crate::@f() }", ["fn ^f() {}"]),
            (
                "mod a {\nfn f() {} }\nmod b {\nfn f() { 1 } }\nfn g() { b::@f() }",
                ["fn ^f() { 1 } }"],
            ),
            ("enum D {\nB, }\nenum E {\nB }\nfn f() { E::@B }", ["^B }"]),
            ("enum E { A = B }\nconst B: u8 = 1;\nfn f() { @B }", ["const ^B: u8 = 1;"]),
        ],
    )
    def test_items(self, text, expected):
        assert goes_to(text) == expected

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("struct A {\nx: u8 }\nstruct B {\nx: u8 }\nfn f(b: B) { b.@x }", ["^x: u8 }"]),
            ("struct A {\nx: u8 }\nfn f() { let x = 1; A { @x: 2 } }", ["^x: u8 }"]),
            ("struct A { x: u8 }\nstruct B {\nx: u8 }\nfn f() { B { @x: 2 } }", ["^x: u8 }"]),
            (
                "struct A { x: u8 }\nstruct B {\nx: u8 }\nimpl B { fn f() { Self { @x: 2 } } }",
                ["^x: u8 }"],
            ),
            ("enum E { V {\n@x: u8 } }", ["^x: u8 } }"]),
            ("fn f() { ({ @x: 1 }) }", []),
            ("struct A {\n@x: u8 }\nstruct B { x: u8 }", ["^x: u8 }"]),
            ("struct A {\nx: u8 }\nstruct B {\nx: B }\nfn f() { h().@x }", ["^x: u8 }", "^x: B }"]),
            ("struct A {\nx: u8 }\nfn f(v: Vec) { v.@x }", []),
            ("struct A {\nx: u8 }\nimpl A { fn f(&self) { let x = 1; self.@x } }", ["^x: u8 }"]),
        ],
    )
    def test_fields_are_no_variables(self, text, expected):
        assert goes_to(text) == expected

    def test_the_field_of_the_right_type(self):
        text = "struct A { x: u8 }\nstruct B { x: u8 }\nfn f(b: B) { b.@x }"
        assert goes_to(text) == ["struct B { ^x: u8 }"]


class TestMembers:
    TWO = "impl A { fn get(&self) {} }\nimpl B { fn get(&self) {} }\n"
    A, B = "impl A { fn ^get(&self) {} }", "impl B { fn ^get(&self) {} }"

    def test_every_candidate_where_the_type_is_not_said(self):
        assert goes_to(self.TWO + "fn f() { h().@get() }") == [self.A, self.B]

    def test_nothing_for_a_type_of_elsewhere(self):
        assert goes_to(self.TWO + "fn f(v: Vec) { v.@get() }") == []

    def test_every_candidate_for_another_name_of_a_type(self):
        assert goes_to(self.TWO + "type C = A;\nfn f(c: C) { c.@get() }") == [self.A, self.B]

    @pytest.mark.parametrize("path", ["C", "<A as T>", "X"])
    def test_every_candidate_for_a_path_that_does_not_say(self, path):
        text = self.TWO + f"type C = A;\nfn f<X: T>() {{ {path}::@get() }}"
        assert goes_to(text) == [self.A, self.B]

    @pytest.mark.parametrize("path", ["Vec", "Vec::<u8>"])
    def test_nothing_for_a_path_of_elsewhere(self, path):
        assert goes_to(self.TWO + f"fn f() {{ {path}::@get() }}") == []

    def test_the_arguments_of_a_path(self):
        assert goes_to(self.TWO + "fn f() { B::<u8>::@get() }") == [self.B]

    def test_the_name_of_a_member_is_its_own_declaration(self):
        assert goes_to(self.TWO.replace("B { fn get", "B { fn @get")) == [self.B]

    def test_a_type_that_has_another_name_too(self):
        assert goes_to(self.TWO + "type C = A;\ntype B = u8;\nfn f(b: B) { b.@get() }") == [self.B]

    def test_a_trait_with_other_members(self):
        text = "trait T { fn u(&self) {}\nfn t(&self) {} }\nimpl T for A {}\nfn f(a: A) { a.@t() }"
        assert goes_to(text) == ["fn ^t(&self) {} }"]

    def test_a_trait_for_every_type(self):
        text = "impl<X> T for X { fn t(&self) {} }\nfn f(v: Vec) { v.@t() }"
        assert goes_to(text) == ["impl<X> T for X { fn ^t(&self) {} }"]

    def test_a_pointer_to_a_type(self):
        text = self.TWO + "impl Deref for P {}\nfn f(p: P) { p.@get() }"
        assert goes_to(text) == [self.A, self.B]

    def test_the_trait_that_the_type_has(self):
        text = "trait T { fn t(&self) {} }\ntrait U { fn t(&self) {} }\nimpl T for A {}\nimpl U for B {}\n"
        assert goes_to(text + "fn f(b: B) { b.@t() }") == ["trait U { fn ^t(&self) {} }"]

    def test_self(self):
        text = (
            "impl A { fn get(&self) {} }\nimpl B { fn get(&self) {}\nfn h(&self) { self.@get(); } }"
        )
        assert goes_to(text) == ["impl B { fn ^get(&self) {}"]
        assert goes_to(text.replace("self.@get", "Self::@get")) == ["impl B { fn ^get(&self) {}"]

    def test_what_only_the_trait_defines(self):
        text = "trait T { fn t(&self) {} }\nimpl T for A {}\nfn f(a: A) { a.@t() }"
        assert goes_to(text) == ["trait T { fn ^t(&self) {} }"]

    def test_the_impl_before_the_trait(self):
        text = "trait T { fn t(&self); }\nimpl T for A { fn t(&self) {} }\nfn f(a: A) { a.@t() }"
        assert goes_to(text) == ["impl T for A { fn ^t(&self) {} }"]


class TestWhatTheAuditFound:
    """Common forms that a first version of the scopes got wrong."""

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            # what is matched does not see what the pattern binds
            ("fn f(\nx: A) { if let Some(x) = @x { } }", ["^x: A) { if let Some(x) = x { } }"]),
            (
                "fn f(\nx: A) { while let Some(x) = @x.b() { } }",
                ["^x: A) { while let Some(x) = x.b() { } }"],
            ),
            (
                "fn f(\nx: A) { if a && let Some(x) = @x { } }",
                ["^x: A) { if a && let Some(x) = x { } }"],
            ),
            ("fn f(x: A) {\nif let Some(x) = y\n&& @x { } }", ["if let Some(^x) = y"]),
            (
                "fn f(x: A) {\nif let Some(x) = y\n&& let P { z } = x { @x } }",
                ["if let Some(^x) = y"],
            ),
            (
                "fn f(x: A) {\nif let Some(x) = match y { _ => 1 } { @x } }",
                ["if let Some(^x) = match y { _ => 1 } { x } }"],
            ),
            # a constant or a variant in a pattern is no variable
            ("fn f() { match a { Some(x) => x, None => @None } }", []),
            ("fn f() { match a { @None => 1 } }", []),
            ("use k::MAX;\nfn f() { match a { MAX => @MAX, _ => 1 } }", []),
            ("fn f() { if let None = a { @None } }", []),
            ("fn f() { let None = a else { b }; @None }", []),
            ("fn f() { for None in a { @None } }", []),
            # a closure in a field, and arms without a comma
            ("fn f(x: A) { B { f:\n|x| @x } }", ["|^x| x } }"]),
            ("fn f() { match y { A => unsafe { 1 }\nx => @x } }", ["^x => x } }"]),
            ("fn f() { match y { A => if a { 1 } else { 2 }\nx => @x } }", ["^x => x } }"]),
            ("fn f() { match y { A => match a { _ => 1 }.b(c),\nx => @x } }", ["^x => x } }"]),
            # what a macro is given is no variable
            (
                "macro_rules! m { (\n$x:expr) => { let x = 1; $@x } }",
                ["$^x:expr) => { let x = 1; $x } }"],
            ),
            ("fn f() { let x = 1; $@x }", []),
        ],
    )
    def test_variables(self, text, expected):
        assert goes_to(text) == expected

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            # a variant needs its enum before it, or a `use`
            ("use t::L;\nenum E { L(L), }\nfn f(a: @L) {}", []),
            ("use t::L;\nenum E { L(@L), }", []),
            ("enum E {\n@L(L), }", ["^L(L), }"]),
            ("use E::{K, L};\nenum E { K,\nL }\nfn f() { @L }", ["^L }"]),
            ("use E::L;\nenum D { L }\nenum E {\nL }\nfn f() { @L }", ["^L }"]),
            # words that mean something only in some places
            ("fn always() {}\nfn g() { @always() }", ["fn ^always() {}"]),
            ("fn char() {}\nfn g() { @char() }", ["fn ^char() {}"]),
            ("fn char() {}\nfn g(a: @char) {}", []),
            ("fn spec() {}\nfn g() @spec { a } {}", []),
            ("fn asm() {}\n@asm fn g() {}", []),
            ("fn f(\nspec: A) { @spec }", ["^spec: A) { spec }"]),
            ("fn f(\nchar: A) { @char }", ["^char: A) { char }"]),
            ("fn f() { @let x = 1; }", []),
            # format strings name constants too
            ('const M: u8 = 1;\nfn f() { println!("{@M}") }', ["const ^M: u8 = 1;"]),
            ('fn f<const N: u8>() {\nprintln!("{@N}") }', ["fn f<const ^N: u8>() {"]),
            # an attribute names items
            ("struct K;\n#[keyed_by(@K)]\nstruct A;", ["struct ^K;"]),
            ("impl<\n#[may_dangle] E: D> F for O<@E> {}", ["#[may_dangle] ^E: D> F for O<E> {}"]),
            # items are seen in their own module, and in their own function
            ("mod m { fn f() {} }\nfn f() {}\nfn g() { @f() }", ["fn ^f() {}"]),
            ("fn f() {}\nmod m {\nfn f() {}\nfn g() { @f() } }", ["fn ^f() {}"]),
            ("mod m { fn f() {}\nfn g() { crate::@f() } }\nfn f() { 1 }", ["fn ^f() { 1 }"]),
            ("mod m { fn f() {}\nfn g() { super::@f() } }\nfn f() { 1 }", ["fn ^f() { 1 }"]),
            ("mod m {\nfn f() { 2 }\nfn g() { self::@f() } }\nfn f() { 1 }", ["fn ^f() { 2 }"]),
            (
                "fn a() { const N: u8 = 1; }\nfn b() {\nconst N: u8 = 2; @N }",
                ["const ^N: u8 = 2; N }"],
            ),
            ("const N: u8 = 1;\nfn b() { const N: u8 = 2; }\nfn c() { @N }", ["const ^N: u8 = 1;"]),
            ("fn b() { const N: u8 = 2; }\nfn c() { @N }", []),
            ("fn b() { fn f() {} }\nfn c() { crate::@f() }", []),
            ("use m::f;\nmod m {\nfn f() {} }\nfn g() { @f() }", ["fn ^f() {} }"]),
        ],
    )
    def test_items(self, text, expected):
        assert goes_to(text) == expected

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("struct A<T> {\nx: T }\nfn f() { let x = 1; A::<u8> { @x: 2 } }", ["^x: T }"]),
            ("enum E { U { x: u8 },\nV { x: u8 } }\nfn f() { E::V { @x: 1 } }", ["V { ^x: u8 } }"]),
            (
                "enum E { U { x: u8 },\nV { x: u8 } }\nimpl E { fn f() { Self::V { @x: 1 } } }",
                ["V { ^x: u8 } }"],
            ),
            ("struct B { x: u8 }\nfn f() { let x = 1; C { @x: 2 } }", []),
        ],
    )
    def test_fields(self, text, expected):
        assert goes_to(text) == expected

    FOR_ANY = "trait X {\nfn get(&self); }\nimpl X for u8 { fn get(&self) {} }\nimpl<A: X> X for &A { fn get(&self) {} }\n"

    def test_a_parameter_of_an_impl_is_no_type(self):
        assert goes_to(self.FOR_ANY + "fn f<A: X>(a: &A) { a.@get() }") == [
            "fn ^get(&self); }",
            "impl X for u8 { fn ^get(&self) {} }",
            "impl<A: X> X for &A { fn ^get(&self) {} }",
        ]

    def test_self_in_an_impl_for_every_type(self):
        text = "impl B { fn t(&self) {} }\nimpl<X> T for X { fn t(&self) {}\nfn u(&self) { self.@t(); } }"
        assert goes_to(text) == ["impl<X> T for X { fn ^t(&self) {}"]
        assert goes_to(text.replace("self.@t", "Self::@t")) == ["impl<X> T for X { fn ^t(&self) {}"]

    def test_an_impl_for_every_type_offers_no_member_of_another(self):
        text = "impl<X> T for X { fn t(&self) {} }\nimpl A { fn push(&self) {} }\n"
        assert goes_to(text + "fn f(v: Vec) { v.@push() }") == []

    @pytest.mark.parametrize("head", ["fn f() -> spec::S", "impl A for ghost::T"])
    def test_a_path_is_no_clause(self, head):
        text = f"{head} {{\n}}\nfn g() {{}}"
        assert [(first, last) for _, first, last in outline(text)] == [(1, 2), (3, 3)]

    @pytest.mark.parametrize(
        "head", ["asm fn", "safe fn", "final fn", 'extern "C" fn', 'pub unsafe extern "C" fn']
    )
    def test_more_words_before_the_name(self, head):
        assert outline(f"{head} name() {{\n}}") == [("name", 1, 2)]

    def test_a_constant_ends_at_its_semicolon(self):
        text = "const A: S = if X { 1 } else {\n 2\n};\nfn f() {}"
        assert outline(text) == [("A", 1, 3), ("f", 4, 4)]
        assert outline("trait T {\ntype A\n}\nfn f() {}") == [("T", 1, 3), ("A", 2, 3), ("f", 4, 4)]

    @pytest.mark.parametrize(
        "text", ['"\n// a\n// b\n"', "/*\nuse a;\nuse b;\n*/", "a // b\nc // d"]
    )
    def test_text_that_is_no_run(self, text):
        assert get_folding_ranges(text) == []

    def test_runs(self):
        text = "// a\n  // b\n// c\nuse a;\nuse b;\n\n// d\n\n// e\n// f"
        assert [(r.start_line, r.end_line, r.kind.value) for r in get_folding_ranges(text)] == [
            (0, 2, "comment"),
            (8, 9, "comment"),
            (3, 4, "imports"),
        ]

    @pytest.mark.parametrize("before", ['g("😀"); ', "/* \f */ ", "/*\r\n*/ "])
    def test_references_without_the_declaration(self, before):
        text = f"fn f() {{ {before}let x = 1; x }}"
        found = get_references(text, "u", 99, 0, False)
        assert found == []
        line = text.split("\n")[-1]
        at = len(line[: line.rindex("x")].encode("utf-16-le")) // 2
        found = get_references(text, "u", text.count("\n"), at, False)
        assert [place.range.start.character for place in found] == [at]


class TestLessCommonForms:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            (
                "fn f(\nx: A) { match y { A => match a { _ => 1 }.b(x),\n_ => @x } }",
                ["^x: A) { match y { A => match a { _ => 1 }.b(x),"],
            ),
            (
                "fn f(\nx: A) { match y { A => if a { 1 } else { x }\n_ => @x } }",
                ["^x: A) { match y { A => if a { 1 } else { x }"],
            ),
            ("fn f() { match y { A => unsafe { 1 }\nx => { @x } } }", ["^x => { x } } }"]),
            (
                "fn f(\nx: A) { if let Some(x) = match y { _ => @x } { } }",
                ["^x: A) { if let Some(x) = match y { _ => x } { } }"],
            ),
            ("fn f() { let P(M) = a; @M }", []),
            ("fn f(@self) {}", []),
            (
                "macro_rules! m { ($x:expr) => { 1 };\n($x:ident) => { $@x };\n($x:ty) => { 2 } }",
                ["($^x:ident) => { $x };"],
            ),
            ("fn expr() {}\nmacro_rules! m { ($v:@expr) => { 1 } }", []),
            ('struct K;\n#[doc = "@K"]\nstruct A;', []),
            ("struct u8x16;\nfn g(a: @u8x16) {}", []),
            ("fn f() {}\nfn @f() { 1 }", ["fn ^f() { 1 }"]),
            ("fn f() {}\nfn g() { super::@f() }", []),
            ("fn f() { 1 }\nfn c() { fn f() {} crate::@f() }", ["fn ^f() { 1 }"]),
            ("const N: u8 = 1;\nfn b() {\nconst N: u8 = 2; @N }", ["const ^N: u8 = 2; N }"]),
            ("mod a { struct B {\nx: u8 } }\nfn f() { a::B { @x: 1 } }", ["^x: u8 } }"]),
            ("impl A { fn a() {}\nfn get() {} }\nfn f() { h().@get() }", ["fn ^get() {} }"]),
        ],
    )
    def test_definition(self, text, expected):
        assert goes_to(text) == expected

    def test_self_in_one_of_two_impls_for_every_type(self):
        text = "impl<X> T for X { fn t(&self) {} }\nimpl<Y> T for &Y { fn t(&self) {}\nfn u(&self) { self.@t(); } }"
        assert goes_to(text) == ["impl<Y> T for &Y { fn ^t(&self) {}"]
        assert goes_to(text.replace("self.@t", "Self::@t")) == [
            "impl<Y> T for &Y { fn ^t(&self) {}"
        ]

    def test_an_item_ends_after_its_semicolon(self):
        (c,) = get_document_symbols("struct C(u8);")
        assert c.range.end.character == 13

    def test_references_with_the_declaration(self):
        found = get_references("let x = 1; x", "u", 0, 4)
        assert [place.range.start.character for place in found] == [4, 11]


class TestGuardsAndWords:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            (
                "fn f(y: A) { match e {\nB(z) if let C(y) = z.d() => Some(@y), _ => 1 } }",
                ["B(z) if let C(^y) = z.d() => Some(y), _ => 1 } }"],
            ),
            (
                "fn f(\ny: A) { match e { B if let C(y) = 1 => 1, _ => @y } }",
                ["^y: A) { match e { B if let C(y) = 1 => 1, _ => y } }"],
            ),
            (
                "fn f(\ny: A) { match e { B if let C(y) = @y => 1, _ => 1 } }",
                ["^y: A) { match e { B if let C(y) = y => 1, _ => 1 } }"],
            ),
            (
                "fn f() { match e {\nB if let C(y) = 1 && let D = @y => 1, _ => 1 } }",
                ["B if let C(^y) = 1 && let D = y => 1, _ => 1 } }"],
            ),
            (
                "fn f() { match e {\nB if let C(y) = match z { _ => 1 } => @y, _ => 1 } }",
                ["B if let C(^y) = match z { _ => 1 } => y, _ => 1 } }"],
            ),
            ("fn f() {\nif let A(x) = y { @x } { 1 } }", ["if let A(^x) = y { x } { 1 } }"]),
            ("fn f() {\nfor P { x } in v { @x } }", ["for P { ^x } in v { x } }"]),
            ("fn f() {\nfor x in unsafe { v } { @x } }", ["for ^x in unsafe { v } { x } }"]),
            ("fn f(\nx: A) { g(|x| 1 | 2, @x) }", ["^x: A) { g(|x| 1 | 2, x) }"]),
            ("fn f() {\nlet safe = a; if @safe { 1 } }", ["let ^safe = a; if safe { 1 } }"]),
            ("fn main() {}\nfn f() { match @main { _ => 1 } }", ["fn ^main() {}"]),
            ("mod @pin { }", ["mod ^pin { }"]),
            ("fn f() { let _ = 1; h(a as *const @_) }", []),
            ("fn f() { let @_ = 1; }", []),
            ("mod derive {}\n#[@derive(Drop)]\nstruct A;", []),
            ("fn test() {}\n#[cfg(@test)]\nstruct A;", []),
            ("fn inline() {}\n#[@inline]\nstruct A;", []),
            ("trait T {}\n#[derive(@T)]\nstruct A;", ["trait ^T {}"]),
            ("struct T;\n#[derive(@T)]\nstruct A;", []),
            ("use o::T;\nmod t { struct T; }\nfn f(a: @T) {}", []),
            (
                "use m::f;\nmod k { fn f() {} }\nmod m {\nfn f() {} }\nfn g() { @f() }",
                ["fn ^f() {} }"],
            ),
            ("fn f() {}\nmod t { use super::*; fn g() { @f() } }", ["fn ^f() {}"]),
            ("fn f() {}\nmod t { fn g() { @f() } }", []),
            ("use E::V;\nenum E {\nV { x: u8 } }\nfn f() { V { @x: 1 } }", ["V { ^x: u8 } }"]),
            ("enum E {\nV }\nimpl E { fn f() { use Self::*; @V } }", ["^V }"]),
            ("fn main() {}\nfn f() ensures { P @main y } {}", ["fn ^main() {}"]),
            ("fn f(\nx: A) ensures { P @x y } {}", ["^x: A) ensures { P x y } {}"]),
            ("enum E { V { x: u8 } }\nfn f() { V { @x: 1 } }", []),
            ("mod k { fn f() {} }\nmod t { use super::*; fn g() { @f() } }", []),
            ("enum E { V }\nimpl D { fn f() { use Self::*; @V } }", []),
        ],
    )
    def test_definition(self, text, expected):
        assert goes_to(text) == expected

    @pytest.mark.parametrize(
        "head", ["impl A for spec", "fn f() -> spec", "trait T: always", "trait T: A + always"]
    )
    def test_a_type_called_like_a_clause(self, head):
        text = f"{head} {{\n}}\nfn g() {{}}"
        assert [(first, last) for _, first, last in outline(text)] == [(1, 2), (3, 3)]

    @pytest.mark.parametrize("newline", ["\n", "\r\n"])
    def test_a_constant_that_is_being_typed(self, newline):
        text = f"const A: u8 = 1{newline}fn f() {{}}"
        assert outline(text) == [("A", 1, 1), ("f", 2, 2)]
        assert get_document_symbols(text)[0].range.end.character == 15


class TestLongerForms:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            (
                "fn f() {\nwhile let Some(x) = if a { b } else { c } { @x } }",
                ["while let Some(^x) = if a { b } else { c } { x } }"],
            ),
            (
                "fn f() {\nif let Some(x) = if a { b } else if c { d } else { e } { @x } else { 1 } }",
                ["if let Some(^x) = if a { b } else if c { d } else { e } { x } else { 1 } }"],
            ),
            (
                "fn f() {\nif let Some(x) = match a { _ => 1 }.c() { @x } }",
                ["if let Some(^x) = match a { _ => 1 }.c() { x } }"],
            ),
            (
                "fn f(\nx: A) { if let Some(x) = match a { _ => 1 }.c() { } @x }",
                ["^x: A) { if let Some(x) = match a { _ => 1 }.c() { } x }"],
            ),
            ("fn f() { g(\n|x| |a, b| @x) }", ["|^x| |a, b| x) }"]),
            ("fn f() { g(|x|\n|a, b| @b) }", ["|a, ^b| b) }"]),
            ("fn f(\nx: A) { a || b; g(|| 1, @x) }", ["^x: A) { a || b; g(|| 1, x) }"]),
            (
                "mod a { mod b { fn g() { super::super::@f() } } fn f() {} }\nfn f() { 1 }",
                ["fn ^f() { 1 }"],
            ),
            ("mod a { mod b { fn g() { super::super::super::@f() } } }\nfn f() {}", []),
        ],
    )
    def test_definition(self, text, expected):
        assert goes_to(text) == expected


class TestSpeed:
    """Text that is four times as long may take about four times as long, and not sixteen times."""

    def grows(self, ask, make, count: int) -> float:
        def best(text: str) -> float:
            times = []
            for _ in range(3):
                start = time.perf_counter()
                ask(text)
                times.append(time.perf_counter() - start)
            return min(times)

        # a machine that is busy for a moment does not make it slow three times
        ratio = 0.0
        for _ in range(3):
            ratio = best(make(4 * count)) / best(make(count))
            if ratio < 9:
                break
        return ratio

    @pytest.mark.parametrize("ask", [encode_tokens, get_folding_ranges, get_document_symbols])
    @pytest.mark.parametrize(
        ("piece", "count"),
        [
            ("1 ", 8000),
            ("{ } ", 8000),
            ("fn f() {}\n", 4000),
            ("fn f()\n", 1000),
            ("impl<a> 1 ", 1000),
        ],
    )
    def test_long_text(self, ask, piece, count):
        assert self.grows(ask, lambda n: "impl A {" + piece * n + "}", count) < 9

    @pytest.mark.parametrize(
        "piece",
        [
            "let x\n",
            "let x = ",
            "if let x = ",
            "if let x = y && ",
            "for x in ",
            "match x { ",
            "= |x| x ",
            "fn x() {}\n",
            "fn x()\n",
            "mod m { fn x() {} }\n",
            "match a { A => { x }\nB => { x } }\n",
        ],
    )
    def test_definition(self, piece):
        def ask(text: str) -> None:
            get_definitions(text, "u", text.count("\n"), 10**6)

        assert self.grows(ask, lambda n: "fn f() {\n" + piece * n + " x", 500) < 9

    def test_references(self):
        def ask(text: str) -> None:
            get_references(text, "u", 0, 4, include_declaration=False)

        assert self.grows(ask, lambda n: "let x = 1;\n" * n, 1000) < 9
