"""Entities & State: core domain objects, models, and structs across the repository, who creates them, who mutates their fields, and who persists or reads them."""
from __future__ import annotations

import re
from collections import Counter, defaultdict

from .. import ir
from .context import CALLS
from .explain import first_sentence
from .glance import Glance, SCHEMA_BASES, SCHEMA_MARKS, glance
from .graph import roles_of, short
from .tour import CONFIG, is_test

MAX_ENTITIES = 48
ERROR_NAME = re.compile(r"(Error|Exception|Warning|Fault)$")
ERROR_BASE = {"Exception", "Error", "BaseException", "RuntimeError", "ValueError", "TypeError"}
SETTER_NAME = re.compile(r"^(set[A-Z_]|update[A-Z_]|add[A-Z_]|remove[A-Z_]|delete[A-Z_]|clear[A-Z_]|reset[A-Z_]|mark[A-Z_]|approve|reject|cancel|assign|bind|push|pop|insert|save|commit)")
MUTATE_METHOD = {"append", "extend", "insert", "remove", "pop", "clear", "update", "setdefault", "push", "splice", "unshift", "shift", "set", "delete", "add"}


def _writes_in_fn(fn: ir.Function, self_names: set[str]) -> list[str]:
    """Fields on `self` / `this` / receiver mutated inside `fn` (assignments or mutating calls like `self.items.append(...)`)."""
    wrote = []
    if fn is None:
        return wrote

    def add(name: str):
        if name and name not in wrote:
            wrote.append(name)

    for n in ir.walk(fn.body, into_functions=True):
        if isinstance(n, ir.Assign):
            for tg in n.targets:
                if isinstance(tg, ir.Attr) and isinstance(tg.obj, ir.Name) and tg.obj.id in self_names:
                    add(tg.name)
                elif isinstance(tg, ir.Index) and isinstance(tg.obj, ir.Attr) and isinstance(tg.obj.obj, ir.Name) and tg.obj.obj.id in self_names:
                    add(tg.obj.name)
        elif isinstance(n, ir.AssignExpr):
            tg = n.target
            if isinstance(tg, ir.Attr) and isinstance(tg.obj, ir.Name) and tg.obj.id in self_names:
                add(tg.name)
        elif isinstance(n, ir.Call) and isinstance(n.fn, ir.Attr) and n.fn.name in MUTATE_METHOD:
            inner = n.fn.obj
            if isinstance(inner, ir.Attr) and isinstance(inner.obj, ir.Name) and inner.obj.id in self_names:
                add(inner.name)
    return wrote


def _external_field_writes(detail, cls_sid: str, linker) -> dict[str, list[tuple[str, tuple]]]:
    """Find external functions in `detail.path` writing `obj.field = ...` where `obj` resolves to an instance of `cls_sid`."""
    hits: dict[str, list[tuple[str, tuple]]] = defaultdict(list)

    def resolves_cls(expr) -> bool:
        if isinstance(expr, ir.Name):
            b = detail.names.at.get((expr.span[0], expr.span[1]))
            ref = detail.names.bindings[b].ref if b is not None else None
            if ref:
                t = linker.resolve(ref, detail.path)
                if t and t[0] in ("inst", "class") and t[1] == cls_sid:
                    return True
        return False

    for fn_sid, fn in detail.functions.items():
        if not isinstance(fn, ir.Function) or fn_sid == cls_sid or detail.names.at is None:
            continue
        s = linker.symbols.get(fn_sid)
        if s is None or s.cls == cls_sid:
            continue
        for n in ir.walk(fn.body, into_functions=False):
            if isinstance(n, ir.Assign):
                for tg in n.targets:
                    if isinstance(tg, ir.Attr) and resolves_cls(tg.obj):
                        hits[fn_sid].append((tg.name, tg.span))
            elif isinstance(n, ir.AssignExpr) and isinstance(n.target, ir.Attr) and resolves_cls(n.target.obj):
                hits[fn_sid].append((n.target.name, n.target.span))
    return hits


def _field_for_setter(name: str, fields: list[str]) -> list[str]:
    if not name.startswith(("set", "update", "clear", "reset")):
        return []
    rest = re.sub(r"^(set|update|clear|reset)_?", "", name)
    if not rest:
        return []
    low = rest.lower()
    for f in fields:
        if f.lower() == low or f.lower().replace("_", "") == low.replace("_", ""):
            return [f]
    return []


