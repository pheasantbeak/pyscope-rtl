# pyscope-rtl VS Code extension (prototype)

Thin shell over the `pyscope-rtl` Python CLI. All analysis stays in
Python; the extension renders hierarchy, diagrams, FSMs, hover info
and waveform why-tracing inside the editor.

## Features

- Explorer sidebar: instance hierarchy; click an instance for its
  block diagram (SVG in a webview).
- Editor title button / command palette: **pyscope: Show Block Diagram**,
  **pyscope: Show FSM**.
- Hover a signal name: width, clock, drivers, loads.
- CodeLens on FSM modules: state count, click for the diagram.
- **pyscope: Why? (waveform)**: pick signal + waveform + time, get the
  driver tree that explains the value.

## Setup

1. Install pyscope-rtl (`pip install -e ".[all]"` in the repo root, or
   from GitHub) so `pyscope-rtl` is on PATH. Otherwise set
   `pyscope.command` to the full path, e.g.
   `C:\work\pyscope-rtl\.venv\Scripts\pyscope-rtl.exe`.
2. Optional settings: `pyscope.top` (top module), `pyscope.sources`
   (files/folders/filelists; default is the workspace folder).

## Develop / install locally

```bash
cd vscode-extension
npm install
npm run compile
npx @vscode/vsce package   # produces pyscope-rtl-0.1.0.vsix
code --install-extension pyscope-rtl-0.1.0.vsix
```

Or press F5 in VS Code with this folder open to launch an Extension
Development Host.
