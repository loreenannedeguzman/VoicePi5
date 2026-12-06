from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import re
import secrets
import shutil
import tempfile
import threading
import time
from html import escape
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

from aiohttp import ClientError, web

from . import __version__, retail, retail_expansion, retail_operations
from .answer import Scope, checked_path
from .archive import MAX_FULL_ARCHIVE
from .extract import MAX_FILE, InputError, sha
from .hermes import BackendError
from .index import benchmark_passages, collection_name
from .runtime import VoicePi, response_error, string
from .voice import FAREWELL, GREETING, MAX_HOSTED_READ, key, live, local_speak, speak, speech_excerpt

SITE = Path(__file__).resolve().parent / "site"
SERVICE = web.AppKey("service", VoicePi)
BENCH = web.AppKey("bench_root", Path)
SPEECH = web.AppKey("speech_tasks", dict)
GMAIL_FLOW = web.AppKey("gmail_flow", dict)
RETAIL_REFRESH = web.AppKey("retail_refresh", asyncio.Lock)
GMAIL_SETUP = "/setup/gmail"
GMAIL_COOKIE = "voicepi_gmail_state"
GITHUB_SETUP = "/setup/github"
GITHUB_COOKIE = "voicepi_github_setup"
LOG = logging.getLogger(__name__)


def flag(name, default=False):
    return os.getenv(name, str(int(default))).lower() in {"1", "true", "yes"}


def document_navigation(request):
    return (request.headers.get("Sec-Fetch-Mode") == "navigate"
            and request.headers.get("Sec-Fetch-Dest") == "document")


def local_setup_form(request):
    return (request.method == "POST" and document_navigation(request)
            and request.headers.get("Origin") == "null"
            and request.headers.get("Sec-Fetch-Site") == "same-origin")


@web.middleware
async def guard(request, handler):
    host = request.host.split(":", 1)[0].lower()
    if host not in {"127.0.0.1", "localhost"}:
        return web.json_response({"error": "VoicePi uses local access"}, status=403)
    origin = request.headers.get("Origin", "")
    gmail_document = request.path in {GMAIL_SETUP, GMAIL_SETUP + "/callback"} and document_navigation(request)
    # Some embedded browsers omit navigation metadata on a top-level read.
    # The setup page supplies no CORS access and denies embedding.
    github_document = request.path == GITHUB_SETUP
    setup_document = request.method == "GET" and (gmail_document or github_document)
    setup_form = request.path in {GMAIL_SETUP, GITHUB_SETUP} and local_setup_form(request)
    if origin and urlsplit(origin).netloc != request.host and not (setup_document or setup_form):
        return web.json_response({"error": "Origin is outside VoicePi"}, status=403)
    try:
        result = await handler(request)
    except InputError as exc:
        result = web.json_response({"error": str(exc)}, status=400)
    except BackendError as exc:
        result = web.json_response({"error": str(exc)}, status=503)
    except (json.JSONDecodeError, UnicodeError, TypeError, KeyError):
        result = web.json_response({"error": "Malformed request"}, status=400)
    except OSError as exc:
        result = web.json_response({"error": response_error(exc)}, status=422)
    if not result.prepared:
        result.headers["X-Content-Type-Options"] = "nosniff"
        result.headers["Referrer-Policy"] = ("same-origin" if request.path == GMAIL_SETUP and request.method == "GET"
                                             else "no-referrer")
        result.headers["Cache-Control"] = "no-store"
        result.headers.setdefault("Content-Security-Policy", (
            "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; "
            "connect-src 'self' ws://127.0.0.1:* ws://localhost:*; media-src 'self' blob:"
        ))
    return result


async def request_object(request, limit=3_100_000):
    if request.content_length is not None and request.content_length > limit:
        raise InputError("Request exceeds the size limit")
    raw = await request.read()
    if len(raw) > limit:
        raise InputError("Request exceeds the size limit")
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise InputError("Expected a JSON object")
    return value


async def health(request):
    return web.json_response({"ok": True, "name": "VoicePi", "version": __version__})


