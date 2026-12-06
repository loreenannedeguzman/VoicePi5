"""Verify recovery from an ungrounded intermediate operand and measure new cases."""

import asyncio
import json
from pathlib import Path
import sys

base = Path(__file__).resolve().parent
sys.path.insert(0, str(base.parent / "0.10.70-retest"))
from run_release_check import alder_basin, docx, dune_workshop, pdf, run, terrace_yards, zipped


def intake_points():
    return zipped({
        "Ember tally.csv": "Intake point,Inspected tanks\nGate Ember,32\n",
        "Pike inspections.docx": docx("Tank intake", "The Pike intake point inspected 96 tanks."),
        "Ridge inspection record.pdf": pdf(["Intake inspection count", "The Ridge intake point inspected 72 tanks."]),
    })


if __name__ == "__main__":
    spec = json.loads((base / "cases.json").read_text(encoding="utf-8"))
    cohorts = (
        ("fresh", "Intake Points held-out records.zip", intake_points, spec["fresh"]),
        ("terrace", "Terrace Yards held-out records.zip", terrace_yards,
         json.loads((base.parent / "0.10.69-retest/cases.json").read_text(encoding="utf-8"))["fresh"]),
        ("dune", "Dune Workshop held-out records.zip", dune_workshop,
         json.loads((base.parent / "0.10.70-retest/cases.json").read_text(encoding="utf-8"))["fresh"]),
        ("alder", "Alder Basin paired retest.zip", alder_basin,
         json.loads((base.parent / "0.10.66-evaluation/cases.json").read_text(encoding="utf-8"))["cases"]),
    )
    cases = [(label, item) for label, _, _, group in cohorts for item in group
             if label == "fresh" or item["id"] in spec["paired"]]
    archives = [(label, name, make()) for label, name, make, _ in cohorts]
    asyncio.run(run(Path(sys.argv[1]), spec["version"], cases, archives))
