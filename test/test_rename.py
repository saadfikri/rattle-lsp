"""Tests for the rename provider."""

from __future__ import annotations

from rattle_lsp.rename import get_rename_edits, prepare_rename

URI = "file:///test.rt"


# ---------------------------------------------------------------------------
# prepare_rename
# ---------------------------------------------------------------------------


class TestPrepareRename:
    def test_valid_identifier(self):
        src = "let foo = 42;"
        result = prepare_rename(src, 0, 4)
        assert result is not None
        assert result.start.character == 4
        assert result.end.character == 7

    def test_keyword_not_renamable(self):
        src = "let foo = 42;"
        result = prepare_rename(src, 0, 0)
        assert result is None

    def test_type_not_renamable(self):
        src = "let x: i32 = 0;"
        result = prepare_rename(src, 0, 7)
        assert result is None

    def test_contract_keyword_not_renamable(self):
        src = "requires true"
        result = prepare_rename(src, 0, 0)
        assert result is None

    def test_not_on_identifier(self):
        src = "let x = 42;"
        # Position 8 is '=' sign, position 11 is ';'
        result = prepare_rename(src, 0, 11)
        assert result is None


# ---------------------------------------------------------------------------
# get_rename_edits
# ---------------------------------------------------------------------------


class TestGetRenameEdits:
    def test_rename_variable(self):
        src = "let foo = 1;\nlet bar = foo;"
        result = get_rename_edits(src, URI, 0, 4, "baz")
        assert result is not None
        assert URI in result.changes
        edits = result.changes[URI]
        assert len(edits) == 2
        for edit in edits:
            assert edit.new_text == "baz"

    def test_rename_function(self):
        src = "fn foo() {}\nfoo()"
        result = get_rename_edits(src, URI, 0, 3, "bar")
        assert result is not None
        edits = result.changes[URI]
        assert len(edits) == 2

    def test_cannot_rename_keyword(self):
        src = "let x = 42;"
        result = get_rename_edits(src, URI, 0, 0, "var")
        assert result is None

    def test_invalid_new_name(self):
        src = "let foo = 1;"
        result = get_rename_edits(src, URI, 0, 4, "123bad")
        assert result is None

    def test_invalid_new_name_special_chars(self):
        src = "let foo = 1;"
        result = get_rename_edits(src, URI, 0, 4, "foo bar")
        assert result is None

    def test_rename_preserves_positions(self):
        src = "let x = 1;\nlet y = x;\nlet z = x;"
        result = get_rename_edits(src, URI, 0, 4, "a")
        assert result is not None
        edits = result.changes[URI]
        lines = {e.range.start.line for e in edits}
        assert lines == {0, 1, 2}

    def test_empty_source(self):
        result = get_rename_edits("", URI, 0, 0, "foo")
        assert result is None

    def test_rename_does_not_affect_substrings(self):
        src = "let foo = 1;\nlet foobar = foo;"
        result = get_rename_edits(src, URI, 0, 4, "baz")
        assert result is not None
        edits = result.changes[URI]
        # Only exact "foo" matches, not "foobar"
        for edit in edits:
            assert edit.new_text == "baz"
        # "foobar" at line 1 col 4 should NOT be renamed
        renamed_positions = [(e.range.start.line, e.range.start.character) for e in edits]
        assert (1, 4) not in renamed_positions