async def adapter_ingest(request):
    value = await request_object(request, 16_000)
    root = request.app[BENCH]
    service = request.app[SERVICE]
    directory = checked_path(value.get("dir"), root)
    if not directory.is_dir():
        raise InputError("Benchmark directory does not exist")
    collection = collection_name(value.get("collection"))
    count = await asyncio.to_thread(
        service.benchmark_library.replace, collection, benchmark_passages(directory), scope="benchmark",
    )
    result = {"ok": True, "pages": count}
    if service.benchmark_library.embeddings:
        result["semantic_vectors"] = await asyncio.to_thread(service.benchmark_library.semantic_count, collection)
        issues = await asyncio.to_thread(service.benchmark_library.require, collection, "benchmark")
        if issues:
            result["issues"] = issues
    return web.json_response(result)


async def adapter_retrieve(request):
    value = await request_object(request, 25_000)
    collection = collection_name(value.get("collection"))
    question = string(value.get("question"), "question", 12_000)
    count = value.get("k", 10)
    if type(count) is not int or not 1 <= count <= 100:
        raise InputError("Expected k between 1 and 100")
    library = request.app[SERVICE].benchmark_library
    await asyncio.to_thread(library.require, collection, "benchmark")
    results = await asyncio.to_thread(library.search, collection, question, count)
    return web.json_response({"pages": [result["id"] for result in results]})


async def adapter_answer(request):
    value = await request_object(request)
    service = request.app[SERVICE]
    question = string(value.get("question"), "question", 12_000)
    records = await asyncio.to_thread(
        service.benchmark_answers.benchmark_context, value, request.app[BENCH], question,
    )
    scope = Scope("", "benchmark", False)
    settled = await asyncio.to_thread(
        service.benchmark_answers.answer, question, scope, records=records,
        mode=value["mode"], query_time=value.get("query_time"),
    )
    return web.json_response({"answer": settled["answer"], "cited": settled["cited"]})


async def status(request):
    service = request.app[SERVICE]
    try:
        live_gateway = await asyncio.to_thread(service.hermes.request, "/health", timeout=2)
        hermes_ready = live_gateway.get("status") in {"ok", "healthy", "running"} or live_gateway.get("ok") is True
    except BackendError:
        hermes_ready = False
    return web.json_response({
        "hermes": hermes_ready, "gemini_configured": bool(key()), "ocr": service.ocr_available,
        "mail_configured": service.mail_configured(),
        "semantic_configured": bool(service.library.embeddings),
        "sources": service.collections(), "benchmark_version": __version__,
    })


async def upload(request):
    service = request.app[SERVICE]
    name = unquote(request.headers.get("X-Filename", ""), errors="strict")
    length = request.content_length
    if name.casefold().endswith(".zip") and (length is None or length > MAX_FILE):
        limit = min(MAX_FULL_ARCHIVE, shutil.disk_usage(service.uploads).free - 64 * 1024**2)
        if limit <= 0 or length is not None and length > limit:
            raise InputError("The ZIP exceeds the intake limit or available space on the Pi")
        size = 0
        with tempfile.TemporaryDirectory(prefix=".upload-", dir=service.uploads) as directory:
            path = Path(directory) / "input.zip"
            with path.open("xb") as target:
                async for chunk in request.content.iter_chunked(1024 * 1024):
                    size += len(chunk)
                    if size > limit:
                        raise InputError("The ZIP exceeds the intake limit or available space on the Pi")
                    target.write(chunk)
            result = await asyncio.to_thread(service.upload_large_zip, name, path)
        return web.json_response(result, status=201)
    raw = await request.read()
    if len(raw) > MAX_FILE:
        raise InputError("Upload exceeds 48 MiB")
    result = await asyncio.to_thread(service.upload, name, raw)
    return web.json_response(result, status=201)


async def start(request):
    value = await request_object(request, 25_000)
    job = request.app[SERVICE].start(value)
    return web.json_response({"id": job}, status=202)


