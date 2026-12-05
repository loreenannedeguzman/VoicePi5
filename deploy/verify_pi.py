"""Exercise a real VoicePi deployment with an authored, previously unseen reference ZIP."""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import io
import json
import subprocess
import tempfile
import time
import wave
import zipfile
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

from aiohttp import ClientSession, ClientTimeout

from voicepi.voice import speak

BASE = "http://127.0.0.1:8797"
QUESTION = "According to the field protocol and workbook, what is the eligible North Bay total and how much lower is it than the published PDF total? Use the calculator and cite the inputs."
PYTHON_TASK = """Use isolated Python to open the uploaded ZIP at /inputs/input and compute the eligible
North Bay total from readings.csv. Make a corrected.md artifact with the computed total and the
excluded reading. Refer to the Python receipt."""
VOICE_QUESTION = "What is the published total in the executive summary PDF?"


def zipped(items):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in items.items():
            archive.writestr(name, content)
    return output.getvalue()


def pdf(line):
    content = f"BT /F1 16 Tf 52 720 Td ({line}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        f"<< /Length {len(content)} >>\nstream\n".encode() + content + b"\nendstream",
    ]
    raw = bytearray(b"%PDF-1.4\n")
    offsets = []
    for index, item in enumerate(objects, 1):
        offsets.append(len(raw))
        raw.extend(f"{index} 0 obj\n".encode() + item + b"\nendobj\n")
    cross = len(raw)
    raw.extend(b"xref\n0 6\n0000000000 65535 f \n")
    for offset in offsets:
        raw.extend(f"{offset:010d} 00000 n \n".encode())
    raw.extend(f"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{cross}\n%%EOF\n".encode())
    return bytes(raw)


def fixture():
    protocol = zipped({
        "word/document.xml": "<document><body><p><r><t>The approved total is the sum of eligible North Bay device readings only. Exclude rows with Eligible set to No.</t></r></p></body></document>",
    })
    reading_rows = [
        ("Device", "Units", "Eligible"), ("North Bay A", 70, "Yes"),
        ("North Bay B", 60, "Yes"), ("North Bay C", 50, "No"),
    ]
    rows = []
    for number, row in enumerate(reading_rows, 1):
        cells = []
        for column, value in zip("ABC", row):
            ref = f"{column}{number}"
            if isinstance(value, int):
                cells.append(f'<c r="{ref}"><v>{value}</v></c>')
            else:
                cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{value}</t></is></c>')
        rows.append(f'<row r="{number}">' + "".join(cells) + "</row>")
    workbook = zipped({
        "xl/workbook.xml": '<workbook xmlns:r="urn:r"><sheets><sheet name="North Bay readings" r:id="r1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": '<Relationships><Relationship Id="r1" Target="worksheets/sheet1.xml"/></Relationships>',
        "xl/worksheets/sheet1.xml": "<worksheet><sheetData>" + "".join(rows) + "</sheetData></worksheet>",
    })
    files = {
        "executive-summary.pdf": pdf("North Bay executive summary: the published load total was 180 units."),
        "field-protocol.docx": protocol, "readings.xlsx": workbook,
        "readings.csv": "Device,Units,Eligible\nNorth Bay A,70,Yes\nNorth Bay B,60,Yes\nNorth Bay C,50,No\n",
        "audit.py": "# The legacy calculation adds every reading.\nreported = sum([70, 60, 50])\n",
        "notes.md": "# Field notes\nNight shifts were excluded by the data collection team.",
        "briefing.pptx": zipped({
            "ppt/slides/slide1.xml": "<sld><p><r><t>North Bay staff reviewed the readings on 19 May 2026.</t></r></p></sld>",
        }),
    }
    with tempfile.TemporaryDirectory() as directory:
        base = Path(directory) / "label"
        base.with_suffix(".pdf").write_bytes(pdf("Instrument label: calibrated torque 42 newton meters."))
        try:
            subprocess.run(["pdftoppm", "-scale-to", "2000", "-singlefile", "-png",
                            str(base.with_suffix(".pdf")), str(base)], check=True, timeout=10)
            files["instrument-label.png"] = base.with_suffix(".png").read_bytes()
        except (OSError, subprocess.SubprocessError):
            pass
    return zipped(files), len(files)


async def json_request(http, method, path, **keywords):
    async with http.request(method, BASE + path, **keywords) as response:
        result = await response.json()
        if response.status >= 400:
            raise RuntimeError(f"HTTP {response.status} for {path}: {result}")
        return result


async def settled(http, job, owner):
    deadline = time.monotonic() + 115
    headers = {"X-Conversation": owner}
    while time.monotonic() < deadline:
        state = await json_request(http, "GET", "/api/jobs/" + job, headers=headers)
        if state["stage"] in {"failed", "cancelled"}:
            raise RuntimeError(str(state))
        if state["stage"] == "completed":
            return state["result"], state["elapsed_ms"]
        await asyncio.sleep(.25)
    raise TimeoutError("VoicePi turn did not settle")


def summary(result, elapsed):
    return {"answer": result["answer"], "elapsed_ms": elapsed, "status": result["status"],
            "roles": [claim["role"] for claim in result["claims"]],
            "sources": [item["source"] for item in result["evidence"]],
            "artifacts": [item["name"] for item in result["artifacts"]]}


