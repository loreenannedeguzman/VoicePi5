"""Recheck the previous failures and a separate held-out collection on the Pi."""

import asyncio
import json
from pathlib import Path
import sys

base = Path(__file__).resolve().parent
sys.path.insert(0, str(base.parent / "0.10.68-retest"))
from run_retest import alder_basin, docx, harbor_spur, pdf, run, workbook, zipped


def terrace_yards():
    return zipped({
        "Morgan yard.csv": "Yard,Trailer clearances\nMorgan,36\n",
        "Western ledger.docx": docx("Trailer clearances", "The western yard cleared 84 trailers."),
        "Shift log.md": "# Shift log\n\n## Maintenance lock\nThe maintenance lock is logged to engage at 23:41 local time.\n",
        "Duration manual.pdf": pdf(["Terrace Yards operating limits", "The maintenance lock's standard cycle lasts 42 minutes.",
                                    "The standard volume of each filled bottle is 1.125 liters."]),
        "Pallet register.xlsx": workbook("Pallets", ("Pallet ID", "Bottle count"), ("ET-912", 64), ("ET-984", 35)),
        "Billing.csv": "Pallet ID,Invoice total PHP,Discount PHP\nET-984,620,45\n",
    })


if __name__ == "__main__":
    spec = json.loads((base / "cases.json").read_text(encoding="utf-8"))
    harbor = json.loads((base.parent / "0.10.68-retest/cases.json").read_text(encoding="utf-8"))["fresh"]
    alder = json.loads((base.parent / "0.10.66-evaluation/cases.json").read_text(encoding="utf-8"))["cases"]
    cases = [("fresh", item) for item in spec["fresh"]]
    cases.extend((label, item) for label, group in (("harbor", harbor), ("alder", alder))
                 for item in group if item["id"] in spec["paired"])
    archives = [("fresh", "Terrace Yards held-out records.zip", terrace_yards()),
                ("harbor", "Harbor Spur unseen records.zip", harbor_spur()),
                ("alder", "Alder Basin paired retest.zip", alder_basin())]
    asyncio.run(run(Path(sys.argv[1]), spec["version"], cases, archives))