def build(project) -> dict:
    lk = project.linker
    roles = roles_of(project)
    glance(project)
    gl = project.once("glance_obj", lambda: Glance(project))
    sql_tables = gl.scan()[2] if gl else {}
    table_by_low = {name.lower().rstrip("s"): {"name": name, "path": p, "line": ln} for name, (p, ln) in sql_tables.items()}

    candidates = []
    for cid, info in lk.classes.items():
        s = lk.symbols.get(cid)
        if s is None or s.anonymous or is_test(s.path) or CONFIG.search(s.path):
            continue
        if s.kind == "component" or ERROR_NAME.search(s.name):
            continue
        bases = set(info.base_names) | {lk.symbols[a].name for a in lk.ancestors(cid) if a in lk.symbols}
        if bases & ERROR_BASE:
            continue
        ctor = info.members.get("__init__") or info.members.get("constructor") or info.members.get(s.name)
        inc_files = set()
        for target in (cid, ctor, *info.members.values()):
            if not target:
                continue
            for e in lk.inc.get(target, ()):
                if e.conf > 0 and e.src in lk.symbols and lk.symbols[e.src].path != s.path and not is_test(lk.symbols[e.src].path):
                    inc_files.add(lk.symbols[e.src].path)
        marks = {d.split("(")[0].split(".")[-1] for d in s.decorators}
        is_schema = bool(bases & SCHEMA_BASES or marks & SCHEMA_MARKS or table_by_low.get(s.name.lower().rstrip("s")))
        n_mut_names = sum(1 for m in info.members if SETTER_NAME.match(m))
        score = (
            len(inc_files) * 3.0
            + min(len(info.fields), 12) * 0.7
            + min(len(info.members), 12) * 0.35
            + (3.0 if is_schema else 0.0)
            + min(n_mut_names, 6) * 0.6
        )
        if not info.fields and not inc_files and not is_schema and not info.members:
            continue
        if s.name.startswith("_") and not inc_files:
            continue
        candidates.append((score, cid, s, info, ctor, inc_files, is_schema))

    candidates.sort(key=lambda x: (-x[0], x[2].name.lower(), x[2].path))
    picked = candidates[:MAX_ENTITIES]

    # Inspect entity-defining files cleanly sorted by path to keep Project._lru hot
    by_def_path = defaultdict(list)
    for _, cid, s, info, ctor, inc_files, is_schema in picked:
        by_def_path[s.path].append((cid, s, info, ctor, inc_files, is_schema))

    detail_by_cid = {}
    ext_targets: dict[str, set[str]] = defaultdict(set)  # path -> set[cid]
    ext_rank: Counter[str] = Counter()

    for path in sorted(by_def_path):
        d = project.detail(path)
        for cid, s, info, ctor, inc_files, is_schema in by_def_path[path]:
            fields = list(info.fields)
            field_writers: dict[str, list[str]] = defaultdict(list)
            mutator_methods = {}  # m_sid -> (writes, is_ctor)
            for m_name, m_sid in info.members.items():
                ms = lk.symbols.get(m_sid)
                if ms is None or ms.kind not in ("method", "function"):
                    continue
                fn = d.functions.get(m_sid)
                recv = {fn.params[0].name} if isinstance(fn, ir.Function) and fn.params and fn.params[0].kind == "self" else set()
                writes = _writes_in_fn(fn, {"self", "this", *recv})
                is_ctor = (m_sid == ctor) or ms.role == "constructor" or m_name in ("__init__", "constructor")
                if not writes and not is_ctor and SETTER_NAME.match(m_name):
                    writes = _field_for_setter(m_name, fields)
                for f in writes:
                    if f not in fields:
                        fields.append(f)
                    if m_sid not in field_writers[f]:
                        field_writers[f].append(m_sid)
                if writes or (not is_ctor and SETTER_NAME.match(m_name)):
                    mutator_methods[m_sid] = (writes, is_ctor)

            # Queue external files that construct/hold `cid` for direct `obj.field = ...` inspection
            for target in (cid, ctor, *info.members.values()):
                if not target:
                    continue
                for e in lk.inc.get(target, ()):
                    src = lk.symbols.get(e.src)
                    if src is not None and src.path != s.path and not is_test(src.path):
                        ext_targets[src.path].add(cid)
                        ext_rank[src.path] += 3 if e.kind in ("new", "ref", "type") else 1

            detail_by_cid[cid] = {
                "s": s, "info": info, "ctor": ctor, "inc_files": inc_files, "is_schema": is_schema,
                "fields": fields, "field_writers": field_writers, "mutator_methods": mutator_methods,
                "ext_writes": {},
            }

    lru = getattr(project, "_lru", ())
    warm_ext = [cp for cp in ext_targets if cp in lru]
    cold_ext = sorted((cp for cp in ext_targets if cp not in lru), key=lambda cp: (-ext_rank[cp], cp))[:20]
    for cp in [*warm_ext, *cold_ext]:
        d = project.detail(cp)
        for cid in ext_targets[cp]:
            detail_by_cid[cid]["ext_writes"].update(_external_field_writes(d, cid, lk))

    out = []
    for _, cid, s, info, ctor, inc_files, is_schema in picked:
        st = detail_by_cid[cid]
        own_range = lambda o: o.id == cid or (o.path == s.path and o.span[:2] >= s.span[:2] and o.span[2:] <= s.span[2:])

        # Creators (callers of ctor or `new` edges on cid)
        creators, seen_cr = [], set()
        for target in [x for x in (ctor, cid) if x]:
            for e in lk.inc.get(target, ()):
                if e.kind not in ("new", "call") or e.conf == 0:
                    continue
                src = lk.symbols.get(e.src)
                if src is None or own_range(src) or src.id in seen_cr:
                    continue
                seen_cr.add(src.id)
                creators.append({**short(project, src), "use": {"path": src.path, "span": e.span}, "test": is_test(src.path)})

        # Mutators: entity methods writing fields + external functions writing fields or calling mutator methods
        mutators, seen_mut, mut_idx = [], set(), {}
        for m_sid, (writes, is_ctor) in st["mutator_methods"].items():
            if is_ctor:
                continue
            ms = lk.symbols[m_sid]
            seen_mut.add(m_sid)
            mut_idx[m_sid] = len(mutators)
            mutators.append({**short(project, ms), "writes": writes[:6], "through": "", "use": {"path": ms.path, "span": ms.name_span}, "test": False})
            # External callers invoking this mutator method
            for e in lk.inc.get(m_sid, ()):
                if e.kind not in CALLS or e.conf == 0:
                    continue
                caller = lk.symbols.get(e.src)
                if caller is None or own_range(caller) or caller.id in seen_mut:
                    continue
                seen_mut.add(caller.id)
                mut_idx[caller.id] = len(mutators)
                mutators.append({**short(project, caller), "writes": writes[:6], "through": ms.name, "use": {"path": caller.path, "span": e.span}, "test": is_test(caller.path)})
        for fn_sid, fw in st["ext_writes"].items():
            caller = lk.symbols.get(fn_sid)
            if caller is None:
                continue
            fields_written = list(dict.fromkeys(f for f, _ in fw))[:6]
            for f in fields_written:
                if f not in st["fields"]:
                    st["fields"].append(f)
                if fn_sid not in st["field_writers"][f]:
                    st["field_writers"][f].append(fn_sid)
            if fn_sid in mut_idx:
                row = mutators[mut_idx[fn_sid]]
                row["writes"] = list(dict.fromkeys([*row["writes"], *fields_written]))[:6]
                continue
            seen_mut.add(fn_sid)
            mut_idx[fn_sid] = len(mutators)
            mutators.append({**short(project, caller), "writes": fields_written, "through": "field =", "use": {"path": caller.path, "span": fw[0][1]}, "test": is_test(caller.path)})

        # Readers / users (outside own class, excluding creators/mutators)
        readers, seen_rd = [], set(seen_cr) | seen_mut
        for target in (cid, *info.members.values()):
            for e in lk.inc.get(target, ()):
                if e.conf == 0:
                    continue
                src = lk.symbols.get(e.src)
                if src is None or own_range(src) or src.id in seen_rd:
                    continue
                seen_rd.add(src.id)
                readers.append({**short(project, src), "how": e.kind, "use": {"path": src.path, "span": e.span}, "test": is_test(src.path)})

        # Database persistence hint from Glance + SQL/Prisma tables
        tbl = table_by_low.get(s.name.lower().rstrip("s"))
        db_touched = bool(tbl or st["is_schema"])
        if not db_touched:
            for item in creators + mutators + readers:
                if any(k == "db" for k, _, _ in gl.outside_all.get(item["sid"], ())):
                    db_touched = True
                    break

        bases = [short(project, lk.symbols[a]) if a in lk.symbols else {"name": a.split(".")[-1], "sid": "", "qual": a} for a in lk.ancestors(cid)][:6]
        subs = [short(project, lk.symbols[k]) for k in lk.subclasses(cid) if k in lk.symbols][:10]
        field_rows = [
            {"name": f, "writers": [short(project, lk.symbols[w]) for w in st["field_writers"].get(f, ())[:4] if w in lk.symbols]}
            for f in st["fields"][:40]
        ]

        out.append({
            "sid": cid, "name": s.name, "qual": s.qual, "kind": s.kind, "role": roles.get(s.path, "shapes"),
            "path": s.path, "span": s.span, "doc": first_sentence(s.doc, 180),
            "bases": bases, "subclasses": subs,
            "fields": field_rows,
            "creators": creators[:30], "mutators": mutators[:40], "readers": readers[:40],
            "table": tbl, "db": db_touched, "nfiles": len(inc_files),
        })

    return {
        "entities": out,
        "tables": [{"name": n, "path": p, "line": ln} for n, (p, ln) in sorted(sql_tables.items())][:40],
        "count": len(candidates),
    }


def entities(project) -> dict:
    return project.once("entities", lambda: build(project))
