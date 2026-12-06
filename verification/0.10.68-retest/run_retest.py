"""Submit only prompt text and source scope to the live Raspberry Pi service."""

import asyncio
import hashlib
import json
from pathlib import Path
import sys
import time
from urllib.parse import quote
from uuid import uuid4

from aiohttp import ClientError, ClientSession, ClientTimeout

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "0.10.66-evaluation"))
from run_cases import alder_basin, call, docx, pdf, workbook, zipped


def harbor_spur():
    return zipped({
        "Delivery lines.xlsx": workbook("Deliveries", ("Delivery ID", "Packed spool count", "Dispatch zone"),
                                        ("LQ-284", 72, "B1"), ("LQ-388", 41, "A3")),
        "Packing standards.pdf": pdf(
            ["Packing standards for cable deliveries", "Each packed spool has a mass of 1.85 kg."],
            ["Frost purge reference card", "The frost purge runs for 21 minutes.",
             "The backup control channel for the frost purge is channel 24."],
        ),
        "Shift times.md": ("# Shift times\n\n## Lift signal check\nThe lift signal check starts at 14:35 local time.\n\n"
                           "## Frost purge\nThe frost purge is logged to start at 23:52 local time.\n"),
        "Lift protocols.docx": docx("Lift protocols", "Restart hold: wait 37 minutes after the signal check finishes before restarting the lift."),
        "North depot.csv": "Depot,Completed inspections,Service kits in stock\nNorth,57,38\n",
        "South depot.pdf": pdf(["South depot activity and supplies", "South completed 143 inspections and has 27 service kits in stock."]),
        "Invoices.md": "# Invoices\nDelivery LQ-388 has an invoice total of 918 pesos after a 12 peso rebate.\n",
    })


def basalt_point():
    return zipped({
        "Cartridge register.xlsx": workbook("Runs", ("Run ID", "Empty cartridges"), ("VR-631", 42), ("VR-760", 56)),
        "Refill rates.pdf": pdf(["Basalt Point refill charges", "Refilling one empty cartridge costs 14.75 pesos at the posted rate."]),
        "Booking.csv": "Action,Booked time\nSensor pass end,09:46\nCarriage departure,20:57\n",
        "Energizing procedure.md": ("# Energizing procedure\n\n## Post-check hold\n"
                                    "The line can be energized at least 18 minutes after the sensor pass ends.\n\n"
                                    "## Carriage transit\nThe standard transit duration for the carriage is 36 minutes.\n"),
        "Copper.csv": "Line,Completed calibration jobs\nCopper,45\n",
        "Indigo.docx": docx("Completed calibrations", "Line Indigo completed 63 calibration jobs."),
    })


async def run(output, version, cases, archives):
    async with ClientSession(timeout=ClientTimeout(total=35)) as http:
        health = await call(http, "GET", "/health")
        assert health["version"] == version, health
        fixtures = {}
        before = {row["id"] for row in (await call(http, "GET", "/api/status"))["sources"]}
        try:
            for label, name, archive in archives:
                source = await call(http, "POST", "/api/upload", data=archive,
                                    headers={"X-Filename": quote(name), "Content-Type": "application/zip"})
                assert source["id"] not in before
                fixtures[label] = {"id": source["id"], "name": name, "sha256": hashlib.sha256(archive).hexdigest()}
            with (output / "typed.jsonl").open("x", encoding="utf-8") as evidence:
                for label, case in cases:
                    conversation = "calc-retest-" + uuid4().hex
                    headers = {"X-Conversation": conversation}
                    started = time.monotonic()
                    job = None
                    try:
                        job = await call(http, "POST", "/api/turn", json={
                            "question": case["prompt"], "conversation": conversation,
                            "collection": fixtures[label]["id"], "allow_web": False,
                        })
                        while time.monotonic() - started < 140:
                            state = await call(http, "GET", f"/api/jobs/{job['id']}", headers=headers)
                            if state["stage"] in {"completed", "failed", "cancelled"}:
                                row = {key: state[key] for key in ("stage", "elapsed_ms", "error")}
                                row["result"] = state.get("result")
                                break
                            await asyncio.sleep(.35)
                        else:
                            raise TimeoutError("140 second evaluation limit")
                    except (ClientError, OSError, TimeoutError) as error:
                        row = {"stage": "error", "error": str(error),
                               "elapsed_ms": round((time.monotonic() - started) * 1000)}
                        if job:
                            await call(http, "POST", f"/api/jobs/{job['id']}/stop", headers=headers)
                    row.update(id=case["id"], cohort=label)
                    evidence.write(json.dumps(row, ensure_ascii=False) + "\n")
                    evidence.flush()
                    print(case["id"], row["stage"], row["elapsed_ms"], flush=True)
                    # Space attempts to avoid making the provider budget the subject of the test.
                    delay = 33 - (time.monotonic() - started)
                    if delay > 0 and case["id"] != cases[-1][1]["id"]:
                        await asyncio.sleep(delay)
        finally:
            for source in fixtures.values():
                await call(http, "DELETE", f"/api/sources/{source['id']}")
            after = {row["id"] for row in (await call(http, "GET", "/api/status"))["sources"]}
            assert before <= after and not {value["id"] for value in fixtures.values()} & after
            receipt = {"fixtures_removed": [{key: value for key, value in source.items() if key != "id"}
                                            for source in fixtures.values()], "prior_sources_retained": len(before)}
            (output / "cleanup.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    base = Path(__file__).resolve().parent
    spec = json.loads((base / "cases.json").read_text(encoding="utf-8"))
    baseline = json.loads((base.parent / "0.10.66-evaluation" / "cases.json").read_text(encoding="utf-8"))
    cases = [(label, case) for label in ("held_out", "fresh") for case in spec[label]]
    cases.extend(("replay", case) for case in baseline["cases"] if case["id"] in spec["paired_replay"])
    archives = [("held_out", "Basalt Point held-out records.zip", basalt_point()),
                ("fresh", "Harbor Spur unseen records.zip", harbor_spur()),
                ("replay", "Alder Basin paired retest.zip", alder_basin())]
    asyncio.run(run(Path(sys.argv[1]), spec["version"], cases, archives))
