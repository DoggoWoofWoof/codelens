"""At a glance: the questions every repository comes down to, answered from its code.

  1. How do I run it and test it?        the README's commands and the package scripts, else what the files show
  2. Where does it start?                 the ways in, best first
  3. What are the main data shapes?       the types most files lean on, and the tables it keeps
  4. Where does it touch the outside world?  network, database, files, settings, other programs, outside services
  5. Which action to follow end to end?   the first way in, handed to Actions
  6. Why is it like this?                 the history git keeps, where git can be asked

and one more list for reviewing: the code to read line by line, because mistakes there cost most (sign-in and secrets,
money, deleting saved data, things running at the same time, saved data shapes, inputs that change things).

Everything here is found, not guessed by a model: outside calls come from the linker (each call it could not place in
the repository is kept with the package it came from), and a few facts (settings names, SQL) from the text itself.
"""
from __future__ import annotations

import bisect
import re
from collections import Counter, defaultdict

from .graph import short
from .journey import doors
from .tour import is_test
from .usage import Usage

FNS = ("function", "method", "component", "hook")
SHAPES = ("class", "interface", "type", "struct", "enum")
TOP = 40                               # rows sent per group; the page shows a few and opens the rest

# ------------------------------------------------------------------ where code touches the outside world
# Each rule reads the name of a call the linker could not place inside the repository, written with the package it came
# from: `requests.post`, `node:fs.readFileSync`, `java.sql.DriverManager.getConnection`, `fopen`.
OUTSIDE = [
    ("net", "Requests it sends over the network", "Code that asks another computer for something: a web address, an API, a socket.",
     r"^(fetch|axios|node-fetch|got|ky|superagent|undici|requests|httpx|aiohttp|urllib\.request|urllib3|http\.client|(node:)?https?\.(request|get)|XMLHttpRequest|WebSocket|EventSource|"
     r"navigator\.sendBeacon|socket\.|websockets?\.|(node:)?net\.|java\.net\.|HttpClient|HttpURLConnection|okhttp3|\$\.ajax|jQuery\.ajax|grpc|@grpc)\b"),
    ("db", "A database", "Code that reads or writes saved rows: SQL, an ORM, a key-value store, a vector index.",
     r"^(sqlite3|psycopg2?|pymysql|MySQLdb|pymongo|motor|redis|aioredis|sqlalchemy|sqlmodel|peewee|tortoise|asyncpg|databases|django\.db|mongoengine|cassandra|elasticsearch|"
     r"chromadb|pinecone|qdrant_client|weaviate|faiss|lancedb|duckdb|neo4j|@prisma/client|prisma|pg|postgres|mysql2?|mongodb|mongoose|ioredis|knex|drizzle-orm|typeorm|sequelize|"
     r"better-sqlite3|@electric-sql/pglite|@supabase/supabase-js|firebase/firestore|firebase-admin|@neondatabase/serverless|@vercel/postgres|@vercel/kv|@planetscale/database|"
     r"kysely|@libsql/client|dexie|java\.sql|javax\.sql|ResultSet|PreparedStatement|Statement\.execute|Connection\.(prepareStatement|createStatement|commit|rollback)|"
     r"DriverManager|EntityManager|org\.hibernate|sqlite3_\w+|mysql_\w+|PQ\w+)\b"),
    ("files", "Files on disk", "Code that reads, writes or deletes files and folders.",
     r"^(open|io\.open|os\.(remove|unlink|rename|replace|makedirs|mkdir|rmdir|listdir|scandir|walk)|shutil\.|pathlib\.Path\b.*\.(read_text|write_text|read_bytes|write_bytes|open|unlink|mkdir|rmdir|rename|touch|glob|rglob|iterdir)|"
     r"glob\.|tempfile\.|pickle\.(load|dump)|json\.(load|dump)|csv\.(reader|writer|DictReader|DictWriter)|numpy\.(load|save|savez|loadtxt|savetxt|genfromtxt|fromfile)|pandas\.read_\w+|"
     r"torch\.(load|save)|h5py\.File|yaml\.(safe_)?load|zipfile\.|tarfile\.|(node:)?fs(/promises)?\.|fs-extra|java\.io\.(File|FileReader|FileWriter|FileInputStream|FileOutputStream|PrintWriter|RandomAccessFile)|"
     r"java\.nio\.file|Files\.|Paths\.)\b"),
    ("env", "Settings it reads from outside", "Values set where it runs, not in the code: environment variables and .env files.",
     r"^(os\.getenv|os\.environ|dotenv|decouple\.config|environ\.|System\.getenv|getenv)\b"),
    ("procs", "Other programs it runs", "Code that starts another program and waits for it or reads what it prints.",
     r"^(subprocess\.|os\.(system|popen|exec\w*|spawn\w*)$|(node:)?child_process\.|execa\b|Runtime\.getRuntime\(\)\.exec|ProcessBuilder)"),
    ("services", "Outside services it calls through their libraries", "Paid or hosted services reached through their own package: AI models, payments, mail, storage.",
     r"^(@anthropic-ai/sdk|anthropic|openai|@google/generative-ai|@google/genai|google\.generativeai|google\.genai|cohere|mistralai|groq|@ai-sdk|ai\b|stripe|@stripe|twilio|@sendgrid|sendgrid|nodemailer|"
     r"smtplib|resend|mailgun|postmark|boto3|botocore|@aws-sdk|aws-sdk|firebase|@slack|slack_sdk|@vercel/blob|cloudinary|@octokit|googleapiclient|google\.cloud|@google-cloud|"
     r"langchain\w*|@langchain|huggingface_hub|replicate|elevenlabs|pusher|posthog|@sentry|sentry_sdk|mixpanel|algolia|razorpay|paypal|braintree|plaid|celery|kombu|pika|"
     r"kafka|confluent_kafka|kafkajs|amqplib|bullmq?|@upstash)\b"),
    ("storage", "What it keeps in the browser", "Values saved in the visitor's browser: cookies, localStorage, IndexedDB.",
     r"^((window\.)?(localStorage|sessionStorage|indexedDB)|document\.cookie|next/headers\.cookies|js-cookie|Cookies\.|idb-keyval|idb)\b"),
]
C_OUTSIDE = {   # C calls the standard library and the system by bare name
    "files": r"^(fopen|fdopen|freopen|fread|fwrite|fgets|fputs|fprintf|fscanf|fclose|fflush|fseek|ftell|open|openat|read|write|pread|pwrite|close|unlink|rename|mkdir|rmdir|opendir|readdir|stat|lstat|fstat|fsync|ftruncate|mmap)$",
    "net": r"^(socket|connect|accept|accept4|bind|listen|send|sendto|sendmsg|recv|recvfrom|recvmsg|getaddrinfo|gethostbyname|curl_\w+|SSL_\w+)$",
    "env": r"^(getenv|setenv|putenv|secure_getenv)$",
    "procs": r"^(system|popen|fork|vfork|execv|execve|execvp|execl|execlp|posix_spawn\w*|waitpid)$",
}
RULES = [(k, t, w, re.compile(rx)) for k, t, w, rx in OUTSIDE]
C_RULES = {k: re.compile(rx) for k, rx in C_OUTSIDE.items()}