async def typed(http, prefs, question):
    job = await json_request(http, "POST", "/api/turn", json={**prefs, "question": question})
    return await settled(http, job["id"], prefs["conversation"])


async def voice(http, prefs):
    phrase = await speak(VOICE_QUESTION)
    with wave.open(io.BytesIO(phrase), "rb") as sound:
        assert sound.getnchannels() == 1 and sound.getsampwidth() == 2
        rate = sound.getframerate()
        audio = sound.readframes(sound.getnframes())
    async with http.ws_connect(BASE.replace("http", "ws") + "/voice") as ws:
        await ws.send_json({"type": "start", **prefs, "sample_rate": rate})
        ready = await ws.receive_json(timeout=20)
        assert ready["type"] == "ready", ready
        tick = time.monotonic()
        silence = b"\0" * (2 * rate)
        audio = audio + silence
        step = rate // 25 * 2
        for offset in range(0, len(audio), step):
            await ws.send_bytes(audio[offset:offset + step])
            await asyncio.sleep(.04)
        await ws.send_json({"type": "audio_end"})
        observed = ""
        job = ""
        while time.monotonic() - tick < 30:
            event = await ws.receive_json(timeout=20)
            if event["type"] == "error":
                raise RuntimeError(str(event))
            if event["type"] == "transcript":
                observed = event["text"]
            if event["type"] == "turn":
                job = event["id"]
                observed = event["text"] or observed
                break
        assert job, "Gemini Live did not dispatch a turn"
        result, elapsed = await settled(http, job, prefs["conversation"])
        async with http.get(BASE + "/api/jobs/" + job + "/speech",
                            headers={"X-Conversation": prefs["conversation"]}) as response:
            assert response.status == 200, await response.text()
            raw = await response.read()
        with wave.open(io.BytesIO(raw), "rb") as audio_result:
            seconds = audio_result.getnframes() / audio_result.getframerate()
        return {**summary(result, elapsed), "transcript": observed, "tts_seconds": round(seconds, 2),
                "tts_sha256": hashlib.sha256(raw).hexdigest()}


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("documents", "python", "voice", "visual", "github"))
    args = parser.parse_args()
    owner = str(uuid4())
    async with ClientSession(timeout=ClientTimeout(total=165)) as http:
        if args.mode == "github":
            value, elapsed = await typed(http, {"conversation": owner, "allow_web": True},
                "Read docs/ADAPTER.md in the public GitHub repository airimonda/me4-rag-bench "
                "at commit eef79dd7a35edd1df27b7f8884e28c5a8e9754fc. Which answer mode uses "
                "only the local HTML pages provided with each question?")
            print(json.dumps(summary(value, elapsed), ensure_ascii=False), flush=True)
            assert value["status"] == "answered" and "web" in value["answer"].lower(), value
            assert any("eef79dd7" in item.get("url", "") for item in value["evidence"]), value
            return
        raw, expected = fixture()
        loaded = await json_request(
            http, "POST", "/api/upload", data=raw,
            headers={"X-Filename": quote(f"north-bay-check-{args.mode}.zip")},
        )
        assert loaded["sources"] == expected, loaded
        prefs = {"conversation": owner, "collection": loaded["id"], "allow_python": args.mode == "python"}
        print(json.dumps({"intake": loaded}, ensure_ascii=False), flush=True)
        if args.mode == "voice":
            result = await voice(http, prefs)
            print(json.dumps(result, ensure_ascii=False), flush=True)
            assert "180" in result["answer"] and result["tts_seconds"] > 0
        elif args.mode == "documents":
            answer, elapsed = await typed(http, prefs, QUESTION)
            print(json.dumps(summary(answer, elapsed), ensure_ascii=False), flush=True)
            assert "130" in answer["answer"] and "50" in answer["answer"], answer
            assert any(source["source"].endswith("readings.xlsx") for source in answer["evidence"]), answer
            assert any(source["source"].endswith("executive-summary.pdf") for source in answer["evidence"]), answer
            assert any(claim["role"] == "computed" for claim in answer["claims"]), answer
            followup, elapsed = await typed(http, prefs, "Which workbook cells cover the excluded device?")
            print(json.dumps(summary(followup, elapsed), ensure_ascii=False), flush=True)
            assert "4" in followup["answer"] and followup["status"] == "answered", followup
        elif args.mode == "visual":
            question = ("Use the original visual inspection tool to examine instrument-label.png. "
                        "What number and unit are printed on the label?")
            result, elapsed = await typed(http, prefs, question)
            print(json.dumps(summary(result, elapsed), ensure_ascii=False), flush=True)
            assert "42" in result["answer"] and result["status"] == "answered", result
            assert any("inspection" in item.get("locator", "") for item in result["evidence"]), result
        else:
            result, elapsed = await typed(http, prefs, PYTHON_TASK)
            print(json.dumps(summary(result, elapsed), ensure_ascii=False), flush=True)
            assert result["artifacts"], result
            artifact = result["artifacts"][0]
            async with http.get(BASE + artifact["url"]) as response:
                assert response.status == 200
                downloaded = await response.read()
            assert hashlib.sha256(downloaded).hexdigest() == artifact["sha256"]
            assert b"130" in downloaded
            assert any(source["source"] == "VoicePi isolated Python" for source in result["evidence"]), result


if __name__ == "__main__":
    asyncio.run(main())
