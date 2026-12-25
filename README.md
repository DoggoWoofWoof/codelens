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
| Focus | Name one thing ("ultra", "auth", a folder, an address) and get a short path through just that part: what its authors say it is, how it is entered, what it talks to on each side, where to read, then a scored check made only from it. The start page opens on this choice, the course, or a feature |
| Questions | Type a question into Focus ("make ultra cheaper", "why does the report hang", "why is the map slow"). It splits it into a topic and symptoms (slow, cost, hangs, fails, wrong, add) and shows, from that part only: where one run starts, the options the code sets on each library it leans on (an agent SDK, an HTTP client, a database driver), the levers for that symptom (model calls, limits, calls that leave the process, time limits, retries, caches, streaming, dropped errors, loading flags), suspects (a call with no time limit near it, an error caught and dropped), and how it is measured today |
| History | A question page also reads git history for the files it covers. You see the files there that needed the most fixes and the past fixes whose symptom or levers match, each with the functions it targeted. Guess what a fix changed, then open its whole diff in Check a change. Each fix is also read as moves: CodeLens parses every changed function before and after and names what changed in its structure (an option added to a call, such as a time limit on a request; an empty catch given a body; a guard put in front; a null check; an await; a call taken out of a loop; a hook given a dependency; a number changed). Moves read the same in any repository and language, so they carry over. A question page about a symptom lists the moves past fixes for that symptom made more often than other fixes (fixes for slow took a call out of a loop, fixes for hangs raised a number given to a call), and under each, the places in the files you asked about where it could be made (an await inside a loop, a call given a number, a call to that function without that option, an empty catch). For an "add" question you see how features were added there and which kinds of file they changed together. `python -m codelens learn <folder> ...` or `learn --repo owner/name ...` (a shallow clone, deleted after; needs `gh`) reads many repositories into `~/.codelens/learned.json`: for each symptom, which kinds of lever fixes touched; which kinds of file features changed together; and the forms of lines fixes took out. Every project then uses it: levers that past fixes touched come first, and a line written the way fixes keep removing is marked. Only counts, line forms (names become x, strings '') and move names (which keep the name of the function called, such as get or fetch) are kept, never code or commit messages. A repository named with `--repo` and not pushed to since its last read is skipped. A commit's kind comes from its subject (`fix:`, `feat:`, "no longer", "always", "refactor") or, for a plain sentence, from its diff's shape. Nothing goes in as it is read. Commits by bots, version bumps, merges, reverts and the commits they took back are left out, and so are lockfiles and generated files. A repository with fewer than 20 readable commits is skipped. One that shares half its commits with a repository already in (a fork, mirror or template copy) is held until you `--accept` it. Kinds guessed from words count only when the commits labelled `fix:`/`feat:` confirm those guesses at least 60% of the time. One long history weighs at most 400 fixes. A commit counts once however many files it touched; a big one is read across its whole list of files (at most 40 parsed), not cut. Moves are counted over the functions a commit changed, not per commit, so a big commit does not make every move look common. Being a fix is not a shape: fixes and features add guards and null checks about equally, so `--review` shows that only as information. A symptom's move is used when fixes for that symptom made it more often than the other fixes did, in at least two repositories and in more than not, by at least 20 functions, and when it passes in none of 40 runs with each repository's symptoms shuffled among its own fixes. Thousands of pairs are tested, so the whole gate is also run on data whose symptoms are shuffled, where there is nothing to find: if it passes a link there on average, no link is used (`learn --review` shows both counts). On nine private repositories read so far, a looser gate passed 14 links on shuffled data for 16 on the real data; this one passes 0.2 by luck and keeps 1: slow → moved a call out of a loop, held in 3 of 3 repositories. A symptom's levers are used to order a page only when they hold up on repositories they were not learned from: each repository is left out in turn and predicted from the rest. A removed line form counts only when fixes in two repositories took it out, more often than other commits did. `learn --dry` shows what would be added, `--review` what was kept, held back and why, and `--drop` takes a repository out |
| Explain it back | A question finishes only when your own cause chain holds: one step a line, each `path:line` with what happens there. Every step is checked without a model: the line exists, your words are on it or in its function, and the run can go from each step to the next (same file, an import, a request answered there, or a call by name). You also name the experiment that would prove it and answer a what-if. "Real cause" / "Not it" on each lever, and patterns you add, are kept in `~/.codelens/learned.json` (or `$CODELENS_HOME`) and used on every project after: levers that mattered rise, forms you ruled out three times disappear |
| Course | The repository as a system design course: rules, ways in, data, architecture, flows, features, edges, how it changes, then a real contribution, each module with recall questions and a check. Lists the files a tool writes (never edit those by hand) and the authors' house rules. **Copy tutor brief** gives the facts, with file and line, to a Socratic tutor ([skills/repo-tutor](skills/repo-tutor/SKILL.md)) |
| Features | Every request the program sends, grouped into features and traced the way a change travels: the screen it is shown on, the code that sets it going (followed through names put on objects, and from generated files back to their source), the function that sends, the address, and the tests that reach it |
| In order | The way to learn a repository: what it is for, where it is entered (pages, servers and their addresses, programs, scripts, notebooks, the front file of a library), then every part in the order the program uses it. It begins with how the program is used: the README's commands, in its own words, each matched to the file it runs. Each way in says what sets it going (opening the page, a request for an address, a command), the options, environment settings and settings it reads, and its chapters, named by the author's own comments. Each function comes with the line that needs it and what sets it off (a click, an event, a timer, a thread), each class with what it keeps and what it can do, and each new file with why its functions live together. Every repository also gets a guide: the order to learn the ideas in, chapter by chapter, from what everything else is built on, through what is made from it, to the programs that put it all to work. It is worked out from the code (what builds on what, which class makes which, the docstrings, the author's comments and the README). It also teaches the ideas the code is built from: about 130 of them (backpropagation, self-attention, a hash table, an append-only log, a B-tree, MVCC, Raft, leases, containers, middleware, content-addressed storage, and more) are written up once, by hand, with what each is and why it works, together with the signs each one leaves in code. Where a part of the repository shows those signs, its chapter is named after the idea and carries that write-up, and a class whose methods hold different ideas is split into a chapter for each. An idea that is not in the list is not found, and the signs can mislead, so each box is likely rather than certain. A few well-known repositories (micrograd, nanoGPT, CodeLens itself) get one written by hand instead, shipped as text |
| Layers | How the repository is built: its parts stacked so each uses only the parts below it, the base at the bottom and the ways in on top, with arrows to what each uses. Click a part to light up what it uses and what uses it, with the names that cross. Begin at the base to learn it, at the top to see what it does |
| Map | Folders and files as a graph, with arrows to what they use. Click a box to go inside it |
| Actions | One thing the program does, end to end: pick a way in (a page opening, a web address, a command) and see every function it passes through, in order, across files and languages, each under the step that sets it to work, including candidate implementations for interfaces and overridden methods. A step that runs later, on a click or a timer, is its own action. **Guess as you go** hides each step until you have guessed which function runs |
| Data & State | The domain models, structs and classes that hold state across files: fields kept, creators, mutating methods and callers, readers, and database tables |
| Function | **In short**: why it is needed (the road from where the program begins, and what each caller does with its answer), what it does in order with the author's own comments beside each step, where its inputs come from, and what data it shares with other functions. **Steps**: a flowchart you can walk through one step at a time. **Walk it**: follow the function line by line with example inputs you type, stand-ins for what comes from outside, calls it would make, the data shapes it reads, and guesses you can flip. **Data**: which value feeds which step. **Links**: a graph of who calls it and what it calls. **In Python**: the same steps in Python. **Ideas in it**: the programming ideas it uses |
| Variable | Where a value goes and where it comes from, across functions and files |
| Practice | Guess first, then look: ten questions at a time made from the code (who calls what, where a thing is written, which part uses which, what reaches outside, what the author's comment says). Every wrong choice is checked to be wrong, every answer comes with the line that proves it, and the ones you miss are asked again first |
| Check a change | Paste a diff or pull request `.diff`, or read git history (using `.git` directly in the browser or local `git`), guess-first: which parts it touches, which need a line-by-line read, who depends on them, and which tests reach them |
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
- `passes/` work on that tree only: names, links, data flow, control flow, explanations, concepts, routes, the tour. `notes.py` files the author's comments under the lines they talk about, `context.py` says why a function is needed, `walk.py` lays out the order to learn the whole repository in, and `usage.py` finds how it is run: commands, options, settings and what sets each part going. `learn.py` works out a guide for any repository (chapters in the order things are built on each other), `patterns.py` holds the ideas it teaches and the signs that give each one away, and `guides.py` holds the hand-written guides that take its place.
- `lenses/` know a library or a kind of project: models, screens, Tailwind, the Python view.
- `api.py` answers questions about a repository. `server.py` passes them on locally. On the website `inbrowser.py` does, with Python running in a web worker (Pyodide).
- `web/blocks/` are the pictures. `graph.js` draws every diagram. To add a view, write a block and add a line to `VIEWS` in `web/app.js`.

GitHub Pages serves this repository as it is, without a build. After changing Python code, refresh the list of files the page loads, then push:

    python -m codelens site

After changing the ideas (`passes/patterns.py`) or the guide (`passes/learn.py`), check that the guides of the repositories in `checks/ideas.json` still teach what they should and nothing they should not. Clone those repositories into one folder first; they are only read, never run:

    python checks/check_ideas.py <folder of clones>

## Limits

- Python, JavaScript, TypeScript, Java, C, Go, Rust and notebooks are read in full. Other files only open as text.
- Nothing runs, so links can be guesses (drawn dashed) and unknown data shows as `{its name}`.
- Code copied in from other projects (folders named `deps`, `vendor` or `third_party`) is left out, so Redis is shown without the Lua and jemalloc it carries.
- The Python view is for reading, not for running.
- Vue and Svelte screens are not drawn yet. Rust macros defined in a repository are shown, not expanded.
- The website opens public repositories only; for a private one, pick its folder or zip. GitHub answers 60 questions an hour per address, after which a
  copy from jsDelivr is used. Very large repositories open part by part.