ENV_TEXT = re.compile(r"process\.env\.([A-Z_][A-Z0-9_]*)|process\.env\[\s*[\"']([A-Za-z_]\w*)[\"']|import\.meta\.env\.([A-Z_][A-Z0-9_]*)|"
                      r"os\.environ(?:\.get)?\s*[\[(]\s*[\"']([A-Za-z_]\w*)[\"']|os\.getenv\(\s*[\"']([A-Za-z_]\w*)[\"']|System\.getenv\(\s*\"([A-Za-z_]\w*)\"|"
                      r"\bgetenv\(\s*\"([A-Za-z_]\w*)\"")
ID = r'[\w"`.\[\]]+'
SQL_TEXT = re.compile(   # only whole SQL shapes, in either case: `DELETE FROM x WHERE`, not the words `delete from` in a sentence
    rf"\b(SELECT\s[\s\S]{{0,200}}?\sFROM\s+[\w\"`(]|(?i:select\s+[\w\"`.*, ()]{{1,200}}?\s+from\s+{ID}\s+(?:where|join|left|inner|order|group|limit|as)\b)|"
    rf"(?i:insert\s+into\s+{ID}\s*(?:\(|values\b|select\b))|(?i:update\s+{ID}\s+set\s+[\w\"`]+\s*=)|"
    rf"(?i:delete\s+from\s+{ID}(?:\s+(?:as\s+\w+\s+)?(?:where|returning|using)\b|\s*;|\s*[`'\"]))|"
    rf"(?i:create\s+(?:unique\s+)?(?:table|index)\s+(?:if\s+not\s+exists\s+)?{ID})|(?i:drop\s+(?:table|index|database)\s+(?:if\s+exists\s+)?{ID})|"
    rf"(?i:alter\s+table\s+{ID}\s+(?:add|drop|rename|alter)\b)|(?i:truncate\s+table\s+{ID})|TRUNCATE\s+[\w\"`])")
