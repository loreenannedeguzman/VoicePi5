"""Run the 20 typed cases against the Pi. The browser runner uses the same fixture."""

import asyncio
import hashlib
from io import BytesIO
import json
from pathlib import Path
import sys
import time
from urllib.parse import quote
from uuid import uuid4
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile

from aiohttp import ClientSession, ClientTimeout
from reportlab.pdfgen.canvas import Canvas


BASE = "http://127.0.0.1:8797"


def zipped(files):
    result = BytesIO()
    with ZipFile(result, "w", ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return result.getvalue()


def pdf(*pages):
    result = BytesIO()
    document = Canvas(result, invariant=1)
    for lines in pages:
        text = document.beginText(40, 770)
        for line in lines:
            text.textLine(line)
        document.drawText(text)
        document.showPage()
    document.save()
    return result.getvalue()


def docx(*paragraphs):
    content = "".join(f"<w:p><w:r><w:t>{escape(p)}</w:t></w:r></w:p>" for p in paragraphs)
    return zipped({"word/document.xml": '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                   f"<w:body>{content}</w:body></w:document>"})


def workbook(sheet, *rows):
    records = []
    for number, row in enumerate(rows, 1):
        cells = []
        for column, value in zip("ABCDEFG", row):
            ref = f"{column}{number}"
            if isinstance(value, str):
                cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{escape(value)}</t></is></c>')
            else:
                cells.append(f'<c r="{ref}"><v>{value}</v></c>')
        records.append(f'<row r="{number}">' + "".join(cells) + "</row>")
    return zipped({
        "xl/workbook.xml": f'<workbook xmlns:r="urn:r"><sheets><sheet name="{sheet}" r:id="r1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": '<Relationships><Relationship Id="r1" Target="worksheets/sheet1.xml"/></Relationships>',
        "xl/worksheets/sheet1.xml": "<worksheet><sheetData>" + "".join(records) + "</sheetData></worksheet>",
    })


def alder_basin():
    return zipped({
        "Operating manual.pdf": pdf(
            [
                "Alder Basin operating manual",
                "The maximum turbidity for sample release at Alder Basin is 47.5 NTU.",
                "If a sample exceeds the turbidity limit, put the batch on hold.",
                "For shipment weight calculations, use 2.5 kilograms per sealed crate.",
                "The scheduled tide-gate check starts at 06:20 local time.",
            ],
            [
                "Gate inspections",
                "The operations desk uses radio channel 16 for gate inspections.",
                "A red warning beacon stops sampling during the gate inspection.",
            ],
        ),
        "Staff assignments.docx": docx(
            "Alder Basin staff assignments",
            "Sera Caldon leads inspections at the Alder Basin station.",
            "Mina Toren authorizes shipment releases. Felix Arden authorizes equipment releases.",
            "A shipment without current approval stays on hold when the shipment supervisor is away.",
        ),
        "Batch readings.xlsx": workbook(
            "Readings", ("Batch ID", "Crate count", "Turbidity NTU"),
            ("CR-417", 184, 51.2), ("CR-892", 96, 39.4),
        ),
        "Dispatch assignments.csv": (
            "Shipment ID,Assigned pier,Allocated crates,Release approval\n"
            "DS-219,Alder Quay,64,Pending\nDS-732,Wren Jetty,88,Approved\n"
        ),
        "Quality desk notes.md": (
            "# Quality desk notes\n\n## Restart rule\n"
            "Wait at least 18 minutes after the tide-gate check ends before restarting sampling.\n\n"
            "## Tray storage\nWe allow no more than 6 containers per tray.\n\n"
            "## Approval validity\nA supervisor's written approval is valid only on the date it is issued.\n"
        ),
    })


def quarry_gate(coordinator, kits, pressure, destination):
    return zipped({
        "Duty roster.docx": docx("Quarry Gate duty roster", f"Duty coordinator: {coordinator}"),
        "Spare parts.xlsx": workbook("Stock", ("Rack ID", "Spare valve kits"), ("HG-28", kits)),
        "Pump safety.pdf": pdf(["Quarry Gate pump safety",
                                f"The maximum permitted pump pressure at Quarry Gate is {pressure} kPa."]),
        "Dispatch register.csv": f"Dispatch ID,Receiving location\nQG-510,{destination}\n",
    })


async def call(http, method, path, **kwargs):
    async with http.request(method, BASE + path, **kwargs) as response:
        if response.status == 204:
            return None
        response.raise_for_status()
        return await response.json()


async def run(root, case_path):
    spec = json.loads(case_path.read_text(encoding="utf-8"))
    async with ClientSession(timeout=ClientTimeout(total=12)) as http:
        health = await call(http, "GET", "/health")
        if health.get("version") != spec["version"]:
            raise RuntimeError(f"Unexpected version {health}")
        archive = {
            "alder": ("Alder Basin field records.zip", alder_basin()),
            "A": ("Quarry Gate records.zip", quarry_gate("Elin Varo", 43, 62, "Larimar Depot")),
            "B": ("Quarry Gate records.zip", quarry_gate("Rowan Sable", 71, 84, "Obsidian Yard")),
        }
        sources = {}
        for label, (name, raw) in archive.items():
            data = await call(http, "POST", "/api/upload", data=raw,
                              headers={"X-Filename": quote(name), "Content-Type": "application/zip"})
            sources[label] = {"name": name, "id": data["id"], "sha256": hashlib.sha256(raw).hexdigest()}
        (root / "fixture-sources.json").write_text(json.dumps(sources, indent=2), encoding="utf-8")
        owner = "evaluation-switch-" + uuid4().hex
        ordinary = [case for case in spec["cases"] if case["id"].startswith(("R", "M", "U"))]
        switch = [case for case in spec["cases"] if case["id"].startswith("S")]
        schedule = [(case, "alder", "evaluation-" + uuid4().hex) for case in ordinary]
        schedule += [(case, label, owner) for label in ("A", "B") for case in switch]
        with (root / "typed.jsonl").open("x", encoding="utf-8") as output:
            for case, label, conversation in schedule:
                start = time.monotonic()
                try:
                    job = await call(http, "POST", "/api/turn", json={
                        "question": case["prompt"], "conversation": conversation,
                        "collection": sources[label]["id"], "allow_web": False,
                    })
                    while True:
                        status = await call(http, "GET", f"/api/jobs/{job['id']}",
                                            headers={"X-Conversation": conversation})
                        if status["stage"] in {"completed", "failed", "cancelled"}:
                            break
                        if time.monotonic() - start > 120:
                            await call(http, "POST", f"/api/jobs/{job['id']}/stop",
                                       headers={"X-Conversation": conversation})
                            raise TimeoutError("120 second evaluation limit")
                        await asyncio.sleep(.2)
                    result = status.get("result") or {}
                    row = {"stage": status["stage"], "status": result.get("status"),
                           "answer": result.get("answer"), "evidence": result.get("evidence", []),
                           "elapsed_ms": status.get("elapsed_ms"), "error": status.get("error")}
                except (TimeoutError, OSError, ValueError) as exc:
                    row = {"stage": "error", "error": str(exc), "elapsed_ms": round((time.monotonic() - start) * 1000)}
                row.update(case=case["id"], variant=label, fixture_sha256=sources[label]["sha256"])
                output.write(json.dumps(row, ensure_ascii=False) + "\n")
                output.flush()
                print(case["id"], label, row["stage"], row.get("elapsed_ms"), flush=True)


if __name__ == "__main__":
    asyncio.run(run(Path(sys.argv[1]), Path(sys.argv[2])))