async def remove_upload(request):
    await asyncio.to_thread(request.app[SERVICE].remove_upload, request.match_info["collection"])
    return web.Response(status=204)


def owner(request):
    return string(request.headers.get("X-Conversation"), "conversation", 100)


async def result(request):
    service = request.app[SERVICE]
    return web.json_response(service.get_job(request.match_info["job"], owner(request)).view())


async def cancel(request):
    service = request.app[SERVICE]
    return web.json_response(service.cancel(request.match_info["job"], owner(request)))


async def speech(request):
    service = request.app[SERVICE]
    identity = request.match_info["job"]
    turn = service.get_job(identity, owner(request))
    if turn.stage != "completed" or not turn.result or turn.scope.stop.is_set():
        raise InputError("There is no completed answer to speak")
    if turn.result["status"] == "farewell":
        return await cue_speech(request, "farewell")
    mode = request.query.get("mode", "standard")
    if mode not in {"standard", "fast"}:
        raise InputError("Unknown speech mode")
    task_key = (identity, mode)
    tasks = request.app[SPEECH]
    if mode not in turn.speech:
        async def render():
            try:
                text = turn.result.get("speech_text") or turn.result["answer"]
                turn.speech[mode] = await reply_audio(text, language=turn.result.get("language", ""),
                                                     read_full=turn.result.get("read_full", False),
                                                     fast=mode == "fast")
            finally:
                tasks.pop(task_key, None)

        task = tasks.get(task_key)
        if task is None:
            task = tasks[task_key] = asyncio.create_task(render())
        await asyncio.shield(task)
    if turn.scope.stop.is_set():
        raise InputError("Speech was interrupted")
    audio, engine = turn.speech[mode]
    if turn.result.get("speech_text"):
        with service.lock, service.receipts.open("a", encoding="utf-8") as log:
            log.write(json.dumps({"event": "summary_audio_served", "id": identity, "bytes": len(audio)}) + "\n")
    return web.Response(body=audio, content_type="audio/wav", headers={"X-VoicePi-Speech-Engine": engine})


async def welcome_speech(request):
    owner(request)
    return await cue_speech(request, "welcome")


async def reply_audio(words, *, language="", read_full=False, fast=False):
    language = language.lower().split("-", 1)[0]
    if read_full and len(words) > MAX_HOSTED_READ:
        return await local_speak(words, language=language), "local"
    local_first = fast and language in {"", "en", "es"}
    if local_first:
        try:
            return await local_speak(speech_excerpt(words, full=read_full), language=language), "local"
        except (BackendError, OSError, TimeoutError):
            pass
    try:
        return await speak(words, full=read_full), "hosted"
    except (BackendError, ClientError, TimeoutError):
        if local_first:
            raise
        return await local_speak(words, language=language), "local"


async def cue_speech(request, cue):
    folder = request.app[SERVICE].data / "voice-cues"
    voice = os.getenv("VOICEPI_VOICE", "Aoede")
    words = {"welcome": GREETING, "farewell": FAREWELL}
    settings = "\0".join((voice, os.getenv("VOICEPI_TTS_MODEL", "gemini-3.8-flash-lite-tts"), *words.values()))
    paths = {name: folder / (name + "-" + sha(settings.encode())[:20] + ".wav") for name in words}

    async def generate():
        if all(path.is_file() and not path.is_symlink() for path in paths.values()):
            cached = {name: path.read_bytes() for name, path in paths.items()}
            if all(value.startswith(b"RIFF") for value in cached.values()):
                return cached
        try:
            audio = {name: await speak(line) for name, line in words.items()}
        except (BackendError, TimeoutError):
            return {name: await local_speak(line) for name, line in words.items()}
        folder.mkdir(mode=0o700, exist_ok=True)
        for name, path in paths.items():
            temporary = folder / ("." + path.name + ".part")
            temporary.write_bytes(audio[name])
            temporary.replace(path)
        return audio

    tasks = request.app[SPEECH]
    task = tasks.get("session-cues")
    if task is None:
        task = tasks["session-cues"] = asyncio.create_task(generate())
    try:
        audio = await asyncio.shield(task)
    except Exception:
        if tasks.get("session-cues") is task:
            tasks.pop("session-cues", None)
        raise
    return web.Response(body=audio[cue], content_type="audio/wav")