TABLE_TEXT = re.compile(r"\bCREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?[\"`\[]?(?!(?:if|not|exists|as|select|alter)\b)([\w.]+)[\"`\]]?\s*\(", re.I)
PRISMA_MODEL = re.compile(r"^\s*model\s+(\w+)\s*\{", re.M)
DELETE_SEND = re.compile(r"method\s*:\s*[\"']DELETE[\"']", re.I)
USE_SERVER = re.compile(r"^\s*(?://[^\n]*\n\s*)*[\"']use server[\"']")

# ------------------------------------------------------------------ the code to read line by line
WORDS = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+")
AUTH_STRONG = {"auth", "authenticate", "authenticated", "authentication", "authorize", "authorized", "authorization", "login", "logout", "signin", "signup", "signout",
               "password", "passwords", "passwd", "jwt", "oauth", "csrf", "credential", "credentials", "apikey", "permission", "permissions", "otp", "mfa", "totp"}
AUTH_WEAK = {"session", "sessions", "token", "tokens", "secret", "secrets", "cookie", "cookies", "invite", "invites", "admin"}
MONEY_STRONG = {"payment", "payments", "payout", "payouts", "invoice", "invoices", "billing", "refund", "refunds", "checkout", "subscription", "subscriptions",
                "stripe", "razorpay", "paypal", "pricing", "wallet", "purchase", "purchases", "coupon", "coupons"}
MONEY_WEAK = {"price", "prices", "charge", "charges", "pay", "paid", "currency", "discount", "balance", "cart", "tax"}
WIPE = {"delete", "remove", "destroy", "purge", "wipe", "drop", "truncate", "erase", "clear", "reset", "unlink", "rm", "rmtree"}
AUTH_CALLS = re.compile(r"^(bcrypt|bcryptjs|argon2|jsonwebtoken|jose|jwt|passlib|hmac|secrets|itsdangerous|cryptography\.(fernet|hazmat)|next-auth|@auth/|passport|@clerk|"
                        r"(node:)?crypto\.(createHmac|timingSafeEqual|createCipheriv|createDecipheriv|scrypt\w*|pbkdf2\w*|createSign|createVerify|generateKeyPair\w*)|"
                        r"firebase/auth|@supabase/auth|authlib|flask_login|django\.contrib\.auth|java\.security|javax\.crypto|Cipher|MessageDigest|crypto\.subtle|window\.crypto|"
                        r"next/headers\.cookies|document\.cookie|js-cookie|Cookies\.)")
MONEY_CALLS = re.compile(r"^(stripe|@stripe|razorpay|paypal|@paypal|braintree|square|@paddle|@lemonsqueezy|plaid)\b")
DELETE_VERB = re.compile(r"^(delete\w*|remove\w*|destroy\w*|drop\w*|truncate|purge|unlink\w*|rm|rmSync|rmdir\w*|rmtree|clear|del|findOneAndDelete|findByIdAndDelete|executeUpdate)$")
AT_ONCE = [  # (weight, words, rule)
    (3, "starts a thread or another process", re.compile(r"^(threading\.|_thread\.|multiprocessing\.|concurrent\.futures|(node:)?worker_threads|(node:)?cluster\.|java\.util\.concurrent|(java\.lang\.)?Thread(\.start)?$|"
                                                       r"Executors?\b|ExecutorService|CompletableFuture|pthread_\w+|Worker$|SharedWorker|celery|rq\.|dramatiq|bullmq?|fork$)")),
    (3, "takes a lock", re.compile(r"(^|\.)(Lock|RLock|Semaphore|BoundedSemaphore|Condition|Mutex|ReentrantLock|Atomics)\b|^(asyncio|threading)\.(Lock|Event|Condition|Semaphore)")),
    (2, "runs several tasks at once", re.compile(r"^(asyncio\.(gather|create_task|wait|ensure_future|to_thread|run_coroutine_threadsafe|as_completed|TaskGroup|Queue)|Promise\.(all|allSettled|race|any)|trio\.|anyio\.|gevent|eventlet|queue\.|p-limit|p-queue)\b")),
    (1, "sets a timer", re.compile(r"^((window\.)?(setTimeout|setInterval|requestIdleCallback)|(node:)?timers|asyncio\.sleep)\b")),
]
SCHEMA_FILE = re.compile(r"(\.sql|\.prisma|\.graphqls?|\.gql)$|(^|/)(migrations?|alembic|db/migrate)/|(^|/)(models|schema|schemas)\.(py|ts|js|mjs)$|(^|/)drizzle\.config\.\w+$", re.I)
SCHEMA_BASES = {"BaseModel", "Model", "SQLModel", "Base", "DeclarativeBase", "Document", "Schema", "TypedDict", "Entity", "Table", "EmbeddedDocument"}
SCHEMA_MARKS = {"Entity", "Table", "Document", "MappedSuperclass", "Embeddable"}
ORMS = {"sqlalchemy", "sqlmodel", "django", "peewee", "mongoengine", "pydantic", "tortoise", "beanie", "odmantic", "pony", "typeorm", "sequelize", "mongoose",
        "@prisma/client", "javax", "jakarta", "org.hibernate", "@nestjs/mongoose", "dynamoose"}
