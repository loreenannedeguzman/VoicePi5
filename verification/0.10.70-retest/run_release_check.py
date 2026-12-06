"""Exercise the deployed final build with unseen records and paired replays."""

import asyncio
import json
from pathlib import Path
import sys

base = Path(__file__).resolve().parent
sys.path.insert(0, str(base.parent / "0.10.69-retest"))
from run_final import alder_basin, docx, harbor_spur, pdf, run, terrace_yards, zipped


def dune_workshop():
    return zipped({
        "Supply roll.csv": "Site,Usable safety lamps\nMesa,13\n",
        "Other site count.docx": docx("Pike usable lamp count", "The Pike site has 91 usable safety lamps."),
        "Station timetable.md": "# Station timetable\n\n## Silt inspection\nThe posted inspection start for station Silt is 08:56 local time.\n",
        "Inspection durations.pdf": pdf(["Station procedures", "The normal inspection at Silt takes 29 minutes."]),
    })


if __name__ == "__main__":
    spec = json.loads((base / "cases.json").read_text(encoding="utf-8"))
    cohorts = (
        ("fresh", "Dune Workshop held-out records.zip", dune_workshop, spec["fresh"]),
        ("terrace", "Terrace Yards held-out records.zip", terrace_yards,
         json.loads((base.parent / "0.10.69-retest/cases.json").read_text(encoding="utf-8"))["fresh"]),
        ("harbor", "Harbor Spur unseen records.zip", harbor_spur,
         json.loads((base.parent / "0.10.68-retest/cases.json").read_text(encoding="utf-8"))["fresh"]),
        ("alder", "Alder Basin paired retest.zip", alder_basin,
         json.loads((base.parent / "0.10.66-evaluation/cases.json").read_text(encoding="utf-8"))["cases"]),
    )
    cases = [(label, item) for label, _, _, group in cohorts for item in group
             if label == "fresh" or item["id"] in spec["paired"]]
    archives = [(label, name, make()) for label, name, make, _ in cohorts]
    asyncio.run(run(Path(sys.argv[1]), spec["version"], cases, archives))
