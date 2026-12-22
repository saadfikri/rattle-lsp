"""Parse rattle compiler output into LSP Diagnostic objects."""

from __future__ import annotations

import re

from lsprotocol.types import (
    Diagnostic,
    DiagnosticSeverity,
    Position,
    Range,
)

# Matches: filename:line:col: (error|warning|note)[CODE]: message
DIAG_RE = re.compile(
    r"^(.+?):(\d+):(\d+):\s+(error|warning|note)\[([^\]]+)\]:\s+(.+)$"
)

_SEVERITY_MAP: dict[str, DiagnosticSeverity] = {
    "error": DiagnosticSeverity.Error,
    "warning": DiagnosticSeverity.Warning,
    "note": DiagnosticSeverity.Information,
}


def parse_rattle_errors(stderr: str, uri: str) -> list[Diagnostic]:
    """Parse rattle build stderr into LSP Diagnostic objects.

    Args:
        stderr: Raw stderr text from the rattle compiler.
        uri:    The document URI (used to filter diagnostics by filename).

    Returns:
        A list of Diagnostic objects whose ranges use 0-based line/character
        offsets as required by the LSP specification.
    """
    diagnostics: list[Diagnostic] = []

    # Derive a bare filename from the URI for matching against compiler output.
    # The compiler emits paths like "main.rt" or "src/main.rt".
    bare_name = uri
    if bare_name.startswith("file://"):
        bare_name = bare_name[7:]
    # Keep just the last path component so "main.rt:3:5:..." matches any URI
    # that ends with "main.rt".
    import os
    bare_basename = os.path.basename(bare_name)

    for line in stderr.splitlines():
        m = DIAG_RE.match(line.strip())
        if m is None:
            continue

        filename, raw_line, raw_col, severity_str, code, message = m.groups()

        # Filter: only include diagnostics for the file we compiled.
        # Accept if the emitted filename matches the basename or the full path.
        emitted_basename = os.path.basename(filename)
        if emitted_basename != bare_basename and filename != bare_name:
            continue

        # Compiler emits 1-based lines and columns; LSP uses 0-based.
        line_0 = max(0, int(raw_line) - 1)
        col_0 = max(0, int(raw_col) - 1)

        severity = _SEVERITY_MAP.get(severity_str, DiagnosticSeverity.Error)

        diag = Diagnostic(
            range=Range(
                start=Position(line=line_0, character=col_0),
                end=Position(line=line_0, character=col_0 + 1),
            ),
            message=message.strip(),
            severity=severity,
            code=code,
            source="rattle",
        )
        diagnostics.append(diag)

    return diagnostics
