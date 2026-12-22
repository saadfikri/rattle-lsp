# rattle-lsp

Language Server Protocol (LSP) implementation for the [Rattle](https://github.com/anthropics/rattle) programming language.

## Features

- **Diagnostics** — real-time error highlighting via `rattle build --unproved`
- **Hover** — inline documentation for all keywords, contract annotations, and types
- **Completion** — keyword, contract snippet, and type completions with VS Code snippet syntax

## Install

```bash
pip install rattle-lsp
# or
pipx install rattle-lsp
```

## Usage

The server communicates over stdio (standard LSP transport):

```bash
rattle-lsp
```

Configure your editor to launch `rattle-lsp` for `.rt` files.

### VS Code

Use the [rattle-mac VS Code extension](https://marketplace.visualstudio.com/items?itemName=saadfikri.rattle-mac) which bundles LSP support.

### Neovim (nvim-lspconfig)

```lua
require('lspconfig').rattle_lsp.setup({
  cmd = { 'rattle-lsp' },
  filetypes = { 'rattle' },
})
```

## Rattle binary

The server resolves the compiler in this order:

1. `RATTLE_BINARY` environment variable
2. `~/.rattle-mac/bin/rattle` (rattle-mac default)
3. `rattle` on PATH

## Development

```bash
uv venv .venv && uv pip install -e ".[dev]" --python .venv/bin/python
.venv/bin/python -m pytest test/ -q
```

## License

MIT
