"""Send local files and a question to the running VoicePi service."""
from __future__ import annotations

import argparse
import io
import json
import sys
import time
import uuid
import zipfile
from contextlib import closing, suppress
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from urllib.parse import quote

from .extract import MAX_FILE, MAX_FILES, InputError, checked_read


def upload_body(paths: list[Path]):
    if len(paths) == 1:
        path, = paths
        return path.name, checked_read(path)
    if len(paths) > MAX_FILES or len({path.name.casefold() for path in paths}) != len(paths):
        raise InputError("Attach files with distinct names within the archive entry limit.")
    if any(path.suffix.lower() == ".zip" for path in paths):
        raise InputError("Attach a ZIP on its own, or attach its individual files.")
    buffer = io.BytesIO()
    remaining = MAX_FILE
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in paths:
            raw = checked_read(path, remaining)
            remaining -= len(raw)
            archive.writestr(path.name, raw)
    if buffer.tell() > MAX_FILE:
        raise InputError("The combined upload exceeds 48 MiB.")
    return "Attachments.zip", buffer.getvalue()


def request(port, method, route, conversation, *, data=None, filename=None):
    headers = {"X-Conversation": conversation}
    if filename is not None:
        headers.update({"X-Filename": quote(filename, safe=""), "Content-Type": "application/octet-stream"})
    elif data is not None:
        data = json.dumps(data, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    with closing(HTTPConnection("127.0.0.1", port, timeout=90)) as connection:
        connection.request(method, route, body=data, headers=headers)
        response = connection.getresponse()
        body = response.read()
        if not 200 <= response.status < 300:
            message = f"VoicePi returned HTTP {response.status}."
            with suppress(ValueError, AttributeError):
                message = json.loads(body).get("error") or message
            raise InputError(message)
    return json.loads(body)


def ask(port, question, paths, collection, conversation):
    uploaded = None
    if paths:
        name, raw = upload_body(paths)
        uploaded = request(port, "POST", "/api/upload", conversation, data=raw, filename=name)
        collection = uploaded["id"]
    job = request(port, "POST", "/api/turn", conversation, data={
        "question": question, "collection": collection, "conversation": conversation, "allow_mail": False,
    })["id"]
    route = f"/api/jobs/{job}"
    deadline = time.monotonic() + 150
    try:
        while time.monotonic() < deadline:
            turn = request(port, "GET", route, conversation)
            if turn["stage"] == "completed":
                return {"collection": collection, "conversation": conversation,
                        "upload": uploaded, "elapsed_ms": turn["elapsed_ms"], **turn["result"]}
            if turn["stage"] in {"failed", "cancelled"}:
                raise InputError(turn.get("error") or f"The request was {turn['stage']}.")
            time.sleep(.4)
        raise TimeoutError("Timed out waiting for VoicePi.")
    except (KeyboardInterrupt, TimeoutError):
        with suppress(OSError, HTTPException, ValueError):
            request(port, "POST", route + "/stop", conversation, data={})
        raise


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--file", action="append", type=Path, help="Attach a local file. Repeat to attach more.")
    source.add_argument("--collection", help="Use the collection ID from an earlier attachment.")
    parser.add_argument("--port", type=int, default=8797, help="Loopback VoicePi port. Use 18797 on the laptop tunnel.")
    parser.add_argument("--conversation", default="", help="Reuse a conversation ID to continue an earlier turn.")
    parser.add_argument("--json", action="store_true", help="Emit the answer, citations and IDs as JSON.")
    parser.add_argument("question", help="Question for VoicePi.")
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    try:
        answer = ask(args.port, args.question, args.file, args.collection, args.conversation or uuid.uuid4().hex)
    except KeyboardInterrupt:
        print("Request interrupted.", file=sys.stderr)
        return 130
    except (OSError, HTTPException, ValueError) as exc:
        print(f"VoicePi: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(answer, ensure_ascii=True))
    else:
        print(answer["answer"])
        for item in answer["evidence"]:
            print(f"  {item['source']} · {item['locator']}")
        print(f"Collection {answer['collection']} · Conversation {answer['conversation']}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
