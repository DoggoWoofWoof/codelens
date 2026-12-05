"""Tailwind class names -> CSS, for the classes a page really uses.

Not the full framework: the everyday utilities, the variants (hover:, md:, dark:, data-[state=open]:), arbitrary
values in [brackets], and the project's own colours from tailwind.config or @theme. Unknown classes give nothing.
"""
from __future__ import annotations

import re

_SHADES = ("50", "100", "200", "300", "400", "500", "600", "700", "800", "900", "950")
_PALETTE = """slate f8fafc f1f5f9 e2e8f0 cbd5e1 94a3b8 64748b 475569 334155 1e293b 0f172a 020617
gray f9fafb f3f4f6 e5e7eb d1d5db 9ca3af 6b7280 4b5563 374151 1f2937 111827 030712
zinc fafafa f4f4f5 e4e4e7 d4d4d8 a1a1aa 71717a 52525b 3f3f46 27272a 18181b 09090b
neutral fafafa f5f5f5 e5e5e5 d4d4d4 a3a3a3 737373 525252 404040 262626 171717 0a0a0a
stone fafaf9 f5f5f4 e7e5e4 d6d3d1 a8a29e 78716c 57534e 44403c 292524 1c1917 0c0a09
red fef2f2 fee2e2 fecaca fca5a5 f87171 ef4444 dc2626 b91c1c 991b1b 7f1d1d 450a0a
orange fff7ed ffedd5 fed7aa fdba74 fb923c f97316 ea580c c2410c 9a3412 7c2d12 431407
amber fffbeb fef3c7 fde68a fcd34d fbbf24 f59e0b d97706 b45309 92400e 78350f 451a03
yellow fefce8 fef9c3 fef08a fde047 facc15 eab308 ca8a04 a16207 854d0e 713f12 422006
lime f7fee7 ecfccb d9f99d bef264 a3e635 84cc16 65a30d 4d7c0f 3f6212 365314 1a2e05
green f0fdf4 dcfce7 bbf7d0 86efac 4ade80 22c55e 16a34a 15803d 166534 14532d 052e16
emerald ecfdf5 d1fae5 a7f3d0 6ee7b7 34d399 10b981 059669 047857 065f46 064e3b 022c22
teal f0fdfa ccfbf1 99f6e4 5eead4 2dd4bf 14b8a6 0d9488 0f766e 115e59 134e4a 042f2e
cyan ecfeff cffafe a5f3fc 67e8f9 22d3ee 06b6d4 0891b2 0e7490 155e75 164e63 083344
sky f0f9ff e0f2fe bae6fd 7dd3fc 38bdf8 0ea5e9 0284c7 0369a1 075985 0c4a6e 082f49
blue eff6ff dbeafe bfdbfe 93c5fd 60a5fa 3b82f6 2563eb 1d4ed8 1e40af 1e3a8a 172554
indigo eef2ff e0e7ff c7d2fe a5b4fc 818cf8 6366f1 4f46e5 4338ca 3730a3 312e81 1e1b4b
violet f5f3ff ede9fe ddd6fe c4b5fd a78bfa 8b5cf6 7c3aed 6d28d9 5b21b6 4c1d95 2e1065
purple faf5ff f3e8ff e9d5ff d8b4fe c084fc a855f7 9333ea 7e22ce 6b21a8 581c87 3b0764
fuchsia fdf4ff fae8ff f5d0fe f0abfc e879f9 d946ef c026d3 a21caf 86198f 701a75 4a044e
pink fdf2f8 fce7f3 fbcfe8 f9a8d4 f472b6 ec4899 db2777 be185d 9d174d 831843 500724
rose fff1f2 ffe4e6 fecdd3 fda4af fb7185 f43f5e e11d48 be123c 9f1239 881337 4c0519"""
COLORS = {"black": "#000", "white": "#fff", "transparent": "transparent", "current": "currentColor", "inherit": "inherit"}
for _line in _PALETTE.split("\n"):
    _n, *_hex = _line.split()
    COLORS.update({f"{_n}-{s}": "#" + h for s, h in zip(_SHADES, _hex)})

SCREENS = {"sm": 640, "md": 768, "lg": 1024, "xl": 1280, "2xl": 1536}
TEXT = {"xs": (".75rem", "1rem"), "sm": (".875rem", "1.25rem"), "base": ("1rem", "1.5rem"), "lg": ("1.125rem", "1.75rem"), "xl": ("1.25rem", "1.75rem"), "2xl": ("1.5rem", "2rem"), "3xl": ("1.875rem", "2.25rem"),
        "4xl": ("2.25rem", "2.5rem"), "5xl": ("3rem", "1"), "6xl": ("3.75rem", "1"), "7xl": ("4.5rem", "1"), "8xl": ("6rem", "1"), "9xl": ("8rem", "1")}