CHANGING = ("POST", "PUT", "PATCH", "DELETE")

RISKS = [
    ("auth", "Sign-in, permissions and secrets", "A slip here lets the wrong person in or leaks a secret."),
    ("money", "Money", "A slip here charges the wrong amount, or charges twice."),
    ("wipe", "Deleting or overwriting saved data", "A slip here loses data that may not come back."),
    ("inputs", "Inputs that change things", "Anyone who can reach these addresses can send anything: check what they accept."),
    ("schema", "Saved data shapes", "Rows already saved keep their old shape: a change here must still read them."),
    ("atonce", "Things running at the same time", "Two runs can interleave, so order is not guaranteed: races hide here."),
]


def words(name: str) -> list:
    w = [x.lower() for x in WORDS.findall(name or "")]
    return w + [a + b for a, b in zip(w, w[1:]) if a + b in ("signin", "signup", "signout", "login", "logout", "apikey")]


class Glance:
    def __init__(self, project):
        self.p, self.lk = project, project.linker
        self.syms = self.lk.symbols
        self.users = {}
        self._fns = None
        self.risk_all, self.outside_all = defaultdict(list), defaultdict(list)   # sid -> [(group, title, why)], every one, for Check a change

    # ------------------------------------------------------------- helpers
    def named(self, sid):
        """The nearest enclosing symbol a person would look for: `useEffect callback` belongs to its component."""
        s = self.syms.get(sid)
        while s is not None and (s.anonymous or s.kind == "module") and s.parent in self.syms:
            s = self.syms[s.parent]
        return s

    def count_users(self, sid) -> int:
        if sid not in self.users:
            self.users[sid] = len({e.src for e in self.lk.inc.get(sid, ()) if e.conf > 0})
        return self.users[sid]

    def fns_of(self, path):
        if self._fns is None:
            self._fns = defaultdict(list)
            for s in self.syms.values():
                if s.kind in FNS and s.span:
                    self._fns[s.path].append(s)
            for v in self._fns.values():
                v.sort(key=lambda s: (s.span[0], -s.span[2]))
        return self._fns.get(path, ())

    def at(self, path, line):
        """The innermost function holding `line`, or None at the top of the file."""
        best = None
        for s in self.fns_of(path):
            if s.span[0] > line:
                break
            if s.span[2] >= line:
                best = s
        return self.named(best.id) if best else None

    def text(self, path) -> str:
        try:
            return (self.p.root / path).read_text("utf-8", "replace")[:400000]
        except (OSError, ValueError):
            return ""

    def row(self, s, why, line=None):
        r = short(self.p, s)
        r["why"], r["users"] = why, self.count_users(s.id)
        if line:
            r["line"] = line
        return r

    @staticmethod
    def keep(table, sid, key, title, why):
        if not any(x[0] == key for x in table[sid]):
            table[sid].append((key, title, why))

    @staticmethod
    def group(key, title, about, rows, extra=None):
        seen, out = set(), []
        for r in rows:
            if r["sid"] not in seen:
                seen.add(r["sid"])
                out.append(r)
        g = {"key": key, "title": title, "about": about, "count": len(out), "files": len({r["path"] for r in out}), "rows": out[:TOP]}
        g.update(extra or {})
        return g

    # ------------------------------------------------------------- outside calls, read once
    def calls(self):
        """owner -> [(ident, outside kind or "")], for code outside tests."""
        out = defaultdict(list)
        for sid, idents in self.lk.external.items():
            s = self.named(sid)
            if s is None or is_test(s.path):
                continue
            c = s.lang == "c"
            for ident in sorted(idents):
                kind = ""
                for k, _, _, rx in RULES:
                    if (not c or k != "files") and rx.match(ident):
                        kind = k
                        break
                if not kind and c:
                    kind = next((k for k, rx in C_RULES.items() if rx.match(ident)), "")
                out[s.id].append((ident, kind))
        return out

    def scan(self):
        """What the text says that no call shows: settings names, SQL, DELETE requests, server actions, tables."""
        if hasattr(self, "_scanned"):
            return self._scanned
        env, sql, tables, deletes, server, schema_files = defaultdict(list), defaultdict(list), {}, {}, [], []
        code = set(self.p.facts)
        for path, size in self.p.files:
            if is_test(path):
                continue
            if SCHEMA_FILE.search(path) and not path.endswith((".md", ".txt")):
                schema_files.append(path)
            if path not in code and not path.endswith((".sql", ".prisma")) or size > 400000:
                continue
            t = self.text(path)
            if not t:
                continue
            starts = [0] + [m.end() for m in re.finditer("\n", t)]
            line_of = lambda i: bisect.bisect_right(starts, i)
            if path.endswith((".sql", ".prisma")):
                for m in (TABLE_TEXT if path.endswith(".sql") else PRISMA_MODEL).finditer(t):
                    tables.setdefault(m.group(1).strip('"`[]'), (path, line_of(m.start())))
                continue
            for m in ENV_TEXT.finditer(t):
                name = next(g for g in m.groups() if g)
                env[name].append((path, line_of(m.start())))
            low = t.lower()
            if any(w in low for w in ("select", "insert", "update", "delete", "create", "drop", "truncate", "alter")):
                for m in SQL_TEXT.finditer(t):
                    ln = line_of(m.start())
                    sql[path].append((ln, m.group(1).split()[0].upper().rstrip("(")))
                for m in TABLE_TEXT.finditer(t):
                    tables.setdefault(m.group(1).strip('"`[]'), (path, line_of(m.start())))
            if "delete" in low:
                for m in DELETE_SEND.finditer(t):
                    deletes.setdefault(path, []).append(line_of(m.start()))
            if USE_SERVER.match(t):
                server.append(path)
        self._scanned = (env, sql, tables, deletes, server, schema_files)
        return self._scanned

    # ------------------------------------------------------------- the answers
    def run(self):
        u = Usage(self.p)
        cmds = u.commands()
        steps = []
        for kind in ("setup", "run", "test"):
            steps += [{**c, "guess": False} for c in cmds if c["kind"] == kind][:3 if kind == "run" else 2]
        files = {f for f, _ in self.p.files}
        has = lambda *names: next((n for n in names if n in files), None)
        tests = [f for f in self.p.facts if is_test(f)]
        pk = set(self.lk.package_use)
        tools = [n for n, keys in (("pytest", ("pytest",)), ("unittest", ("unittest",)), ("Vitest", ("vitest",)), ("Jest", ("jest", "@jest/globals")),
                                   ("Playwright", ("@playwright/test", "playwright")), ("Mocha", ("mocha",)), ("JUnit", ("org.junit", "org.junit.jupiter.api", "junit")),
                                   ("Testing Library", ("@testing-library/react", "@testing-library/dom")), ("Go's testing", ("testing",)))
                 if pk & set(keys)]
        if not any(s["kind"] == "setup" for s in steps):
            g = ("pip install -r requirements.txt", "requirements.txt") if has("requirements.txt") else ("pip install -e .", "pyproject.toml") if has("pyproject.toml") else \
                ("pnpm install", "pnpm-lock.yaml") if has("pnpm-lock.yaml") else ("yarn install", "yarn.lock") if has("yarn.lock") else ("npm install", "package.json") if has("package.json") else \
                ("mvn install", "pom.xml") if has("pom.xml") else ("go mod download", "go.mod") if has("go.mod") else ("cargo build", "Cargo.toml") if has("Cargo.toml") else None
            if g:
                steps.insert(0, {"cmd": g[0], "kind": "setup", "path": "", "sid": "", "from": g[1], "line": 0, "note": f"worked out from `{g[1]}`", "guess": True})
        if not any(s["kind"] == "run" for s in steps):
            for d in doors(self.p)[:2]:
                path, lang = d["path"], self.p.facts[d["path"]].lang if d["path"] in self.p.facts else ""
                uses = {i[1] for i in self.p.facts[path].imports} if path in self.p.facts else set()
                g = f"streamlit run {path}" if "Streamlit" in d["why"] or "streamlit" in uses else f"python {path}" if lang == "python" and d.get("kind") != "library" else                     f"node {path}" if lang == "javascript" and not self.p.facts[path].jsx and path.endswith((".js", ".mjs", ".cjs")) else                     "make" if lang == "c" and has("Makefile") else f"cc {path} -o app && ./app" if lang == "c" else None
                if g:
                    steps.append({"cmd": g, "kind": "run", "path": path, "sid": d["sid"], "from": "", "line": 0, "note": "worked out from the way in: " + d["why"], "guess": True})
        if not any(s["kind"] == "test" for s in steps) and tests:
            mk = has("Makefile")
            g = "pytest" if "pytest" in tools or any(f.rsplit("/", 1)[-1] == "conftest.py" for f in files) else "npx vitest run" if "Vitest" in tools else \
                "npx jest" if "Jest" in tools else "npx playwright test" if "Playwright" in tools else "python -m unittest" if "unittest" in tools else \
                "mvn test" if has("pom.xml") else "./gradlew test" if has("build.gradle", "build.gradle.kts") else "go test ./..." if has("go.mod") else \
                "cargo test" if has("Cargo.toml") else "make test" if mk and re.search(r"^test\s*:", self.text(mk), re.M) else \
                "pytest" if any(f.endswith(".py") for f in tests) else None
            if g:
                steps.append({"cmd": g, "kind": "test", "path": "", "sid": "", "from": "", "line": 0, "note": "worked out from the test files and what they bring in", "guess": True})
        where = Counter(f.split("/")[0] + "/" if "/" in f else f for f in tests).most_common(1)
        return {"steps": steps, "tests": {"files": len(tests), "tools": tools, "where": where[0][0] if where else ""}}

    def starts(self):
        out = []
        for d in doors(self.p)[:5]:
            s = self.syms.get(d["sid"])
            if s is not None:
                out.append({**short(self.p, s), "name": d["name"], "why": d["why"], "door": d.get("kind", "")})
        return out

    def shapes(self, tables):
        rows = []
        for s in self.syms.values():
            if s.kind not in SHAPES or s.parent or is_test(s.path) or s.anonymous or s.name.endswith(("Props", "Error", "Exception")) or s.name in ("Props", "State"):
                continue
            c = self.lk.classes.get(s.id)
            bases = set(c.base_names) if c else set()
            if bases & {"Exception", "Error", "BaseException", "RuntimeError", "ValueError", "TypeError"}:
                continue
            files = {self.syms[e.src].path for e in self.lk.inc.get(s.id, ()) if e.conf > 0 and e.src in self.syms} - {s.path}
            fields = list(c.fields) if c else []
            if not files and not fields:
                continue
            r = short(self.p, s)
            r.update(files=len(files), users=self.count_users(s.id), fields=fields[:6], nfields=len(fields), bases=sorted(bases)[:3])
            rows.append((len(files) * 2 + r["users"] + min(len(fields), 8) * .5, r))
        rows.sort(key=lambda x: (-x[0], x[1]["name"]))
        return {"rows": [r for _, r in rows[:TOP]], "count": len(rows),
                "tables": [{"name": n, "path": p, "line": ln} for n, (p, ln) in sorted(tables.items())][:TOP], "ntables": len(tables)}

    def outside(self, calls, env, sql, routes, pages):
        by = defaultdict(list)
        for sid, cs in calls.items():
            s = self.syms[sid]
            for ident, kind in cs:
                if kind:
                    by[kind].append(self.row(s, f"calls `{ident}`"))
        for path, hits in sql.items():
            for ln, verb in hits:
                s = self.at(path, ln)
                if s is not None:
                    by["db"].append(self.row(s, f"writes SQL ({verb} …)", ln))
        for name, places in env.items():
            for path, ln in places[:3]:
                s = self.at(path, ln)
                if s is not None:
                    by["env"].append(self.row(s, f"reads `{name}`", ln))
        groups = []
        live = [r for r in routes if not is_test(r.file)]
        if live:
            rows = []
            for r in sorted(live, key=lambda r: (r.method not in CHANGING, r.path)):
                s = self.syms.get(r.handler)
                if s is not None:
                    rows.append(self.row(self.named(s.id) or s, f"answers {r.method} {r.path}"))
            groups.append(self.group("in", "Web addresses it answers", "Where other computers reach in: each address and the function that answers it.", rows,
                                     {"total": len(live), "changing": sum(1 for r in live if r.method in CHANGING), "view": "routes"}))
        if pages:
            groups.append({"key": "pages", "title": "Pages it draws", "about": "Screens a person sees, drawn by the framework for an address.", "count": len(pages),
                           "files": len({g.file for g in pages}), "rows": [], "view": "screens"})
        for g in groups:
            for r in g["rows"] if g["key"] == "in" else ():
                self.keep(self.outside_all, r["sid"], "in", g["title"], r["why"])
        for k, title, about, _ in RULES:
            for r in by.get(k, ()):
                self.keep(self.outside_all, r["sid"], k, title, r["why"])
            rows = sorted(by.get(k, ()), key=lambda r: -r["users"])
            if rows:
                extra = {"names": sorted(env, key=lambda n: (-len(env[n]), n))[:30], "nnames": len(env)} if k == "env" else None
                groups.append(self.group(k, title, about, rows, extra))
        if "env" not in {g["key"] for g in groups} and env:
            groups.append(self.group("env", "Settings it reads from outside", RULES[3][2], [], {"names": sorted(env)[:30], "nnames": len(env)}))
        return groups

    def risks(self, calls, sql, deletes, server, schema_files, routes, tables):
        out = {k: [] for k, _, _ in RISKS}
        touches = {sid for sid, cs in calls.items() if any(k for _, k in cs)} | {r.handler for r in routes}
        for path, hits in sql.items():
            for ln, _ in hits:
                s = self.at(path, ln)
                if s is not None:
                    touches.add(s.id)
        orm = any(k in ORMS or k.split(".")[0] in ORMS or ".".join(k.split(".")[:2]) in ORMS for k in self.lk.package_use)
        for s in self.syms.values():
            if s.kind not in FNS + ("class",) or s.anonymous or is_test(s.path):
                continue
            own = set(words(s.name))
            home = set(words(s.path.rsplit("/", 1)[-1].split(".")[0])) if s.kind != "class" else set()
            near = s.id in touches
            for key, strong, weak in (("auth", AUTH_STRONG, AUTH_WEAK), ("money", MONEY_STRONG, MONEY_WEAK)):
                hit = sorted(own & strong) or (sorted(own & weak) if near else [])
                if hit:                                    # its own name says it: strong words alone, weak ones when it also reaches outside
                    out[key].append((2 if own & strong else 1.5, self.row(s, f"its name says “{hit[0]}”")))
                    continue
                hit = sorted(home & strong) or (sorted(home & weak) if near else [])
                if hit:
                    out[key].append((1, self.row(s, f"it sits in a file named for “{hit[0]}”")))
            if s.kind == "class" and orm:                 # a model a database or a validator reads, in a repository that uses one
                c = self.lk.classes.get(s.id)
                b = set(c.base_names) if c else set()
                marks = {d.split("(")[0].split(".")[-1] for d in s.decorators}
                on, marked = sorted(b & SCHEMA_BASES or {x.split(".")[-1] for x in b} & SCHEMA_BASES), sorted(marks & SCHEMA_MARKS)
                if on or marked:
                    why = f"built on {on[0]}" if on else f"marked @{marked[0]}"
                    if self.count_users(s.id) or (c and c.fields):
                        out["schema"].append((1, self.row(s, why)))
        for sid, cs in calls.items():
            s = self.syms[sid]
            for ident, kind in cs:
                last = ident.replace("()", "").rsplit(".", 1)[-1]
                if kind in ("db", "files", "storage", "net") and DELETE_VERB.match(last):
                    out["wipe"].append((3 if kind == "db" else 2, self.row(s, f"calls `{ident}`")))
                if AUTH_CALLS.match(ident):
                    out["auth"].append((3, self.row(s, f"calls `{ident}`")))
                if MONEY_CALLS.match(ident):
                    out["money"].append((3, self.row(s, f"calls `{ident}`")))
                for wt, said, rx in AT_ONCE:
                    if rx.search(ident):
                        out["atonce"].append((wt, self.row(s, f"{said}: `{ident}`")))
                        break
                if ident.startswith(("zod.", "zod")) and ident.endswith(("z.object", ".object")):
                    out["schema"].append((1, self.row(s, f"checks a shape with `{ident}`")))
        for path, hits in sql.items():
            for ln, verb in hits:
                if verb in ("DELETE", "DROP", "TRUNCATE", "UPDATE", "ALTER"):
                    s = self.at(path, ln)
                    if s is not None:
                        out["wipe"].append((3, self.row(s, {"DELETE": "deletes rows (DELETE FROM)", "DROP": "drops a table (DROP)", "TRUNCATE": "empties a table (TRUNCATE)",
                                                            "UPDATE": "changes saved rows (UPDATE … SET)", "ALTER": "changes a table (ALTER TABLE)"}[verb], ln)))
                if verb in ("CREATE", "ALTER"):
                    s = self.at(path, ln)
                    if s is not None:
                        out["schema"].append((2, self.row(s, "makes or changes a table", ln)))
        for path, lines in deletes.items():
            for ln in lines:
                s = self.at(path, ln)
                if s is not None:
                    out["wipe"].append((2, self.row(s, "sends a DELETE request", ln)))
        for r in routes:
            if r.method in CHANGING and not is_test(r.file) and r.handler in self.syms:
                s = self.named(r.handler) or self.syms[r.handler]
                out["inputs"].append((3 if r.method == "DELETE" else 2, self.row(s, f"answers {r.method} {r.path}")))
                if r.method == "DELETE":
                    out["wipe"].append((2, self.row(s, f"answers DELETE {r.path}")))
        for path in server:
            for s in self.fns_of(path):
                if not s.parent and not s.anonymous:
                    out["inputs"].append((2, self.row(s, "a server action: the browser can call it directly (\"use server\")")))
        groups = []
        for k, title, about in RISKS:
            rows = [r for _, r in sorted(out[k], key=lambda x: (-x[0], -x[1]["users"], x[1]["path"]))]
            for r in rows:
                self.keep(self.risk_all, r["sid"], k, title, r["why"])
            extra = {"paths": schema_files[:TOP], "npaths": len(schema_files), "tables": len(tables)} if k == "schema" else None
            if rows or (extra and extra["npaths"]):
                groups.append(self.group(k, title, about, rows, extra))
        return groups

    def to_json(self):
        calls = self.calls()
        env, sql, tables, deletes, server, schema_files = self.scan()
        routes = list(self.p.web.routes)
        pages = list(self.p.web.pages)
        starts = self.starts()
        return {"run": self.run(), "starts": starts, "shapes": self.shapes(tables), "outside": self.outside(calls, env, sql, routes, pages),
                "risks": self.risks(calls, sql, deletes, server, schema_files, routes, tables),
                "action": starts[0] if starts else None, "history": history(self.p)}


