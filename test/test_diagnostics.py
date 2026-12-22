"""Tests for the diagnostics parser."""

from __future__ import annotations

import pytest
from lsprotocol.types import DiagnosticSeverity

from rattle_lsp.diagnostics import parse_rattle_errors


URI = "file:///home/user/project/main.rt"
URI_SUBDIR = "file:///home/user/project/src/lib.rt"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _diags(stderr: str, uri: str = URI):
    return parse_rattle_errors(stderr, uri)


# ---------------------------------------------------------------------------
# Single-line parsing
# ---------------------------------------------------------------------------

class TestSingleLine:
    def test_parse_single_error(self):
        stderr = "main.rt:3:5: error[E0001]: unknown token"
        diags = _diags(stderr)
        assert len(diags) == 1
        d = diags[0]
        assert d.message == "unknown token"
        assert d.code == "E0001"
        assert d.severity == DiagnosticSeverity.Error

    def test_parse_single_warning(self):
        stderr = "main.rt:10:1: warning[W0042]: unused variable"
        diags = _diags(stderr)
        assert len(diags) == 1
        assert diags[0].severity == DiagnosticSeverity.Warning
        assert diags[0].message == "unused variable"

    def test_parse_single_note(self):
        stderr = "main.rt:7:3: note[N0001]: consider adding a type annotation"
        diags = _diags(stderr)
        assert len(diags) == 1
        assert diags[0].severity == DiagnosticSeverity.Information

    def test_error_code_preserved(self):
        stderr = "main.rt:1:1: error[E001]: expected fn"
        diags = _diags(stderr)
        assert diags[0].code == "E001"

    def test_source_is_rattle(self):
        stderr = "main.rt:2:2: error[E0002]: type mismatch"
        diags = _diags(stderr)
        assert diags[0].source == "rattle"


# ---------------------------------------------------------------------------
# 1-based to 0-based conversion
# ---------------------------------------------------------------------------

class TestPositionConversion:
    def test_line_1_becomes_0(self):
        stderr = "main.rt:1:1: error[E0001]: first line"
        diags = _diags(stderr)
        assert diags[0].range.start.line == 0

    def test_col_1_becomes_0(self):
        stderr = "main.rt:1:1: error[E0001]: first col"
        diags = _diags(stderr)
        assert diags[0].range.start.character == 0

    def test_line_5_col_8_conversion(self):
        stderr = "main.rt:5:8: error[E0005]: indented error"
        diags = _diags(stderr)
        assert diags[0].range.start.line == 4
        assert diags[0].range.start.character == 7

    def test_range_end_is_one_past_start(self):
        stderr = "main.rt:3:5: error[E0003]: token"
        diags = _diags(stderr)
        d = diags[0]
        assert d.range.end.line == d.range.start.line
        assert d.range.end.character == d.range.start.character + 1

    def test_line_and_col_at_zero_floored(self):
        # Edge case: compiler emits line 0 (non-standard) — should be clamped.
        stderr = "main.rt:0:0: error[E0000]: edge case"
        diags = _diags(stderr)
        assert diags[0].range.start.line == 0
        assert diags[0].range.start.character == 0


# ---------------------------------------------------------------------------
# Multiple diagnostics
# ---------------------------------------------------------------------------

class TestMultipleDiagnostics:
    def test_parse_multiple_errors(self):
        stderr = (
            "main.rt:1:1: error[E001]: first error\n"
            "main.rt:5:3: error[E002]: second error\n"
            "main.rt:9:7: warning[W001]: a warning\n"
        )
        diags = _diags(stderr)
        assert len(diags) == 3

    def test_mixed_severities(self):
        stderr = (
            "main.rt:2:1: error[E001]: bad\n"
            "main.rt:3:1: warning[W001]: meh\n"
            "main.rt:4:1: note[N001]: hint\n"
        )
        diags = _diags(stderr)
        severities = [d.severity for d in diags]
        assert DiagnosticSeverity.Error in severities
        assert DiagnosticSeverity.Warning in severities
        assert DiagnosticSeverity.Information in severities


# ---------------------------------------------------------------------------
# Empty / non-matching input
# ---------------------------------------------------------------------------

class TestEdgeCases:
    def test_empty_stderr_returns_empty_list(self):
        assert _diags("") == []

    def test_whitespace_only_returns_empty_list(self):
        assert _diags("   \n\t\n  ") == []

    def test_non_matching_lines_ignored(self):
        stderr = (
            "Compiling rattle project...\n"
            "Build finished in 0.42s\n"
        )
        assert _diags(stderr) == []

    def test_partial_match_ignored(self):
        # Missing the [CODE] part
        stderr = "main.rt:1:1: error: no code bracket"
        assert _diags(stderr) == []

    def test_wrong_filename_filtered_out(self):
        # Diagnostic is for other.rt, not main.rt
        stderr = "other.rt:3:5: error[E0001]: not our file"
        diags = _diags(stderr)
        assert len(diags) == 0

    def test_correct_filename_included(self):
        stderr = "main.rt:3:5: error[E0001]: our file"
        diags = _diags(stderr)
        assert len(diags) == 1

    def test_subdir_uri_matches_basename(self):
        stderr = "lib.rt:2:1: error[E0001]: from lib"
        diags = _diags(stderr, URI_SUBDIR)
        assert len(diags) == 1

    def test_message_with_colon_inside(self):
        stderr = "main.rt:1:1: error[E0001]: expected `:` after identifier"
        diags = _diags(stderr)
        assert len(diags) == 1
        assert "`:` after identifier" in diags[0].message

    def test_real_rattle_format(self):
        stderr = "main.rt:1:1: error[E001]: expected fn"
        diags = _diags(stderr)
        assert len(diags) == 1
        assert diags[0].message == "expected fn"
        assert diags[0].range.start.line == 0
        assert diags[0].range.start.character == 0
