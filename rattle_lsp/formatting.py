"""Document formatting provider — integration with rattle-fmt or basic indent."""

from __future__ import annotations

import shutil
import subprocess

from lsprotocol.types import Position, Range, TextEdit


def _find_rattle_fmt() -> str | None:
    """Locate the rattle-fmt binary on PATH."""
    return shutil.which("rattle-fmt")


def _format_with_rattle_fmt(text: str) -> str | None:
    """Run rattle-fmt on *text* and return the formatted output.

    Returns None if rattle-fmt is not available or fails.
    """
    fmt_bin = _find_rattle_fmt()
    if fmt_bin is None:
        return None

    try:
        result = subprocess.run(  # noqa: S603 — trusted binary from shutil.which
            [fmt_bin, "-"],
            input=text,
            capture_output=True,
            text=True,
            timeout=10,
        )
        if result.returncode == 0:
            return result.stdout
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        pass

    return None


def _basic_indent(text: str) -> str:
    """Apply basic indentation normalization as a fallback formatter.

    Rules:
    - Lines after ``{`` increase indent by 4 spaces.
    - Lines with ``}`` decrease indent by 4 spaces.
    - Leading whitespace is normalized to the computed indent.
    - Empty lines are preserved.
    """
    lines = text.splitlines(keepends=True)
    result: list[str] = []
    indent = 0

    for raw_line in lines:
        stripped = raw_line.strip()

        if not stripped:
            result.append("\n")
            continue

        # Decrease indent for closing braces
        if stripped.startswith("}"):
            indent = max(0, indent - 4)

        result.append(" " * indent + stripped + "\n")

        # Increase indent after opening braces (net open braces on this line)
        net_open = stripped.count("{") - stripped.count("}")
        if net_open > 0:
            indent += 4 * net_open
        elif net_open < 0 and not stripped.startswith("}"):
            # Handle lines like "} else {" — already decremented above
            indent = max(0, indent + 4 * net_open)

    # Remove trailing newline if original didn't have one
    if result and not text.endswith("\n"):
        result[-1] = result[-1].rstrip("\n")

    return "".join(result)


def format_document(text: str) -> list[TextEdit]:
    """Format the full document, returning a list of TextEdit replacing the whole text.

    Tries rattle-fmt first; falls back to basic indentation.
    """
    formatted = _format_with_rattle_fmt(text)
    if formatted is None:
        formatted = _basic_indent(text)

    if formatted == text:
        return []

    lines = text.splitlines()
    last_line = max(0, len(lines) - 1)
    last_char = len(lines[last_line]) if lines else 0

    return [
        TextEdit(
            range=Range(
                start=Position(line=0, character=0),
                end=Position(line=last_line, character=last_char),
            ),
            new_text=formatted,
        )
    ]