def history(p):
    """Recent history: the last changes and the files that change most. On this computer git is asked, with hooks and
    fsmonitor off as everywhere CodeLens runs git. Where it cannot be (the browser, a computer without git, a folder git
    refuses), .git is read directly (gitread.py)."""
    log = None
    if (p.root / ".git").exists():
        try:
            from ..ingest import git
            r = git("-c", "diff.renames=false", "log", "-n", "300", "--date=short", "--format=@@%h%x1f%ad%x1f%s", "--name-only", cwd=p.root, timeout=30)
            if r.returncode == 0:
                log = []
                for block in r.stdout.split("@@")[1:]:
                    head, _, rest = block.partition("\n")
                    sha, date, subject = (head.split("\x1f") + ["", ""])[:3]
                    log.append({"sha": sha, "date": date, "subject": subject, "files": [f for f in rest.splitlines() if f.strip()]})
        except Exception:
            log = None
    if log is None:
        try:
            from .gitread import repo_of
            repo = repo_of(p)
            log = repo.log(300) if repo else []
        except Exception:                                  # a .git it cannot read: say nothing
            log = []
    if not log:
        return None
    from .course import generated
    made = generated(p)                                # a tool rewrites these on every run: their churn says nothing about the work
    commits, hot = [], Counter()
    for c in log:
        files = c["files"]
        hot.update(f for f in files if f in p.facts and f not in made)
        commits.append({"sha": c["sha"], "date": c["date"], "subject": c["subject"][:200], "files": files[:12], "nfiles": len(files)})
    return {"count": len(commits), "first": commits[-1]["date"] if commits else "", "last": commits[0]["date"] if commits else "",
            "recent": commits[:8], "hot": [{"path": f, "n": n} for f, n in hot.most_common(8)]}


def glance(project) -> dict:
    return project.once("glance", lambda: project.once("glance_obj", lambda: Glance(project)).to_json())