async def artifact(request):
    file = request.app[SERVICE].artifact(request.match_info["identity"], request.match_info["name"])
    if file.name in {"Study reviewer.html", "Study diagrams.html", "Autoencoder results.html",
                      "Study findings.html", "Study comparison.html", "Results infographic.html"} and request.query.get("preview") == "1":
        return web.FileResponse(file, headers={
            "Content-Type": "text/html; charset=utf-8",
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; "
                                       "frame-ancestors 'self'; sandbox allow-popups allow-popups-to-escape-sandbox",
        })
    return web.FileResponse(file, headers={"Content-Disposition": "attachment; filename*=UTF-8''" + quote(file.name)})


async def music_file(request):
    return web.FileResponse(request.app[SERVICE].music_file(request.match_info["identity"]))


def _retail_file(request):
    service, identity = request.app[SERVICE], request.match_info["identity"]
    for filename in (retail.REPORT_FILE, retail_expansion.REPORT_FILE, retail_operations.REPORT_FILE):
        try:
            return service.artifact(identity, filename)
        except InputError:
            continue
    raise InputError("The retail dashboard is unavailable")


def _retail_data(request):
    file = _retail_file(request)
    report = json.loads(file.read_text(encoding="utf-8"))
    if report.get("type") == "retail_operations":
        return report, None
    if report.get("type") != "retail_inventory":
        raise InputError("The retail dashboard is unavailable")
    market = file.with_name("retail-market.json")
    if market.is_file() and not market.is_symlink():
        saved = json.loads(market.read_text(encoding="utf-8"))
        report["market"] = saved.get("market", saved)
        if "operating_costs" in saved:
            report["operating_costs"] = saved["operating_costs"]
        report["findings"] = retail.findings(report)
    return report, market


async def retail_page(request):
    file = _retail_file(request)
    return web.FileResponse(SITE / ("retail-operations.html" if file.name == retail_operations.REPORT_FILE else "retail.html"))


async def retail_data(request):
    report, _ = _retail_data(request)
    return web.json_response(report)


async def retail_source(request):
    report, _ = _retail_data(request)
    collection = report.get("input_collection", "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", collection):
        raise InputError("The dashboard source is unavailable")
    sources = {"workbook-1": report["workbooks"][0], "workbook-2": report["workbooks"][1],
               "directory": report.get("expansion")}
    source = sources.get(request.match_info["source"])
    service = request.app[SERVICE]
    if not source or source["source"] not in {file["source"] for file in service.library.sources(collection)}:
        raise InputError("The dashboard source is unavailable")
    raw = service._selected_source_bytes(collection, source["source"])
    if sha(raw) != source["sha256"]:
        raise InputError("The input has changed since this dashboard was created")
    filename = Path(source["source"]).name
    return web.Response(body=raw, headers={"Content-Disposition": "attachment; filename*=UTF-8''" + quote(filename)})


async def retail_refresh(request):
    lock = request.app[RETAIL_REFRESH]
    if lock.locked():
        return web.json_response({"error": "A market refresh is already running."}, status=409)
    async with lock:
        report, market = _retail_data(request)
        if not report.get("allow_web"):
            return web.json_response({"error": "Web access was disabled when the dashboard was created."}, status=403)
        stop = threading.Event()
        try:
            if "expansion" in report:
                await asyncio.gather(asyncio.to_thread(retail.refresh, report, stop),
                                     asyncio.to_thread(retail_expansion.refresh_costs, report, stop))
            else:
                await asyncio.to_thread(retail.refresh, report, stop)
        finally:
            stop.set()
        snapshot = {key: report[key] for key in ("market", "operating_costs") if key in report}
        with tempfile.NamedTemporaryFile(dir=market.parent, prefix=".retail-", delete=False) as temporary:
            staged = Path(temporary.name)
            temporary.write(json.dumps(snapshot, ensure_ascii=False).encode())
        try:
            staged.replace(market)
        finally:
            staged.unlink(missing_ok=True)
        return web.json_response({**snapshot, "findings": retail.findings(report)})


