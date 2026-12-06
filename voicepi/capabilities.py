from __future__ import annotations

import ast
import hashlib
import http.client
import ipaddress
import json
import math
import operator
import os
import re
import shutil
import socket
import sqlite3
import ssl
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from datetime import datetime, timezone
from html import unescape
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from urllib.parse import quote, urlencode, urljoin, urlsplit

from .answer import focused_text, supplied_record
from .extract import SUPPORTED, InputError, sha, text, visible_html
from .index import STOP, collection_archive, tokens
from .hermes import Interrupted

OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
       ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod,
       ast.Pow: operator.pow}
HOST_TIMEOUT = 8
MAX_HTTP = 4 * 1024 * 1024
PUBLIC_REPO = re.compile(r"^[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}$")
ARTIFACT_TYPES = {".md", ".txt", ".csv", ".json", ".py", ".tsv"}
FILE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.-]{0,100}$")
VATICAN_DOCUMENTS = "https://www.vatican.va/roman_curia/congregations/cfaith/doc_doc_index.htm"


def calculate(expression: str, *, variables=None):
    if not expression or len(expression) > 280:
        raise InputError("Provide a bounded arithmetic expression")
    tree = ast.parse(expression, mode="eval")
    if sum(1 for _ in ast.walk(tree)) > 65:
        raise InputError("Expression is too complex")

    def number(node):
        if isinstance(node, ast.Name) and variables is not None and node.id in variables:
            used.add(node.id)
            value = variables[node.id]
        elif variables is None and isinstance(node, ast.Constant) and type(node.value) in (int, float):
            value = node.value
        elif isinstance(node, ast.UnaryOp) and type(node.op) in (ast.UAdd, ast.USub):
            value = number(node.operand) * (-1 if isinstance(node.op, ast.USub) else 1)
        elif isinstance(node, ast.BinOp) and type(node.op) in OPS:
            left, right = number(node.left), number(node.right)
            if isinstance(node.op, ast.Pow) and not (-18 <= right <= 18):
                raise InputError("Exponent is outside the bounded range")
            value = OPS[type(node.op)](left, right)
        else:
            raise InputError("Use only arithmetic operators and the permitted operands")
        if type(value) not in (int, float) or abs(value) > 1e90 or not math.isfinite(value):
            raise InputError("Arithmetic result is outside the supported range")
        return value

    used = set()
    try:
        result = number(tree.body)
    except ArithmeticError as exc:
        raise InputError(f"Calculation failed ({type(exc).__name__})") from exc
    if variables is not None and used != variables.keys():
        raise InputError("The calculation must use every declared operand")
    return result


def ratio_expression(expression: str):
    """Remove a percentage conversion already provided by the output formatter."""
    if len(expression) > 280:
        raise InputError("Provide a bounded arithmetic expression")
    body = ast.parse(expression, mode="eval").body

    def unscaled(node):
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult):
            for factor, other in ((node.left, node.right), (node.right, node.left)):
                if isinstance(factor, ast.Constant) and type(factor.value) in (int, float) and factor.value == 100:
                    return other
        return None

    if unscaled_body := unscaled(body):
        return ast.unparse(unscaled_body)
    if isinstance(body, ast.BinOp) and isinstance(body.op, ast.Div) and (numerator := unscaled(body.left)):
        return ast.unparse(ast.BinOp(left=numerator, op=body.op, right=body.right))
    return expression


class PublicHTTPS(http.client.HTTPSConnection):
    def __init__(self, host, address):
        super().__init__(host, 443, timeout=HOST_TIMEOUT, context=ssl.create_default_context())
        self.address = address

    def connect(self):
        sock = socket.create_connection((self.address, 443), HOST_TIMEOUT)
        try:
            self.sock = self._context.wrap_socket(sock, server_hostname=self.host)
        except BaseException:
            sock.close()
            raise


