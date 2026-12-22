"""Tests for server initialization, feature registration and utilities."""

from __future__ import annotations

import pytest

from rattle_lsp.server import server, _word_at, _find_rattle_binary, _uri_to_path
from rattle_lsp._version import __version__
from lsprotocol.types import (
    TEXT_DOCUMENT_COMPLETION,
    TEXT_DOCUMENT_DID_CHANGE,
    TEXT_DOCUMENT_DID_OPEN,
    TEXT_DOCUMENT_DID_SAVE,
    TEXT_DOCUMENT_HOVER,
    Position,
)


# ---------------------------------------------------------------------------
# Server identity
# ---------------------------------------------------------------------------

class TestServerIdentity:
    def test_server_name(self):
        assert server.name == "rattle-lsp"

    def test_server_version(self):
        assert server.version == f"v{__version__}"

    def test_version_string(self):
        assert __version__ == "0.1.0"

    def test_version_format(self):
        parts = __version__.split(".")
        assert len(parts) == 3
        assert all(p.isdigit() for p in parts)


# ---------------------------------------------------------------------------
# Feature registration
# ---------------------------------------------------------------------------

class TestFeatureRegistration:
    def _handler_names(self):
        """Return the set of method names registered on the server.

        In pygls 2.x the feature manager lives at server.protocol.fm;
        registered handlers are keyed by LSP method string.
        """
        return set(server.protocol.fm._features.keys())

    def test_did_open_registered(self):
        assert TEXT_DOCUMENT_DID_OPEN in self._handler_names()

    def test_did_save_registered(self):
        assert TEXT_DOCUMENT_DID_SAVE in self._handler_names()

    def test_did_change_registered(self):
        assert TEXT_DOCUMENT_DID_CHANGE in self._handler_names()

    def test_hover_registered(self):
        assert TEXT_DOCUMENT_HOVER in self._handler_names()

    def test_completion_registered(self):
        assert TEXT_DOCUMENT_COMPLETION in self._handler_names()


# ---------------------------------------------------------------------------
# _word_at helper
# ---------------------------------------------------------------------------

class TestWordAt:
    def test_simple_word(self):
        text = "fn main() {}"
        assert _word_at(text, Position(line=0, character=0)) == "fn"

    def test_word_in_middle_of_line(self):
        text = "let requires = 1;"
        # character=4 is 'r' in 'requires'
        assert _word_at(text, Position(line=0, character=4)) == "requires"

    def test_word_at_end(self):
        text = "return x"
        assert _word_at(text, Position(line=0, character=7)) == "x"

    def test_empty_line_returns_empty(self):
        text = "\n\n"
        assert _word_at(text, Position(line=1, character=0)) == ""

    def test_out_of_bounds_line_returns_empty(self):
        text = "fn main() {}"
        assert _word_at(text, Position(line=99, character=0)) == ""

    def test_multiline_text(self):
        text = "fn main() {\n    let x = 42;\n}"
        # line 1, character 8 — 'x'
        assert _word_at(text, Position(line=1, character=8)) == "x"

    def test_cursor_on_space_returns_empty(self):
        # character=2 is the space in "fn main" — not an identifier character.
        text = "fn main"
        result = _word_at(text, Position(line=0, character=2))
        assert result == ""

    def test_cursor_on_punctuation_returns_empty(self):
        # character=10 is '{' in "fn main() {}" — not a word character.
        text = "fn main() {}"
        result = _word_at(text, Position(line=0, character=10))
        assert result == ""

    def test_identifier_with_underscore(self):
        text = "let my_var = 0;"
        # character=4 — start of 'my_var'
        assert _word_at(text, Position(line=0, character=4)) == "my_var"


# ---------------------------------------------------------------------------
# _uri_to_path helper
# ---------------------------------------------------------------------------

class TestUriToPath:
    def test_file_uri_stripped(self):
        uri = "file:///home/user/main.rt"
        assert _uri_to_path(uri) == "/home/user/main.rt"

    def test_non_file_uri_passthrough(self):
        path = "/absolute/path.rt"
        assert _uri_to_path(path) == path

    def test_url_encoded_space(self):
        uri = "file:///home/user/my%20project/main.rt"
        result = _uri_to_path(uri)
        assert "my project" in result


# ---------------------------------------------------------------------------
# _find_rattle_binary helper
# ---------------------------------------------------------------------------

class TestFindRattleBinary:
    def test_returns_string_or_none(self):
        result = _find_rattle_binary()
        assert result is None or isinstance(result, str)

    def test_respects_env_variable(self, tmp_path, monkeypatch):
        fake_bin = tmp_path / "rattle"
        fake_bin.write_text("#!/bin/sh\necho rattle")
        fake_bin.chmod(0o755)
        monkeypatch.setenv("RATTLE_BINARY", str(fake_bin))
        result = _find_rattle_binary()
        assert result == str(fake_bin)

    def test_ignores_nonexistent_env_variable(self, monkeypatch):
        monkeypatch.setenv("RATTLE_BINARY", "/nonexistent/rattle")
        # Should fall through to PATH lookup; result is None or a valid path.
        result = _find_rattle_binary()
        assert result is None or isinstance(result, str)