WEIGHT = dict(thin=100, extralight=200, light=300, normal=400, medium=500, semibold=600, bold=700, extrabold=800, black=900)
RADIUS = {"": ".25rem", "none": "0", "xs": ".125rem", "sm": ".125rem", "md": ".375rem", "lg": ".5rem", "xl": ".75rem", "2xl": "1rem", "3xl": "1.5rem", "4xl": "2rem", "full": "9999px"}
SHADOW = {"": "0 1px 3px rgb(0 0 0/.1),0 1px 2px -1px rgb(0 0 0/.1)", "xs": "0 1px 2px rgb(0 0 0/.05)", "sm": "0 1px 2px rgb(0 0 0/.05)", "md": "0 4px 6px -1px rgb(0 0 0/.1),0 2px 4px -2px rgb(0 0 0/.1)", "lg": "0 10px 15px -3px rgb(0 0 0/.1),0 4px 6px -4px rgb(0 0 0/.1)",
          "xl": "0 20px 25px -5px rgb(0 0 0/.1),0 8px 10px -6px rgb(0 0 0/.1)", "2xl": "0 25px 50px -12px rgb(0 0 0/.25)", "inner": "inset 0 2px 4px rgb(0 0 0/.05)", "none": "none"}
WIDTHS = {"3xs": "16rem", "2xs": "18rem", "xs": "20rem", "sm": "24rem", "md": "28rem", "lg": "32rem", "xl": "36rem", "2xl": "42rem", "3xl": "48rem", "4xl": "56rem", "5xl": "64rem", "6xl": "72rem", "7xl": "80rem", "prose": "65ch",
          "screen-sm": "640px", "screen-md": "768px", "screen-lg": "1024px", "screen-xl": "1280px", "screen-2xl": "1536px"}
BLUR = {"": "8px", "none": "0", "xs": "4px", "sm": "4px", "md": "12px", "lg": "16px", "xl": "24px", "2xl": "40px", "3xl": "64px"}

ONE = {  # whole class -> declarations
    "block": "display:block", "inline-block": "display:inline-block", "inline": "display:inline", "flex": "display:flex", "inline-flex": "display:inline-flex", "grid": "display:grid", "inline-grid": "display:inline-grid", "hidden": "display:none",
    "contents": "display:contents", "table": "display:table", "table-row": "display:table-row", "table-cell": "display:table-cell", "flow-root": "display:flow-root", "static": "position:static", "fixed": "position:fixed", "absolute": "position:absolute",
    "relative": "position:relative", "sticky": "position:sticky", "visible": "visibility:visible", "invisible": "visibility:hidden", "isolate": "isolation:isolate",
    "flex-row": "flex-direction:row", "flex-col": "flex-direction:column", "flex-row-reverse": "flex-direction:row-reverse", "flex-col-reverse": "flex-direction:column-reverse", "flex-wrap": "flex-wrap:wrap", "flex-nowrap": "flex-wrap:nowrap",
    "flex-1": "flex:1 1 0%", "flex-auto": "flex:1 1 auto", "flex-initial": "flex:0 1 auto", "flex-none": "flex:none", "grow": "flex-grow:1", "flex-grow": "flex-grow:1", "grow-0": "flex-grow:0", "shrink": "flex-shrink:1", "shrink-0": "flex-shrink:0", "flex-shrink-0": "flex-shrink:0",
    "italic": "font-style:italic", "not-italic": "font-style:normal", "underline": "text-decoration-line:underline", "line-through": "text-decoration-line:line-through", "no-underline": "text-decoration-line:none", "uppercase": "text-transform:uppercase",
    "lowercase": "text-transform:lowercase", "capitalize": "text-transform:capitalize", "normal-case": "text-transform:none", "truncate": "overflow:hidden;text-overflow:ellipsis;white-space:nowrap", "text-ellipsis": "text-overflow:ellipsis",
    "text-left": "text-align:left", "text-center": "text-align:center", "text-right": "text-align:right", "text-justify": "text-align:justify", "text-balance": "text-wrap:balance", "text-pretty": "text-wrap:pretty", "text-wrap": "text-wrap:wrap", "text-nowrap": "text-wrap:nowrap",
    "break-words": "overflow-wrap:break-word", "break-all": "word-break:break-all", "break-normal": "word-break:normal", "antialiased": "-webkit-font-smoothing:antialiased", "tabular-nums": "font-variant-numeric:tabular-nums",
    "sr-only": "position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip:rect(0,0,0,0);white-space:nowrap;border-width:0", "not-sr-only": "position:static;width:auto;height:auto;margin:0;overflow:visible;clip:auto",
    "container": "width:100%;max-width:80rem", "mx-auto": "margin-left:auto;margin-right:auto", "box-border": "box-sizing:border-box", "box-content": "box-sizing:content-box", "border-collapse": "border-collapse:collapse", "border-separate": "border-collapse:separate",
    "table-auto": "table-layout:auto", "table-fixed": "table-layout:fixed", "pointer-events-none": "pointer-events:none", "pointer-events-auto": "pointer-events:auto", "select-none": "user-select:none", "select-text": "user-select:text", "select-all": "user-select:all",
    "resize-none": "resize:none", "resize": "resize:both", "resize-y": "resize:vertical", "appearance-none": "appearance:none", "outline-none": "outline:2px solid transparent;outline-offset:2px", "outline-hidden": "outline:none", "outline": "outline-style:solid;outline-width:1px",
    "transform": "", "transition-none": "transition:none", "animate-none": "animation:none", "list-none": "list-style:none", "list-disc": "list-style-type:disc", "list-decimal": "list-style-type:decimal", "list-inside": "list-style-position:inside", "list-outside": "list-style-position:outside",
    "object-cover": "object-fit:cover", "object-contain": "object-fit:contain", "object-fill": "object-fit:fill", "object-center": "object-position:center", "object-top": "object-position:top", "bg-cover": "background-size:cover", "bg-contain": "background-size:contain", "bg-center": "background-position:center",
    "bg-no-repeat": "background-repeat:no-repeat", "bg-fixed": "background-attachment:fixed", "bg-clip-text": "-webkit-background-clip:text;background-clip:text", "bg-none": "background-image:none", "grayscale": "filter:grayscale(100%)", "invert": "filter:invert(100%)", "align-middle": "vertical-align:middle", "align-top": "vertical-align:top", "align-bottom": "vertical-align:bottom", "align-baseline": "vertical-align:baseline",
    "ring-inset": "--tw-ring-inset:inset", "divide-dashed": "", "size-full": "width:100%;height:100%", "touch-none": "touch-action:none", "snap-x": "scroll-snap-type:x mandatory", "snap-start": "scroll-snap-align:start", "snap-center": "scroll-snap-align:center", "scroll-smooth": "scroll-behavior:smooth",
    "animate-spin": "animation:tw-spin 1s linear infinite", "animate-pulse": "animation:tw-pulse 2s cubic-bezier(.4,0,.6,1) infinite", "animate-bounce": "animation:tw-bounce 1s infinite", "animate-ping": "animation:tw-ping 1s cubic-bezier(0,0,.2,1) infinite",
}
_JUSTIFY = {"start": "flex-start", "end": "flex-end", "center": "center", "between": "space-between", "around": "space-around", "evenly": "space-evenly", "stretch": "stretch", "normal": "normal"}
_ALIGN = {"start": "flex-start", "end": "flex-end", "center": "center", "baseline": "baseline", "stretch": "stretch"}
SIDES = {"": ("",), "x": ("-left", "-right"), "y": ("-top", "-bottom"), "t": ("-top",), "r": ("-right",), "b": ("-bottom",), "l": ("-left",), "s": ("-inline-start",), "e": ("-inline-end",)}
CORNERS = {"": ("",), "t": ("-top-left", "-top-right"), "b": ("-bottom-left", "-bottom-right"), "l": ("-top-left", "-bottom-left"), "r": ("-top-right", "-bottom-right"), "tl": ("-top-left",), "tr": ("-top-right",), "bl": ("-bottom-left",), "br": ("-bottom-right",)}
PSEUDO = {"hover": ":hover", "focus": ":focus", "active": ":active", "visited": ":visited", "disabled": ":disabled", "checked": ":checked", "required": ":required", "invalid": ":invalid", "first": ":first-child", "last": ":last-child", "odd": ":nth-child(odd)", "even": ":nth-child(even)",
          "focus-within": ":focus-within", "focus-visible": ":focus-visible", "placeholder": "::placeholder", "before": "::before", "after": "::after", "empty": ":empty", "selection": "::selection", "marker": "::marker", "file": "::file-selector-button", "open": "[open]", "only": ":only-child", "read-only": ":read-only", "enabled": ":enabled"}