def fetch_public(url: str, headers=None, *, limit=MAX_HTTP, redirects=3, byte_range=False,
                 output=None, stop=None, progress=None, deadline=None):
    for _ in range(redirects + 1):
        parsed = urlsplit(url)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
                or parsed.port not in {443, None} or len(url) > 2500):
            raise InputError("Use a public HTTPS URL")
        host = parsed.hostname
        addresses = list(dict.fromkeys(item[4][0] for item in socket.getaddrinfo(
            host, 443, type=socket.SOCK_STREAM
        )))
        if not addresses or any(not ipaddress.ip_address(ip).is_global for ip in addresses):
            raise InputError("URL does not resolve exclusively to public addresses")
        connection = PublicHTTPS(host, next((ip for ip in addresses if ":" not in ip), addresses[0]))
        try:
            path = quote(parsed.path or "/", safe="/-._~!$&'()*+,;=:@%")
            if parsed.query:
                path += "?" + parsed.query
            connection.request("GET", path, headers={"User-Agent": "VoicePi/0.1", **(headers or {})})
            with connection.getresponse() as result:
                code = result.status
                if code in {301, 302, 303, 307, 308}:
                    location = result.getheader("Location")
                    if not location:
                        raise InputError("Public source returned an invalid redirect")
                    target = urljoin(url, location)
                    if urlsplit(target).hostname != host:
                        headers = {key: value for key, value in (headers or {}).items()
                                   if byte_range and key in {"Range", "Cache-Control"}}
                    url = target
                    continue
                if code != 200 and not (byte_range and code == 206):
                    raise InputError(f"Public source returned HTTP {code}")
                if byte_range and code != 206:
                    raise InputError("The archive host did not honor the byte-range request")
                if output is not None:
                    total = result.getheader("Content-Length", "")
                    expected = int(total) if total.isdecimal() else None
                    if expected is not None and expected > limit:
                        raise InputError("Public download exceeds the size limit")
                    received = 0
                    while True:
                        if stop is not None and stop.is_set():
                            raise Interrupted("Request was stopped")
                        if deadline is not None and time.monotonic() >= deadline:
                            raise InputError("The public download exceeded its time limit")
                        chunk = result.read(min(1024 * 1024, limit - received + 1))
                        if not chunk:
                            break
                        received += len(chunk)
                        if received > limit:
                            raise InputError("Public download exceeds the size limit")
                        output.write(chunk)
                        if progress:
                            progress(received, expected)
                    if expected is not None and received != expected:
                        raise InputError("The public download ended before the advertised size")
                    return received, result.getheader("Content-Type", ""), url
                raw = result.read(limit + 1)
                if len(raw) > limit:
                    raise InputError("Public source exceeds the size limit")
                return raw, result.getheader("Content-Range" if byte_range else "Content-Type", ""), url
        finally:
            connection.close()
    raise InputError("Public source exceeded the redirect limit")


def web_search(query: str):
    if key := os.getenv("VOICEPI_BRAVE_KEY"):
        raw, _, _ = fetch_public(
            "https://api.search.brave.com/res/v1/web/search?" + urlencode({"q": query, "count": 6}),
            {"X-Subscription-Token": key, "Accept": "application/json"},
        )
        return [
            {"title": item.get("title", ""), "url": item.get("url", ""),
             "snippet": item.get("description", "")}
            for item in json.loads(raw).get("web", {}).get("results", [])[:6]
        ]
    raw, _, _ = fetch_public(
        "https://en.wikipedia.org/w/api.php?" + urlencode({
            "action": "query", "list": "search", "srsearch": query, "srlimit": 5, "format": "json",
        })
    )
    return [
        {"title": item["title"], "url": "https://en.wikipedia.org/?curid=" + str(item["pageid"]),
         "snippet": visible_html(item.get("snippet", "").encode())}
        for item in json.loads(raw).get("query", {}).get("search", [])
    ]


def vatican_declaration(query):
    class IndexLinks(HTMLParser):
        def __init__(self):
            super().__init__()
            self.links = []
            self.href = ""
            self.parts = []

        def handle_starttag(self, tag, attrs):
            if tag == "a":
                self.href = dict(attrs).get("href") or ""
                self.parts = []

        def handle_data(self, value):
            if self.href:
                self.parts.append(value)

        def handle_endtag(self, tag):
            if tag == "a" and self.href:
                self.links.append((self.href, " ".join("".join(self.parts).split())))
                self.href = ""

    raw, _, index = fetch_public(VATICAN_DOCUMENTS)
    parser = IndexLinks()
    parser.feed(text(raw))
    wanted = set(tokens(query)) - STOP - {"search", "web", "new", "recent", "latest", "declaration", "vatican", "holy", "see"}
    if {"human", "person"} <= wanted:
        wanted.add("dignity")
    ranked = []
    for href, title in parser.links:
        url = urljoin(index, href)
        target = urlsplit(url)
        if (target.scheme != "https" or target.hostname not in {"www.vatican.va", "press.vatican.va", "vatican.va"}
                or not target.path.endswith(("_en.html", "_en.htm")) or "cfaith/documents/" not in target.path
                or not title.casefold().startswith("declaration ")):
            continue
        score = len(wanted.intersection(tokens(title)))
        if score >= 2:
            ranked.append((score, title, url))
    if not ranked:
        return None
    ranked.sort(key=lambda item: -item[0])
    if len(ranked) > 1 and ranked[0][0] == ranked[1][0]:
        return None
    _, title, url = ranked[0]
    return title, url, index, sha(raw)


