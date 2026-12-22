"""Rattle Language Server — entry point and feature handlers."""

from __future__ import annotations

import os
import shutil
import subprocess
import threading
import urllib.parse
from pathlib import Path

from lsprotocol.types import (
    TEXT_DOCUMENT_COMPLETION,
    TEXT_DOCUMENT_DID_CHANGE,
    TEXT_DOCUMENT_DID_OPEN,
    TEXT_DOCUMENT_DID_SAVE,
    TEXT_DOCUMENT_HOVER,
    CompletionList,
    CompletionParams,
    DidChangeTextDocumentParams,
    DidOpenTextDocumentParams,
    DidSaveTextDocumentParams,
    Hover,
    HoverParams,
    MarkupContent,
    MarkupKind,
    Position,
    PublishDiagnosticsParams,
)
from pygls.lsp.server import LanguageServer

from rattle_lsp._version import __version__
from rattle_lsp.completion import get_completion_items
from rattle_lsp.diagnostics import parse_rattle_errors
from rattle_lsp.hover import get_hover

# ---------------------------------------------------------------------------
# Server instance
# ---------------------------------------------------------------------------

server = LanguageServer("rattle-lsp", f"v{__version__}")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _find_rattle_binary() -> str | None:
    """Locate the rattle compiler binary.

    Resolution order:
    1. RATTLE_BINARY environment variable.
    2. ``~/.rattle-mac/bin/rattle`` (rattle-mac default install path).
    3. PATH lookup via shutil.which.
    """
    env_bin = os.environ.get("RATTLE_BINARY")
    if env_bin and Path(env_bin).is_file():
        return env_bin

    mac_bin = Path.home() / ".rattle-mac" / "bin" / "rattle"
    if mac_bin.is_file():
        return str(mac_bin)

    return shutil.which("rattle")


def _uri_to_path(uri: str) -> str:
    """Convert a file:// URI to a filesystem path."""
    if uri.startswith("file://"):
        return urllib.parse.unquote(uri[7:])
    return uri


def _word_at(text: str, position: Position) -> str:
    """Extract the word under *position* in *text*."""
    lines = text.splitlines()
    if position.line >= len(lines):
        return ""
    line = lines[position.line]
    col = position.character

    # Return empty when cursor is not on an identifier character.
    if col >= len(line) or not (line[col].isalnum() or line[col] == "_"):
        return ""

    # Walk left to find word start
    start = col
    while start > 0 and (line[start - 1].isalnum() or line[start - 1] == "_"):
        start -= 1

    # Walk right to find word end
    end = col
    while end < len(line) and (line[end].isalnum() or line[end] == "_"):
        end += 1

    return line[start:end]


def _publish_diagnostics(ls: LanguageServer, uri: str, diagnostics: list) -> None:
    """Publish diagnostics using the pygls 2.x API."""
    ls.text_document_publish_diagnostics(
        PublishDiagnosticsParams(uri=uri, diagnostics=diagnostics)
    )


def _run_diagnostics(ls: LanguageServer, uri: str) -> None:
    """Run rattle build on *uri* and publish resulting diagnostics.

    Executed in a background thread to avoid blocking the LSP event loop.
    """
    rattle = _find_rattle_binary()
    if rattle is None:
        # Cannot run diagnostics without a compiler; clear any stale ones.
        _publish_diagnostics(ls, uri, [])
        return

    file_path = _uri_to_path(uri)
    if not Path(file_path).is_file():
        _publish_diagnostics(ls, uri, [])
        return

    try:
        result = subprocess.run(
            [rattle, "build", "--unproved", file_path],
            capture_output=True,
            text=True,
            timeout=15,
        )
        stderr = result.stderr or ""
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        _publish_diagnostics(ls, uri, [])
        return

    diagnostics = parse_rattle_errors(stderr, uri)
    _publish_diagnostics(ls, uri, diagnostics)


def _schedule_diagnostics(ls: LanguageServer, uri: str) -> None:
    """Spawn a daemon thread to compute and publish diagnostics."""
    t = threading.Thread(target=_run_diagnostics, args=(ls, uri), daemon=True)
    t.start()


# ---------------------------------------------------------------------------
# Feature handlers
# ---------------------------------------------------------------------------

@server.feature(TEXT_DOCUMENT_DID_OPEN)
def did_open(ls: LanguageServer, params: DidOpenTextDocumentParams) -> None:
    """Trigger diagnostics when a Rattle file is opened."""
    uri = params.text_document.uri
    if uri.endswith(".rt"):
        _schedule_diagnostics(ls, uri)


@server.feature(TEXT_DOCUMENT_DID_CHANGE)
def did_change(ls: LanguageServer, params: DidChangeTextDocumentParams) -> None:
    """No-op; we run diagnostics on save only to avoid excess subprocess calls."""


@server.feature(TEXT_DOCUMENT_DID_SAVE)
def did_save(ls: LanguageServer, params: DidSaveTextDocumentParams) -> None:
    """Trigger diagnostics when a Rattle file is saved."""
    uri = params.text_document.uri
    if uri.endswith(".rt"):
        _schedule_diagnostics(ls, uri)


@server.feature(TEXT_DOCUMENT_HOVER)
def hover(ls: LanguageServer, params: HoverParams) -> Hover | None:
    """Return markdown documentation for the word under the cursor."""
    uri = params.text_document.uri
    position = params.position

    doc = ls.workspace.get_text_document(uri)
    text = doc.source if doc else ""

    word = _word_at(text, position)
    if not word:
        return None

    documentation = get_hover(word)
    if documentation is None:
        return None

    return Hover(
        contents=MarkupContent(kind=MarkupKind.Markdown, value=documentation)
    )


@server.feature(TEXT_DOCUMENT_COMPLETION)
def completion(ls: LanguageServer, params: CompletionParams) -> CompletionList:
    """Return keyword, type, and snippet completion items."""
    return CompletionList(
        is_incomplete=False,
        items=get_completion_items(),
    )


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    """Start the LSP server over stdio."""
    server.start_io()


if __name__ == "__main__":
    main()