KEYFRAMES = "@keyframes tw-spin{to{transform:rotate(360deg)}}@keyframes tw-pulse{50%{opacity:.5}}@keyframes tw-bounce{0%,100%{transform:translateY(-25%)}50%{transform:none}}@keyframes tw-ping{75%,100%{transform:scale(2);opacity:0}}"
TRANSFORM = "transform:translate(var(--tw-x,0),var(--tw-y,0)) rotate(var(--tw-r,0)) skewX(var(--tw-kx,0)) scaleX(var(--tw-sx,1)) scaleY(var(--tw-sy,1))"
RING = "box-shadow:var(--tw-ring-inset,) 0 0 0 calc(var(--tw-ring-w,0px) + var(--tw-ring-o,0px)) var(--tw-ring-c,rgb(59 130 246/.5)),var(--tw-shadow,0 0 #0000)"
RESET = """*,::before,::after{box-sizing:border-box;border:0 solid;border-color:var(--tw-border,#e5e7eb)}html{line-height:1.5;font-family:ui-sans-serif,system-ui,sans-serif;-webkit-text-size-adjust:100%}body{margin:0;line-height:inherit}
h1,h2,h3,h4,h5,h6{font-size:inherit;font-weight:inherit}a{color:inherit;text-decoration:inherit}b,strong{font-weight:bolder}code,pre,kbd{font-family:ui-monospace,monospace;font-size:1em}table{text-indent:0;border-color:inherit;border-collapse:collapse}
button,input,select,textarea{font:inherit;letter-spacing:inherit;color:inherit;margin:0;padding:0}button,[type=button],[type=submit]{-webkit-appearance:button;background-color:transparent;background-image:none}blockquote,dl,dd,h1,h2,h3,h4,h5,h6,hr,figure,p,pre{margin:0}
fieldset,legend{margin:0;padding:0}ol,ul,menu{list-style:none;margin:0;padding:0}textarea{resize:vertical}input::placeholder,textarea::placeholder{color:#9ca3af}button,[role=button]{cursor:pointer}img,svg,video,canvas{display:block;vertical-align:middle}img,video{max-width:100%;height:auto}hr{height:0;border-top-width:1px}"""