def github_source(repository: str, path: str, revision: str):
    if not PUBLIC_REPO.fullmatch(repository):
        raise InputError("Use a GitHub repository in owner/repository form")
    repository = "/".join(quote(part, safe="") for part in repository.split("/"))
    api = "https://api.github.com/repos/" + repository
    headers = {"Accept": "application/vnd.github+json"}
    if path and re.fullmatch(r"[a-f0-9]{40}", revision):
        commit = revision
    elif revision:
        commit = json.loads(fetch_public(api + "/commits/" + quote(revision, safe=""), headers)[0])["sha"]
    else:
        metadata = json.loads(fetch_public(api, headers)[0])
        branch = metadata["default_branch"]
        commit = json.loads(fetch_public(api + "/commits/" + quote(branch, safe=""), headers)[0])["sha"]
    if not re.fullmatch(r"[a-f0-9]{40}", commit):
        raise InputError("GitHub did not return a commit identity")
    if not path:
        tree = json.loads(fetch_public(api + "/git/trees/" + commit + "?recursive=1", headers)[0])
        files = [item["path"] for item in tree.get("tree", []) if item.get("type") == "blob"]
        return {"commit": commit, "files": files[:250], "truncated": len(files) > 250 or tree.get("truncated", False)}
    relative = PurePosixPath(path)
    if relative.is_absolute() or ".." in relative.parts:
        raise InputError("Use a path inside that repository")
    encoded = quote(str(relative), safe="/")
    url = "https://raw.githubusercontent.com/" + repository + "/" + commit + "/" + encoded
    raw, _, _ = fetch_public(url)
    return {"commit": commit, "url": "https://github.com/" + repository + "/blob/" + commit + "/" + encoded,
            "path": str(relative), "raw": raw}


def python_result(code: str, inputs: Path, *, study_runtime: Path | None = None):
    sandbox = shutil.which("bwrap")
    if not sandbox or sys.platform != "linux":
        raise InputError("The isolated Python runner is unavailable on this host")
    if not code.strip() or len(code.encode()) > 24_000:
        raise InputError("Python program is empty or exceeds the source limit")
    if study_runtime is not None and not (study_runtime / "bin/python").is_file():
        raise InputError("The private CPU PyTorch runtime is unavailable on the Pi.")
    with tempfile.TemporaryDirectory(prefix="voicepi-python-") as directory:
        path = Path(directory)
        script = path / "task.py"
        script.write_text(code, encoding="utf-8")
        mounts = []
        for root in ("/usr", "/lib", "/lib64", "/bin"):
            if Path(root).exists():
                mounts.extend(("--ro-bind", root, root))
        if inputs.is_dir():
            mounts.extend(("--ro-bind", str(inputs), "/inputs"))
        python, cpu, memory, handles, wall = "/usr/bin/python3", 4, 268435456, 24, 8
        limits_env = []
        if study_runtime is not None:
            mounts.extend(("--ro-bind", str(study_runtime), "/opt/voicepi-study"))
            python, cpu, memory, handles, wall = "/opt/voicepi-study/bin/python", 40, 3 * 1024**3, 96, 55
            limits_env = ["--setenv", "OMP_NUM_THREADS", "1", "--setenv", "OPENBLAS_NUM_THREADS", "1"]
        launcher = (
            "import resource,runpy;"
            f"resource.setrlimit(resource.RLIMIT_CPU,({cpu},{cpu}));"
            f"resource.setrlimit(resource.RLIMIT_AS,({memory},{memory}));"
            "resource.setrlimit(resource.RLIMIT_FSIZE,(65536,65536));"
            f"resource.setrlimit(resource.RLIMIT_NOFILE,({handles},{handles}));"
            "resource.setrlimit(resource.RLIMIT_NPROC,(6,6));"
            "runpy.run_path('/task.py',run_name='__main__')"
        )
        command = [sandbox, "--unshare-all", "--die-with-parent", "--new-session", "--clearenv",
                   "--cap-drop", "ALL", "--setenv", "PATH", "/usr/bin:/bin",
                   *limits_env,
                   "--ro-bind", str(script), "/task.py", "--proc", "/proc", "--dev", "/dev",
                   "--size", "8388608", "--tmpfs", "/tmp",
                   "--chdir", "/tmp", *mounts, python, "-I", "-B", "-c", launcher]
        with (path / "stdout").open("w+b") as stdout, (path / "stderr").open("w+b") as stderr:
            try:
                result = subprocess.run(command, stdout=stdout, stderr=stderr, timeout=wall, check=False)
            except subprocess.TimeoutExpired:
                return {"exit_code": None, "status": "timed_out", "output": ""}
            stdout.seek(0)
            stderr.seek(0)
            output = text(stdout.read(48_000 if study_runtime is not None else 5000))
            errors = text(stderr.read(1800))
        return {"exit_code": result.returncode, "status": "completed" if result.returncode == 0 else "failed",
                "output": output, "stderr": errors}


