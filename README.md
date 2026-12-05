# CodeLens

Give it a GitHub repository or a folder. It reads the code the way a compiler does and draws it, so you can see how it works before you read it.
No AI draws anything, and the repository's code is never run.

**Open it: https://doggowoofwoof.github.io/codelens/**

Nothing to install. Paste a GitHub link, or pick a folder or a zip from your computer. Everything happens in your browser tab: there is no server, and
the page is not allowed to send anything anywhere except to ask GitHub and jsDelivr for public files. The first visit downloads the engine (about 12 MB).

## What you get

| View | What it shows |
| --- | --- |
| Start here | What the repository is, where each picture lives, a guided walk, and a reading list that remembers what you understood |
| Map | Folders and files as a graph, with arrows to what they use. Click a box to go inside it |
| Function | **In short**: what it does in order, what it needs, changes, gives back and relies on. **Steps**: a flowchart you can walk through one step at a time. **Data**: which value feeds which step. **Links**: a graph of who calls it and what it calls. **In Python**: the same steps in Python. **Ideas in it**: the programming ideas it uses |
| Variable | Where a value goes and where it comes from, across functions and files |
| Screens | React, Next, Expo and HTML pages you can click. Each click shows the code behind it |
| Networks | PyTorch and Keras models, layer by layer, with shapes and parameter counts |
| Addresses | The server's routes, who answers them and who asks for them |

Click any name in the code panel to ask about it. Ctrl+K searches.

## On your own computer

The same thing also runs as a small local server. It is faster on big folders, works offline, and can clone private repositories you have access to.
You need Python 3.11 or newer. Set it up once:

    python -m venv .venv
    .venv\Scripts\python -m pip install -r requirements.txt

Then, from this folder:

    .\codelens                    # opens the start page at http://127.0.0.1:8321 (double-clicking codelens.cmd does the same)
    .\codelens owner/repo         # opens a repository straight away
    .\codelens check C:\a\folder  # parses a folder and reports, without the interface

If CodeLens is already open in another terminal, it uses that one. Ctrl+C stops it.

## How it is built

    source -> frontends/ (tree-sitter) -> ir.py -> passes/ -> lenses/ -> api.py (JSON) -> web/blocks/

- `frontends/` turns each language into one shared tree, `ir.py`. To add a language, write one more frontend.
- `passes/` work on that tree only: names, links, data flow, control flow, explanations, concepts, routes, the tour.
- `lenses/` know a library or a kind of project: models, screens, Tailwind, the Python view.
- `api.py` answers questions about a repository. `server.py` passes them on locally. On the website `inbrowser.py` does, with Python running in a web worker (Pyodide).
- `web/blocks/` are the pictures. `graph.js` draws every diagram. To add a view, write a block and add a line to `VIEWS` in `web/app.js`.

GitHub Pages serves this repository as it is, without a build. After changing Python code, refresh the list of files the page loads, then push:

    python -m codelens site

## Limits

- Python, JavaScript, TypeScript, Java, C, Go, Rust and notebooks are read in full. Other files only open as text.
- Nothing runs, so links can be guesses (drawn dashed) and unknown data shows as `{its name}`.
- The Python view is for reading, not for running.
- Vue and Svelte screens are not drawn yet. Rust macros defined in a repository are shown, not expanded.
- The website opens public repositories only; for a private one, pick its folder or zip. GitHub answers 60 questions an hour per address, after which a
  copy from jsDelivr is used. Very large repositories open part by part.