def flatten(colors, prefix="") -> dict:
    """{primary: {DEFAULT: .., foreground: ..}} -> {"primary": .., "primary-foreground": ..}"""
    out = {}
    for k, v in (colors or {}).items() if isinstance(colors, dict) else ():
        name = prefix.rstrip("-") if k == "DEFAULT" else f"{prefix}{k}"
        if isinstance(v, dict):
            out.update(flatten(v, name + "-"))
        elif isinstance(v, str):
            out[name] = v
    return out


def split(s, ch):
    """Split on ch outside brackets."""
    out, depth, cur = [], 0, ""
    for c in s:
        depth += (c in "[(") - (c in "])")
        if c == ch and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += c
    return [*out, cur]


def esc(cls):
    return re.sub(r"^(\d)", r"\\3\1 ", re.sub(r"([^\w-])", r"\\\1", cls))


def spaced(v):
    """calc(100%-2rem) needs spaces round the minus; the dash in var(--a-2) must stay."""
    if not re.match(r"(calc|min|max|clamp)\(", v):
        return v
    return "".join(p if p.startswith("var(") else re.sub(r"(?<=[\w%)])\s*([-+*/])\s*(?=[\d.(]|$)", r" \1 ", p) for p in re.split(r"(var\([^()]*\))", v))


def safe(v):
    """An arbitrary value may not leave its declaration."""
    return re.sub(r"[{};<>]|/\*", "", v)


