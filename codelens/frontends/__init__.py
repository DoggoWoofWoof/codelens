"""Language registry.

Adding a language = write frontends/<lang>.py with a Lowering subclass and add it to FRONTENDS.
Files in OTHER_LANGS still show up in the file tree and on the map, just without any analysis.
"""
from __future__ import annotations

from .. import ir

# extension -> (language label, module, class)
FRONTENDS = {
    ".py": ("python", "python", "PythonFrontend"),
    ".pyw": ("python", "python", "PythonFrontend"),
    ".ipynb": ("python", "python", "PythonFrontend"),
    ".js": ("javascript", "javascript", "JavaScriptFrontend"),
    ".jsx": ("javascript", "javascript", "JavaScriptFrontend"),
    ".mjs": ("javascript", "javascript", "JavaScriptFrontend"),
    ".cjs": ("javascript", "javascript", "JavaScriptFrontend"),
    ".ts": ("typescript", "javascript", "TypeScriptFrontend"),
    ".mts": ("typescript", "javascript", "TypeScriptFrontend"),
    ".tsx": ("typescript", "javascript", "TSXFrontend"),
    ".java": ("java", "java", "JavaFrontend"),
    ".html": ("html", "javascript", "JavaScriptFrontend"),          # the <script> parts
    ".htm": ("html", "javascript", "JavaScriptFrontend"),
    ".go": ("go", "go", "GoFrontend"),
    ".rs": ("rust", "rust", "RustFrontend"),
    ".c": ("c", "c", "CFrontend"),
    ".h": ("c", "c", "CFrontend"),
}

OTHER_LANGS = {
    ".css": "css", ".scss": "css", ".json": "json", ".md": "markdown", ".yml": "yaml",
    ".yaml": "yaml", ".toml": "toml", ".mod": "go.mod", ".sql": "sql", ".sh": "shell", ".bash": "shell", ".ps1": "shell",
    ".cpp": "c++", ".cc": "c++", ".hpp": "c++", ".cs": "c#", ".rb": "ruby", ".php": "php", ".swift": "swift",
    ".kt": "kotlin", ".dart": "dart", ".vue": "vue", ".svelte": "svelte", ".r": "r", ".scala": "scala", ".lua": "lua",
    ".txt": "text", ".xml": "xml", ".ini": "ini", ".cfg": "ini", ".env.example": "ini", ".graphql": "graphql", ".prisma": "prisma",
    ".proto": "proto",
}

_classes: dict = {}
missing: dict = {}            # extension -> the package that is not installed


def frontend_for(ext: str):
    """None when nothing here reads such files, or when the parser for them is not installed."""
    entry = FRONTENDS.get(ext)
    if entry is None or ext in missing:
        return None
    _, module, cls = entry
    if (module, cls) not in _classes:
        from importlib import import_module
        try:
            _classes[(module, cls)] = getattr(import_module(f"{__name__}.{module}"), cls)
        except ModuleNotFoundError as e:
            if not (e.name or "").startswith("tree_sitter_"):
                raise
            missing[ext] = e.name.replace("_", "-")
            return None
    return _classes[(module, cls)]


def needs(path: str) -> list:
    """The grammars a file is parsed with, by name. The website fetches only those a repository uses."""
    ext = path[path.rfind("."):].lower()
    lang = FRONTENDS[ext][0] if ext in FRONTENDS else ""
    return {"typescript": ["tsx" if ext == ".tsx" else "typescript"], "html": ["javascript"], "": []}.get(lang, [lang])


def parse(src: bytes, path: str, ext: str) -> ir.FileIR:
    if ext in (".html", ".htm"):
        from ..lenses.dom import script_mask
        src = script_mask(src.decode("utf-8")).encode("utf-8")
    return frontend_for(ext)(src, path).lower()
