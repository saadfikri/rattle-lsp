"""Comprehensive tests for the shared _utils module."""

from __future__ import annotations

from rattle_lsp._utils import word_at_position, word_range_at

# ---------------------------------------------------------------------------
# word_at_position
# ---------------------------------------------------------------------------


class TestWordAtPosition:
    """Comprehensive tests for word_at_position()."""

    def test_simple_identifier(self):
        assert word_at_position("let foo = 1;", 0, 4) == "foo"

    def test_start_of_line(self):
        assert word_at_position("hello world", 0, 0) == "hello"

    def test_middle_of_word(self):
        assert word_at_position("let foobar = 1;", 0, 6) == "foobar"

    def test_end_of_word(self):
        assert word_at_position("let foo = 1;", 0, 6) == "foo"

    def test_cursor_just_past_word(self):
        """col-1 fallback: cursor on space right after a word."""
        result = word_at_position("foo bar", 0, 3)
        assert result == "foo"

    def test_cursor_on_space_between_spaces(self):
        """No fallback when col-1 is also a space."""
        result = word_at_position("fn  main", 0, 3)
        assert result is None

    def test_cursor_on_punctuation_after_word(self):
        """col-1 fallback: cursor on '(' right after 'fn'."""
        result = word_at_position("fn()", 0, 2)
        assert result == "fn"

    def test_cursor_on_isolated_punctuation(self):
        result = word_at_position("( )", 0, 0)
        assert result is None

    def test_empty_string(self):
        result = word_at_position("", 0, 0)
        assert result is None

    def test_empty_line(self):
        result = word_at_position("\n\n", 1, 0)
        assert result is None

    def test_line_out_of_range(self):
        result = word_at_position("hello", 99, 0)
        assert result is None

    def test_col_clamped_to_line_length(self):
        """Character beyond line length should clamp gracefully."""
        result = word_at_position("fn", 0, 100)
        assert result == "fn"

    def test_multiline_second_line(self):
        text = "fn main() {\n    let x = 42;\n}"
        assert word_at_position(text, 1, 8) == "x"

    def test_identifier_with_underscore(self):
        assert word_at_position("let my_var = 0;", 0, 4) == "my_var"

    def test_identifier_with_numbers(self):
        assert word_at_position("let var1 = 0;", 0, 4) == "var1"

    def test_keyword(self):
        assert word_at_position("fn main() {}", 0, 0) == "fn"

    def test_type_name(self):
        assert word_at_position("let x: i32 = 0;", 0, 7) == "i32"

    def test_single_char_identifier(self):
        assert word_at_position("let x = 1;", 0, 4) == "x"

    def test_leading_underscore(self):
        assert word_at_position("let _priv = 1;", 0, 4) == "_priv"

    def test_double_underscore(self):
        assert word_at_position("let __dunder__ = 1;", 0, 4) == "__dunder__"

    # --- Unicode edge cases ---

    def test_ascii_only_in_identifier(self):
        """Identifiers with non-ASCII should stop at non-alnum chars."""
        # The function uses isalnum() which may include unicode letters
        text = "let caf\u00e9 = 1;"
        result = word_at_position(text, 0, 4)
        # isalnum handles unicode, so it should include the accented char
        assert result is not None
        assert "caf" in result

    # --- Boundary conditions ---

    def test_col_0_on_identifier(self):
        assert word_at_position("hello", 0, 0) == "hello"

    def test_last_char_of_line(self):
        assert word_at_position("hello", 0, 4) == "hello"

    def test_col_equals_line_length(self):
        """col == len(line) should trigger fallback."""
        result = word_at_position("hello", 0, 5)
        assert result == "hello"


# ---------------------------------------------------------------------------
# word_range_at
# ---------------------------------------------------------------------------


class TestWordRangeAt:
    """Comprehensive tests for word_range_at()."""

    def test_simple_word(self):
        result = word_range_at("let foo = 1;", 0, 4)
        assert result is not None
        word, start, end = result
        assert word == "foo"
        assert start == 4
        assert end == 7

    def test_start_of_line(self):
        result = word_range_at("hello world", 0, 0)
        assert result is not None
        word, start, end = result
        assert word == "hello"
        assert start == 0
        assert end == 5

    def test_returns_none_on_space(self):
        # Space surrounded by spaces — no fallback target
        result = word_range_at("a   b", 0, 2)
        assert result is None

    def test_returns_none_on_empty(self):
        result = word_range_at("", 0, 0)
        assert result is None

    def test_line_out_of_range(self):
        result = word_range_at("hello", 99, 0)
        assert result is None

    def test_col_fallback(self):
        """Cursor just past word should fallback to the word."""
        result = word_range_at("foo bar", 0, 3)
        assert result is not None
        word, start, end = result
        assert word == "foo"
        assert start == 0
        assert end == 3

    def test_underscore_identifier(self):
        result = word_range_at("let _priv = 1;", 0, 5)
        assert result is not None
        word, start, end = result
        assert word == "_priv"
        assert start == 4
        assert end == 9

    def test_range_matches_word_length(self):
        result = word_range_at("let foobar = 1;", 0, 6)
        assert result is not None
        word, start, end = result
        assert end - start == len(word)

    def test_multiline(self):
        text = "first\nsecond"
        result = word_range_at(text, 1, 2)
        assert result is not None
        word, start, end = result
        assert word == "second"
        assert start == 0
        assert end == 6

    def test_consistency_with_word_at_position(self):
        """word_range_at and word_at_position should agree on the word."""
        cases = [
            ("let foo = 1;", 0, 4),
            ("fn main() {}", 0, 0),
            ("let _x = y;", 0, 6),
            ("a b c", 0, 2),
        ]
        for text, line, col in cases:
            wap = word_at_position(text, line, col)
            wra = word_range_at(text, line, col)
            if wap is None:
                assert wra is None
            else:
                assert wra is not None
                assert wra[0] == wap