class Tailwind:
    def __init__(self, theme=None, css="", dark_class=True):
        """theme: the evaluated `theme` object of a tailwind.config; css: the project's global CSS (for @theme)."""
        theme = theme or {}
        ext = theme.get("extend") if isinstance(theme.get("extend"), dict) else {}
        base = flatten(theme["colors"]) if isinstance(theme.get("colors"), dict) else COLORS
        self.colors = {**base, **flatten(ext.get("colors"))}
        self.vars = {}
        for block in re.findall(r"@theme[^{]*\{([^}]*)\}", css):
            for k, v in re.findall(r"--([\w-]+)\s*:\s*([^;]+)", block):
                self.vars[k] = v.strip()
                if k.startswith("color-"):
                    self.colors[k[6:]] = v.strip() if "inline" in css else f"var(--{k})"
        self.named = {k: {**(theme.get(k) if isinstance(theme.get(k), dict) else {}), **(ext.get(k) if isinstance(ext.get(k), dict) else {})}
                      for k in ("spacing", "borderRadius", "fontFamily", "fontSize", "boxShadow", "maxWidth", "width", "height", "backgroundImage", "animation", "screens")}
        self.screens = {**SCREENS, **{k: int(re.sub(r"\D", "", v)) for k, v in self.named["screens"].items() if isinstance(v, str) and re.fullmatch(r"\d+px", v)}}
        self.dark_class = dark_class
        self.memo = {}

    # -------------------------------------------------------------- values

    def color(self, v):
        name, _, alpha = v.partition("/") if not v.startswith("[") else (re.sub(r"\]/.*$", "]", v), "", v.rpartition("]/")[2] if "]/" in v else "")
        if name.startswith("[") and name.endswith("]"):
            c = safe(name[1:-1].replace("_", " "))
            if c.startswith("--"):
                c = f"var({c})"
            c = c.removeprefix("color:")
            if not re.match(r"#|rgb|hsl|okl|lab|lch|var\(|color|[a-z]+$", c):
                return None
        elif name.startswith("(--"):
            c = f"var({safe(name[1:-1])})"
        else:
            c = self.colors.get(name)
            if c is None:
                return None
            c = safe(c)
        if "<alpha-value>" in (self.colors.get(name) or ""):
            c = re.sub(r"\s*/?\s*alpha-value", "", c)
        if alpha:
            a = alpha.strip("[]")
            try:
                pct = float(a) * (100 if "." in a and float(a) <= 1 else 1) if not a.endswith("%") else float(a[:-1])
            except ValueError:
                return c
            return f"color-mix(in srgb,{c} {pct:g}%,transparent)"
        return c

    def size(self, v, scale="spacing"):
        if v.startswith("[") and v.endswith("]"):
            x = spaced(safe(v[1:-1].replace("_", " ")))
            return f"var({x})" if x.startswith("--") else x if re.match(r"[-\d.]|calc|min|max|clamp|var|auto|fit|[a-z-]+\(", x) else None
        if v.startswith("(--"):
            return f"var({safe(v[1:-1])})"
        for group in (scale, "spacing"):
            n = self.named.get(group, {}).get(v)
            if isinstance(n, str):
                return safe(n)
        if v == "px":
            return "1px"
        if v == "full":
            return "100%"
        if v == "auto":
            return "auto"
        if re.fullmatch(r"\d+(\.\d+)?", v):
            return f"{float(v) * .25:g}rem" if float(v) else "0px"
        m = re.fullmatch(r"(\d+)/(\d+)", v)
        return f"{int(m[1]) * 100 / int(m[2]):.6g}%" if m and int(m[2]) else {"min": "min-content", "max": "max-content", "fit": "fit-content"}.get(v)

    # --------------------------------------------------------------- one class

    def decl(self, c, neg=""):
        """(declarations, order, selector suffix) or None"""
        if c in ONE:
            return ONE[c], 1 if c != "container" else 0, ""
        m = re.fullmatch(r"\[([\w-]+):(.+)\]", c)
        if m:
            return f"{safe(m[1])}:{safe(m[2].replace('_', ' '))}", 9, ""
        k, _, v = c.partition("-")
        if c.startswith("(") or not v and k not in ("rounded", "border", "shadow", "ring", "blur", "transition", "divide", "filter", "grayscale", "outline"):
            return None
        n = lambda x: None if x is None else x if not neg else "0px" if x == "0px" else f"calc({x} * -1)"
        if k in ("p", "px", "py", "pt", "pr", "pb", "pl", "ps", "pe", "m", "mx", "my", "mt", "mr", "mb", "ml", "ms", "me"):
            s = n(self.size(v))
            return (";".join(f"{'padding' if k[0] == 'p' else 'margin'}{x}:{s}" for x in SIDES[k[1:]]), 2 + min(len(k) - 1, 1) + (k[1:] in ("t", "r", "b", "l", "s", "e")), "") if s else None
        if k in ("w", "h", "size", "min", "max", "basis"):
            if k in ("min", "max"):
                axis, _, v = v.partition("-")
                p = f"{k}-{'width' if axis == 'w' else 'height'}" if axis in ("w", "h") else None
            else:
                axis, p = k, {"w": "width", "h": "height", "size": "width", "basis": "flex-basis"}[k]
            if p is None or not v:
                return None
            s = ("100vw" if axis == "w" else "100vh") if v == "screen" else {"dvh": "100dvh", "svh": "100svh", "svw": "100svw"}.get(v) or ("none" if v == "none" else (WIDTHS.get(v) if axis != "h" else None) or self.size(v, "maxWidth" if k == "max" else "height" if axis == "h" else "width"))
            return (f"{p}:{s}" + (f";height:{s}" if k == "size" else ""), 4, "") if s else None
        if k in ("top", "right", "bottom", "left", "inset", "start", "end"):
            sides = {"inset": ("inset",)}.get(k, ({"start": "inset-inline-start", "end": "inset-inline-end"}.get(k, k),))
            if k == "inset" and v[:2] in ("x-", "y-"):
                sides, v = (("left", "right") if v[0] == "x" else ("top", "bottom")), v[2:]
            s = n(self.size(v))
            return (";".join(f"{x}:{s}" for x in sides), 2 + (k != "inset"), "") if s else None
        if k in ("gap", "space"):
            axis = v[0] if v[:2] in ("x-", "y-") else ""
            s = n(self.size(v[2:] if axis else v))
            if k == "gap":
                return (f"{ {'x': 'column-', 'y': 'row-', '': ''}[axis]}gap:{s}", 2 + bool(axis), "") if s else None
            if v.endswith("reverse"):
                return None
            return (f"margin-{'left' if axis == 'x' else 'top'}:{s}", 2, ">:not(:first-child)") if s and axis else None
        if k == "text":
            if v in self.named["fontSize"]:
                f = self.named["fontSize"][v]
                f = f if isinstance(f, (list, tuple)) else [f]
                lh = f[1] if len(f) > 1 else None
                lh = lh.get("lineHeight") if isinstance(lh, dict) else lh
                return f"font-size:{safe(str(f[0]))}" + (f";line-height:{safe(str(lh))}" if lh else ""), 5, ""
            base, _, lead = v.partition("/")
            if base in TEXT:
                return f"font-size:{TEXT[base][0]};line-height:{TEXT[base][1] if not lead else self.size(lead) or lead}", 5, ""
            s = self.size(v) if v.startswith("[") and re.match(r"\[(length:)?[\d.]|\[(calc|clamp|min|max)", v) else None
            if s:
                return f"font-size:{s}", 5, ""
            col = self.color(v)
            return (f"color:{col}", 6, "") if col else None
        if k == "font":
            if v in WEIGHT:
                return f"font-weight:{WEIGHT[v]}", 6, ""
            fam = self.named["fontFamily"].get(v) or self.vars.get(f"font-{v}") or {"sans": "ui-sans-serif,system-ui,sans-serif", "serif": "ui-serif,Georgia,serif", "mono": "ui-monospace,Consolas,monospace"}.get(v)
            if isinstance(fam, (list, tuple)):
                fam = ",".join(str(x) for x in fam if isinstance(x, str))
            return (f"font-family:{safe(fam)}", 6, "") if isinstance(fam, str) else (f"font-weight:{v[1:-1]}", 6, "") if re.fullmatch(r"\[\d+\]", v) else None
        if k == "leading":
            s = {"none": "1", "tight": "1.25", "snug": "1.375", "normal": "1.5", "relaxed": "1.625", "loose": "2"}.get(v) or self.size(v)
            return (f"line-height:{s}", 6, "") if s else None
        if k == "tracking":
            s = {"tighter": "-.05em", "tight": "-.025em", "normal": "0", "wide": ".025em", "wider": ".05em", "widest": ".1em"}.get(v) or self.size(v)
            return (f"letter-spacing:{n(s) if neg else s}", 6, "") if s else None
        if k == "bg":
            if v.startswith(("gradient-to-", "linear-to-")):
                d = {"t": "top", "r": "right", "b": "bottom", "l": "left"}
                to = " ".join(d.get(x, "") for x in v.rsplit("-", 1)[1])
                return f"background-image:linear-gradient(to {to},var(--tw-from,transparent),var(--tw-via,) var(--tw-to,transparent))", 6, ""
            img = self.named["backgroundImage"].get(v)
            if isinstance(img, str):
                return f"background-image:{safe(img)}", 6, ""
            if v.startswith("[") and re.match(r"\[(linear|radial|conic)-gradient", v):
                return f"background-image:{safe(v[1:-1].replace('_', ' '))}", 6, ""
            col = self.color(v)
            return (f"background-color:{col}", 5, "") if col else None
        if k in ("from", "via", "to"):
            col = self.color(v)
            return (f"--tw-{k}:{col}{',' if k == 'via' else ''}", 5, "") if col else None
        if k == "rounded":
            side, _, r = v.partition("-") if v.split("-")[0] in CORNERS and v else ("", "", v)
            r = self.named["borderRadius"].get(r or "DEFAULT") or self.vars.get(f"radius-{r}") or RADIUS.get(r) or self.size(r)
            return (";".join(f"border{x}-radius:{safe(r)}" for x in CORNERS[side]), 4 + (len(side) > 0) + (len(side) > 1), "") if isinstance(r, str) else None
        if k in ("border", "divide"):
            suffix, side, w = "", "", v
            if k == "divide":
                suffix = ">:not(:first-child)"
                if v[:1] in ("x", "y") and (len(v) == 1 or v[1] == "-"):
                    side, w = ("l" if v[0] == "x" else "t"), v[2:]
                    return f"border{SIDES[side][0]}-width:{w or 1}px", 5, suffix
            elif v.split("-")[0] in ("x", "y", "t", "r", "b", "l", "s", "e"):
                side, _, w = v.partition("-")
            if w in ("", "0", "2", "4", "8") or re.fullmatch(r"\[[\d.]+(px|rem|em)\]", w):
                w = w.strip("[]") or "1"
                return ";".join(f"border{x}-width:{w if not w.isdigit() else w + 'px'}" for x in SIDES[side]), 4 + bool(side), suffix
            if w in ("solid", "dashed", "dotted", "double", "none", "hidden"):
                return f"border-style:{w}", 4, suffix
            col = self.color(w)
            return (";".join(f"border{x}-color:{col}" for x in SIDES[side]), 6 + bool(side), suffix) if col else None
        if k == "shadow":
            s = self.named["boxShadow"].get(v or "DEFAULT") or SHADOW.get(v)
            if isinstance(s, str):
                return f"--tw-shadow:{safe(s) if s != 'none' else '0 0 #0000'};{RING}", 5, ""
            return (f"--tw-shadow:{safe(v[1:-1].replace('_', ' '))};{RING}", 5, "") if v.startswith("[") and re.search(r"\d", v) and not v.startswith("[#") else ("", 5, "")
        if k == "ring":
            if v.startswith("offset-"):
                w = v[7:]
                return (f"--tw-ring-o:{w}px;{RING}", 6, "") if w.isdigit() else ("", 6, "")
            if v == "" or v.isdigit() or re.fullmatch(r"\[[\d.]+px\]", v):
                return f"--tw-ring-w:{(v or '3').strip('[]').removesuffix('px')}px;{RING}", 5, ""
            col = self.color(v)
            return (f"--tw-ring-c:{col}", 6, "") if col else None
        if k == "outline":
            col = self.color(v)
            return (f"outline-{'width' if v.isdigit() else 'color'}:{v + 'px' if v.isdigit() else col}", 6, "") if v.isdigit() or col else None
        if k in ("opacity", "z", "order"):
            x = v.strip("[]")
            if not re.fullmatch(r"[\d.]+|auto|first|last|none", x):
                return None
            x = f"{float(x) / 100:g}" if k == "opacity" and not v.startswith("[") else {"first": "-9999", "last": "9999", "none": "0"}.get(x, x)
            return f"{ {'z': 'z-index'}.get(k, k)}:{neg}{x}", 6, ""
        if k == "items" or k == "self":
            a = {**_ALIGN, "auto": "auto"}.get(v)
            return (f"align-{k}:{a}", 5, "") if a else None
        if k == "justify":
            if v.startswith(("items-", "self-")):
                return f"justify-{v.split('-')[0]}:{safe(v.split('-')[1])}", 5, ""
            return (f"justify-content:{_JUSTIFY[v]}", 5, "") if v in _JUSTIFY else None
        if k in ("content", "place"):
            if k == "content" and v.startswith("["):
                return f"content:{safe(v[1:-1].replace('_', ' '))}", 6, ""
            if k == "content":
                return (f"align-content:{_JUSTIFY[v]}" if v in _JUSTIFY else "content:none"), 5, ""
            a, _, b = v.partition("-")
            return (f"place-{a}:{b}", 5, "") if a in ("items", "content", "self") and b.isalpha() else None
        if k in ("grid", "col", "row"):
            m = re.fullmatch(r"(cols|rows)-(\d+|none|\[.+\])", v) if k == "grid" else None
            if m:
                t = "none" if m[2] == "none" else f"repeat({m[2]},minmax(0,1fr))" if m[2].isdigit() else safe(m[2][1:-1].replace("_", " "))
                return f"grid-template-{'columns' if m[1] == 'cols' else 'rows'}:{t}", 5, ""
            m = re.fullmatch(r"(span|start|end)-(\d+|full|auto)", v)
            if m and k != "grid":
                p = "grid-column" if k == "col" else "grid-row"
                return (p + (":1/-1" if m[2] == "full" else f":span {m[2]}/span {m[2]}") if m[1] == "span" else f"{p}-{m[1]}:{m[2]}"), 5, ""
            m = re.fullmatch(r"flow-(row|col|dense|row-dense|col-dense)", v)
            return (f"grid-auto-flow:{m[1].replace('col', 'column').replace('-', ' ')}", 5, "") if m else None
        if k == "overflow" or k == "overscroll":
            axis, _, o = v.partition("-") if v[:2] in ("x-", "y-") else ("", "", v)
            return (f"{'overflow' if k == 'overflow' else 'overscroll-behavior'}{'-' + axis if axis else ''}:{o}", 5 + bool(axis), "") if o in ("auto", "hidden", "scroll", "visible", "clip", "contain", "none") else None
        if k == "whitespace":
            return (f"white-space:{v}", 5, "") if v in ("normal", "nowrap", "pre", "pre-line", "pre-wrap", "break-spaces") else None
        if k == "cursor":
            return f"cursor:{safe(v)}", 5, ""
        if k == "aspect":
            a = {"square": "1/1", "video": "16/9", "auto": "auto"}.get(v) or safe(v.strip("[]").replace("_", " "))
            return f"aspect-ratio:{a}", 5, ""
        if k == "line" and v.startswith("clamp-"):
            return (f"overflow:hidden;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:{v[6:]}", 5, "") if v[6:].isdigit() else ("-webkit-line-clamp:none", 5, "")
        if k == "underline" and v.startswith("offset-"):
            return f"text-underline-offset:{safe(v[7:].strip('[]'))}{'px' if v[7:].isdigit() else ''}", 5, ""
        if k == "decoration":
            col = self.color(v)
            return (f"text-decoration-color:{col}", 5, "") if col else (f"text-decoration-style:{v}", 5, "") if v.isalpha() else None
        if k in ("fill", "stroke", "accent", "caret"):
            col = "none" if v == "none" else self.color(v)
            return (f"{ {'accent': 'accent-color', 'caret': 'caret-color'}.get(k, k)}:{col}", 5, "") if col else (f"stroke-width:{v}", 5, "") if k == "stroke" and v.isdigit() else None
        if k == "placeholder":
            col = self.color(v)
            return (f"color:{col}", 5, "::placeholder") if col else None
        if k in ("translate", "rotate", "scale", "skew"):
            axis, _, a = v.partition("-") if v[:2] in ("x-", "y-") else ("", "", v)
            if k == "translate":
                s = n(self.size(a))
                return (";".join(f"--tw-{x}:{s}" for x in (axis or "xy")) + ";" + TRANSFORM, 6, "") if s else None
            a = a.strip("[]")
            if not re.fullmatch(r"[\d.]+(deg|%)?", a):
                return None
            if k == "scale":
                f = f"{float(a.rstrip('%')) / 100:g}" if not v.startswith("[") else a
                return ";".join(f"--tw-s{x}:{neg}{f}" for x in (axis or "xy")) + ";" + TRANSFORM, 6, ""
            return f"--tw-{'r' if k == 'rotate' else 'kx'}:{neg}{a if a.endswith('deg') else a + 'deg'};{TRANSFORM}", 6, ""
        if k == "origin":
            return f"transform-origin:{safe(v.replace('-', ' '))}", 5, ""
        if k == "transition":
            p = {"": "color,background-color,border-color,opacity,box-shadow,transform", "all": "all", "colors": "color,background-color,border-color,fill,stroke", "opacity": "opacity", "shadow": "box-shadow", "transform": "transform"}.get(v) or safe(v.strip("[]"))
            return f"transition-property:{p};transition-duration:.15s;transition-timing-function:cubic-bezier(.4,0,.2,1)", 5, ""
        if k in ("duration", "delay"):
            x = v.strip("[]")
            return (f"transition-{k}:{x}ms" if x.isdigit() else f"transition-{k}:{safe(x)}"), 6, ""
        if k == "ease":
            return f"transition-timing-function:{ {'in': 'cubic-bezier(.4,0,1,1)', 'out': 'cubic-bezier(0,0,.2,1)', 'in-out': 'cubic-bezier(.4,0,.2,1)'}.get(v, 'linear')}", 6, ""
        if k in ("blur", "backdrop", "brightness", "contrast", "drop"):
            if k == "blur":
                return (f"filter:blur({BLUR[v]})", 5, "") if v in BLUR else (f"filter:blur({safe(v[1:-1])})", 5, "") if v.startswith("[") else None
            if k == "backdrop":
                b = v.removeprefix("blur").lstrip("-") if v.startswith("blur") else None
                return (f"backdrop-filter:blur({BLUR.get(b) or safe(b.strip('[]'))})", 5, "") if b is not None else None
            return (f"filter:{k}({float(v) / 100:g})", 5, "") if v.isdigit() else ("filter:drop-shadow(0 1px 2px rgb(0 0 0/.15))", 5, "") if k == "drop" else None
        if k == "animate":
            a = self.named["animation"].get(v)
            return (f"animation:{safe(a)}", 5, "") if isinstance(a, str) else None
        if k == "columns" and v.isdigit():
            return f"columns:{v}", 5, ""
        return None

    def rule(self, cls):
        """class -> (sort key, css text) or None"""
        if cls in self.memo:
            return self.memo[cls]
        self.memo[cls] = None
        *variants, base = split(cls, ":")
        imp = base.startswith("!") or base.endswith("!")
        base = base.strip("!")
        neg = "-" if base.startswith("-") else ""
        try:
            d = self.decl(base[1:] if neg else base, neg)
        except (ValueError, KeyError, IndexError):
            d = None
        if not d or not d[0]:
            return None
        body, order, suffix = d
        if imp:
            body = ";".join(x + "!important" for x in body.split(";"))
        sel, wrap, screen, state, pre = "." + esc(cls), [], 0, 0, ""
        for v in variants:
            name, _, label = v.partition("/")
            if v in self.screens:
                wrap.append(f"@media (min-width:{self.screens[v]}px)")
                screen = self.screens[v]
            elif v.startswith("max-") and v[4:] in self.screens:
                wrap.append(f"@media (max-width:{self.screens[v[4:]] - 1}px)")
                screen = 5000 - self.screens[v[4:]]
            elif m := re.fullmatch(r"(min|max)-\[(\d+)px\]", v):
                wrap.append(f"@media ({m[1]}-width:{m[2]}px)")
                screen = int(m[2])
            elif v == "dark":
                pre, state = ".dark ", max(state, 1)
            elif v in PSEUDO:
                sel += PSEUDO[v]
                state = max(state, 2 + list(PSEUDO).index(v))
                if v in ("before", "after") and "content" not in body:
                    body = "content:var(--tw-content,'');" + body
            elif name.startswith(("group-", "peer-")):
                who, st = name.split("-", 1)
                st = PSEUDO.get(st) or (f"[{safe(st[st.index('[') + 1:-1])}]" if "[" in st and st.endswith("]") else None)
                if st is None:
                    return None
                pre += f".{who}{st}" + (" " if who == "group" else "~")
                state = 3
            elif m := re.fullmatch(r"(data|aria)-\[(.+)\]", v):
                a, _, b = m[2].partition("=")
                sel += f"[{m[1]}-{safe(a)}" + (f'="{safe(b)}"' if b else "") + "]"
                state = 3
            elif m := re.fullmatch(r"(data|aria)-([\w-]+)", v):
                sel += f"[{m[1]}-{m[2]}]" if m[1] == "data" else f'[aria-{m[2]}="true"]'
                state = 3
            elif v.startswith("[") and v.endswith("]"):
                s = safe(v[1:-1].replace("_", " ")).replace(">", ">") if ">" not in v else re.sub(r"[{};]", "", v[1:-1].replace("_", " "))
                if s.startswith("@"):
                    return None
                sel = s.replace("&", sel) if "&" in s else f"{s} {sel}"
                state = 3
            elif v == "*":
                sel += ">*"
            elif v in ("motion-safe", "supports-[backdrop-filter]", "print", "motion-reduce", "rtl", "ltr"):
                if v in ("print", "motion-reduce", "rtl"):
                    return None
            else:
                return None
        css = f"{pre}{sel}{suffix}{{{body}}}"
        for w in reversed(wrap):
            css = f"{w}{{{css}}}"
        r = self.memo[cls] = ((screen, state, order), css)
        return r

    def css(self, classes) -> str:
        rules = sorted(r for r in (self.rule(c) for c in classes) if r)
        return "\n".join(x for _, x in rules)

    def touches(self, cls):
        """What a class sets, to let a later class replace an earlier one (tailwind-merge)."""
        *variants, base = split(cls, ":")
        try:
            d = self.decl(base.strip("!").lstrip("-"))
        except (ValueError, KeyError, IndexError):
            d = None
        return (tuple(variants), tuple(sorted(x.split(":")[0] for x in d[0].split(";")))) if d and d[0] else None

    def merge(self, text) -> str:
        seen, out = set(), []
        for c in reversed(text.split()):
            t = self.touches(c)
            if t is not None:
                if t in seen:
                    continue
                seen.add(t)
            out.append(c)
        return " ".join(reversed(out))