def query_database(path: Path, statement: str):
    if not path.is_file() or path.is_symlink():
        raise InputError("Configured database is unavailable")
    if not re.match(r"\s*(SELECT|WITH)\b", statement, re.I) or len(statement) > 5000:
        raise InputError("Use one read-only SQL SELECT statement")
    deadline = time.monotonic() + 2
    denied_functions = {"load_extension", "writefile", "readfile", "fts3_tokenizer", "eval"}

    def authorize(action, table, field, database, origin):
        if action == sqlite3.SQLITE_FUNCTION and (field or "").lower() in denied_functions:
            return sqlite3.SQLITE_DENY
        allowed = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION,
                   sqlite3.SQLITE_RECURSIVE}
        return sqlite3.SQLITE_OK if action in allowed else sqlite3.SQLITE_DENY

    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
        db.enable_load_extension(False)
        db.set_authorizer(authorize)
        db.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
        cursor = db.execute(statement)
        rows = cursor.fetchmany(61)
        columns = [column[0] for column in cursor.description]
        return {"columns": columns, "rows": [
            [value if isinstance(value, (int, float)) or value is None else str(value)[:400] for value in row]
            for row in rows[:60]
        ], "truncated": len(rows) > 60}


def evidence_for_calculation(expression, value):
    body = f"{expression} = {value}"
    return supplied_record("", "VoicePi calculator", "Arithmetic " + body, kind="computed")


def evidence_for_public_page(url, question):
    raw, content_type, canonical = fetch_public(url)
    retrieved_at = datetime.now(timezone.utc).isoformat()
    page_title = ""
    if "html" in content_type:
        body = visible_html(raw)
        if match := re.search(r"<title\b[^>]*>(.*?)</title\s*>", text(raw), re.I | re.S):
            page_title = " ".join(unescape(match[1]).split())[:180]
    elif content_type.startswith("text/") or "json" in content_type:
        body = text(raw)
    else:
        name = PurePosixPath(urlsplit(canonical).path).name
        if "application/pdf" in content_type and not name.lower().endswith(".pdf"):
            name = "download.pdf"
        elif "application/zip" in content_type and not name.lower().endswith(".zip"):
            name = "download.zip"
        return external_file(name, raw, canonical, question, retrieved_at)
    if not body.strip():
        raise InputError("The public page has no readable text")
    record = supplied_record("", canonical, focused_text(body, question), kind="external", url=canonical)
    fingerprint = sha(raw)
    records = [{**record, "digest": fingerprint, "retrieved_at": retrieved_at, "web_title": page_title}]
    # Keep the heading and opening available when ranking sends a long page's later sections.
    opening = body[:3300].strip()
    if opening and opening not in record["text"]:
        intro = supplied_record("", canonical, opening, kind="external", url=canonical)
        records.insert(0, {**intro, "locator": "web page opening", "digest": fingerprint, "retrieved_at": retrieved_at, "web_title": page_title})
    return records


def external_file(name, raw, url, question, retrieved_at=None):
    extension = PurePosixPath(name).suffix.lower()
    if extension not in SUPPORTED | {".zip"}:
        raise InputError("The public resource has an unsupported format")
    passages, issues = collection_archive(name, raw)
    if not passages:
        raise InputError(issues[0]["issue"] if issues else "The public resource contains no readable sources")
    wanted = set(tokens(question)) - STOP
    ranked = sorted(passages, key=lambda passage: -len(wanted.intersection(tokens(passage.text))))
    stamp = retrieved_at or datetime.now(timezone.utc).isoformat()
    records = []
    for passage in ranked[:6]:
        source = f"{url} · {passage.source}"
        record = supplied_record("", source, focused_text(passage.text, question, 4800),
                                 kind="external", url=url)
        records.append({**record, "locator": passage.locator, "digest": passage.digest, "retrieved_at": stamp, "web_title": name})
    return records


def evidence_for_python(code, result, input_digest=""):
    fingerprint = hashlib.sha256(code.encode()).hexdigest()
    body = f"Isolated Python {result['status']} with exit code {result['exit_code']}.\n"
    if result.get("output"):
        body += "Output: " + result["output"].strip() + "\n"
    if result.get("stderr"):
        body += "Errors: " + result["stderr"].strip() + "\n"
    body += "Program SHA-256: " + fingerprint
    if input_digest:
        body += "\nInput SHA-256: " + input_digest
    return supplied_record("", "VoicePi isolated Python", body, kind="computed")