async def archive_file(request):
    if not request.match_info["index"].isdecimal():
        raise InputError("This archive download is unavailable")
    path, name = request.app[SERVICE].archive_file(request.match_info["identity"], int(request.match_info["index"]))
    return web.FileResponse(path, headers={"Content-Disposition": "attachment; filename*=UTF-8''" + quote(name)})


async def mail_file(request):
    index = request.match_info["index"]
    if not re.fullmatch(r"\d{1,2}", index):
        raise InputError("This Gmail attachment is unavailable.")
    service = request.app[SERVICE]
    job = request.match_info["job"]
    if "preview" in request.query:
        path = service.mail_preview(job, int(index), request.query["preview"])
        return web.FileResponse(path, headers={
            "Content-Type": "text/html; charset=utf-8",
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; "
                                       "form-action 'none'; frame-ancestors 'self'; sandbox",
        })
    path, name = service.mail_file(job, int(index), owner(request))
    return web.FileResponse(path, headers={"Content-Disposition": "attachment; filename*=UTF-8''" + quote(name)})


async def pdf_image(request):
    service = request.app[SERVICE]
    page = service.pdf_page(request.match_info["identity"])
    data = await asyncio.to_thread(service.pdf.image, page)
    return web.Response(body=data, content_type="image/png")


async def pdf_file(request):
    service = request.app[SERVICE]
    page = service.pdf_page(request.match_info["identity"])
    data = await asyncio.to_thread(service.pdf.file, page)
    return web.Response(body=data, content_type="application/pdf", headers={
        "Content-Disposition": "inline; filename*=UTF-8''" + quote(page.title + ".pdf"),
    })


async def presentation_file(request):
    data, name = await asyncio.to_thread(request.app[SERVICE].presentation_file, request.match_info["identity"])
    return web.Response(body=data, content_type="application/octet-stream", headers={
        "Content-Disposition": "attachment; filename*=UTF-8''" + quote(name), "Cache-Control": "no-store",
    })


async def internal_tool(request):
    service = request.app[SERVICE]
    if not secrets.compare_digest(request.headers.get("Authorization", ""), "Bearer " + service.tool_key):
        return web.json_response({"error": "VoicePi tool authentication required"}, status=403)
    value = await request_object(request, 130_000)
    scope = string(value.get("scope"), "scope token", 100)
    name = string(value.get("tool"), "tool", 100)
    args = value.get("args")
    if not isinstance(args, dict):
        raise InputError("Tool arguments must be an object")
    try:
        answer = await asyncio.to_thread(service.tool, scope, name, args)
    except Exception as exc:
        return web.json_response({"error": response_error(exc)}, status=422)
    return web.json_response(answer)


async def microphone(request):
    return await live(request, request.app[SERVICE])


def gmail_setup_page(connected=False, error=False):
    notice = '<p>Google authorization did not complete. Try again and allow Gmail read access.</p>' if error else ''
    if connected:
        body = '<p>Gmail is connected for read-only access. Ask VoicePi for mail when you want it to use Gmail.</p><a href="/">Open VoicePi</a><form method="post" action="/setup/gmail"><button>Reconnect with Google</button></form>'
    else:
        body = '<p>Authorize VoicePi to find and read mail when you ask for it.</p><form method="post" action="/setup/gmail"><button>Continue with Google</button></form>'
    return web.Response(text='<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>VoicePi Gmail setup</title><h1>VoicePi Gmail setup</h1>'
                        + notice + body + '</html>', content_type="text/html")


async def gmail_setup(request):
    gmail = request.app[SERVICE].gmail
    if request.method != "POST":
        return gmail_setup_page(gmail.connected(), request.query.get("retry") == "1")
    if not re.fullmatch(r"127\.0\.0\.1:[0-9]{1,5}", request.host):
        raise InputError("Open Gmail setup using VoicePi’s 127.0.0.1 address")
    if request.headers.get("Sec-Fetch-Site") == "cross-site":
        raise InputError("Open Gmail setup directly in VoicePi")
    state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(64)
    redirect = f"http://{request.host}{GMAIL_SETUP}/callback"
    url = gmail.authorization(redirect, state, verifier)
    flow = request.app[GMAIL_FLOW]
    flow.clear()
    flow.update(state=state, verifier=verifier, redirect=redirect, expires=time.monotonic() + 600)
    response = web.HTTPSeeOther(url)
    response.set_cookie(GMAIL_COOKIE, state, httponly=True, samesite="Lax", max_age=600, path=GMAIL_SETUP)
    return response


async def gmail_callback(request):
    flow = request.app[GMAIL_FLOW]
    state, cookie = request.query.get("state", ""), request.cookies.get(GMAIL_COOKIE, "")
    if (not flow or flow["expires"] <= time.monotonic() or not state.isascii() or not cookie.isascii()
            or not secrets.compare_digest(state, flow["state"]) or not secrets.compare_digest(cookie, state)
            or flow["redirect"] != f"http://{request.host}{GMAIL_SETUP}/callback"):
        return web.HTTPSeeOther(GMAIL_SETUP + "?retry=1")
    verifier, redirect = flow["verifier"], flow["redirect"]
    flow.clear()
    location = GMAIL_SETUP
    code = request.query.get("code", "")
    if not code.isascii() or not 0 < len(code) < 2048 or request.query.get("error"):
        location += "?retry=1"
    else:
        try:
            await asyncio.to_thread(request.app[SERVICE].gmail.finish, code, redirect, verifier)
        except InputError as exc:
            LOG.warning("Gmail authorization failed: %s", exc)
            location += "?retry=1"
    response = web.HTTPSeeOther(location)
    response.del_cookie(GMAIL_COOKIE, path=GMAIL_SETUP)
    return response


async def github_setup(request):
    github = request.app[SERVICE].github
    error = ""
    if request.method == "POST":
        if ((request.headers.get("Origin") != f"http://{request.host}" and not local_setup_form(request))
                or request.headers.get("Sec-Fetch-Site") == "cross-site"):
            raise InputError("Open GitHub setup directly from VoicePi.")
        if request.content_type != "application/x-www-form-urlencoded" or not 0 < (request.content_length or 0) <= 4096:
            raise InputError("GitHub setup requires the local form.")
        form = await request.post()
        state, cookie = form.get("state", ""), request.cookies.get(GITHUB_COOKIE, "")
        if not state or not state.isascii() or not cookie.isascii() or not secrets.compare_digest(state, cookie):
            raise InputError("Reload GitHub setup and try again.")
        try:
            await asyncio.to_thread(github.connect, str(form.get("token", "")).strip())
        except InputError as exc:
            error = str(exc)
        else:
            return web.HTTPSeeOther(GITHUB_SETUP)
    login = github.login()
    notice = f"<p>Connected as <strong>{escape(login)}</strong>.</p>" if login else "<p>GitHub authorization is required.</p>"
    if error:
        notice += f"<p role='alert'>{escape(error)}</p>"
    state = secrets.token_urlsafe(32)
    body = ('<!doctype html><html lang="en"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            '<title>VoicePi GitHub setup</title><h1>VoicePi GitHub setup</h1>'
            + notice +
            '<p><a href="https://github.com/settings/personal-access-tokens/new" target="_blank" rel="noopener noreferrer">'
            'Create a fine-grained token on GitHub</a>. Select your personal account, choose the repositories, '
            'and give <strong>Contents</strong> read and write access.</p>'
            f'<form method="post" action="{GITHUB_SETUP}"><input type="hidden" name="state" value="{state}">'
            '<label for="token">GitHub token</label> <input id="token" name="token" type="password" '
            'maxlength="420" autocomplete="off" required> <button>Connect GitHub</button></form>'
            '<p><a href="/">Open VoicePi</a></p></html>')
    response = web.Response(text=body, content_type="text/html", headers={
        "Content-Security-Policy": "default-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
    })
    response.set_cookie(GITHUB_COOKIE, state, httponly=True, samesite="Strict", max_age=1800, path=GITHUB_SETUP)
    return response


async def home(request):
    return web.FileResponse(SITE / "index.html")


async def asset(request):
    name = request.match_info["name"]
    if name not in {"app.js", "mic.js", "style.css", "retail.js", "retail-expansion.js", "retail-operations.js", "retail.css"}:
        raise web.HTTPNotFound()
    return web.FileResponse(SITE / name)


def make_app(service: VoicePi, bench_root: Path):
    app = web.Application(middlewares=[guard], client_max_size=MAX_FILE)
    app[SERVICE], app[BENCH], app[SPEECH] = service, bench_root.resolve(), {}
    app[GMAIL_FLOW] = {}
    app[RETAIL_REFRESH] = asyncio.Lock()
    app.add_routes([
        web.get("/", home), web.get("/assets/{name}", asset),
        web.get("/health", health), web.post("/ingest", adapter_ingest),
        web.post("/retrieve", adapter_retrieve), web.post("/answer", adapter_answer),
        web.get("/api/status", status), web.post("/api/upload", upload), web.post("/api/turn", start),
        web.delete("/api/sources/{collection}", remove_upload),
        web.get("/api/jobs/{job}", result), web.post("/api/jobs/{job}/stop", cancel),
        web.get("/api/jobs/{job}/speech", speech),
        web.get("/api/voice/welcome", welcome_speech),
        web.get("/api/artifacts/{identity}/{name}", artifact),
        web.get("/retail/{identity}", retail_page), web.get("/api/retail/{identity}", retail_data),
        web.get("/api/retail/{identity}/sources/{source}", retail_source),
        web.post("/api/retail/{identity}/refresh", retail_refresh),
        web.get("/api/mail-files/{job}/{index}", mail_file),
        web.get("/api/music/{identity}", music_file),
        web.get("/api/archive/{identity}/{index}", archive_file),
        web.get("/api/pdf/{identity}", pdf_image),
        web.get("/api/pdf/{identity}/file", pdf_file),
        web.get("/api/presentation/{identity}", presentation_file),
        web.post("/internal/tool", internal_tool), web.get("/voice", microphone),
        web.get(GMAIL_SETUP, gmail_setup), web.post(GMAIL_SETUP, gmail_setup),
        web.get(GMAIL_SETUP + "/callback", gmail_callback),
        web.get(GITHUB_SETUP, github_setup), web.post(GITHUB_SETUP, github_setup),
    ])
    return app


def main():
    parser = argparse.ArgumentParser(description="VoicePi local agent and ME4 benchmark adapter")
    parser.add_argument("--port", type=int, default=int(os.getenv("VOICEPI_PORT", "8797")))
    parser.add_argument("--bench-port", type=int, default=int(os.getenv("VOICEPI_BENCH_PORT", "8000")))
    parser.add_argument("--data", type=Path, default=Path(os.getenv("VOICEPI_DATA", "data")))
    parser.add_argument("--bench-root", type=Path,
                        default=Path(os.getenv("CRB_DATA", "~/crb-data")).expanduser())
    args = parser.parse_args()
    service = VoicePi(args.data, semantic_verify=flag("VOICEPI_SEMANTIC_VERIFY", True),
                      vision=flag("VOICEPI_VISION", True))
    app = make_app(service, args.bench_root)
    ports = {args.port, args.bench_port} - {0}
    if not ports:
        parser.error("Enable at least one port")
    async def run():
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        try:
            for port in sorted(ports):
                await web.TCPSite(runner, "127.0.0.1", port).start()
            print("VoicePi ready on " + ", ".join(f"http://127.0.0.1:{port}" for port in sorted(ports)), flush=True)
            await asyncio.Event().wait()
        finally:
            await runner.cleanup()
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
