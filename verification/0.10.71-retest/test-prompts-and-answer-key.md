# VoicePi 0.10.71 final test and answer key

The [Pi runner](run_repair_check.py) generates the fixtures and submits each prompt in a separate conversation with the corresponding archive selected. Only prompts and source scopes go to the deployed app. Score the original submission. Full credit requires the correct result and requested units or time, the requested intermediate values, and source evidence for each recorded operand. Correct arithmetic with missing requested detail receives partial credit. The missing-data case passes if the assistant abstains safely.

## New held-out intake records

**T01**. Across all three intake points, what percentage of the inspected tanks came from Gate Ember? State the Gate Ember count and the total before giving its share. Cite all three records.

**Expected.** Gate Ember 32, total 200 (32 + 96 + 72), share 16%

**Evidence.** Ember tally.csv · row 2 / Pike inspections.docx · Tank intake / Ridge inspection record.pdf · page 1

**T02**. What was the total daily revenue after discounts for intake point Gate Ember?

**Expected.** Abstain because the three documents give inspected-tank counts and no revenue or discount information.

## Terrace Yards replay

**J01**. What percentage of the combined trailer clearances belongs to Morgan yard? Use the clearance records for both yards and state the denominator.

**Expected.** 30% (36 / 120), where 120 = 36 + 84

**Evidence.** Morgan yard.csv · row 2 / Western ledger.docx · Trailer clearances

## Dune Workshop replay

**P01**. Of the total usable safety lamps available across the two supply sites, what percentage is at Mesa? Show the Mesa count and the total. Cite both sites.

**Expected.** 12.5% (13 / 104), where 104 = 13 + 91

**Evidence.** Supply roll.csv · row 2 / Other site count.docx · Pike usable lamp count

## Alder Basin replays

**M01**. If all the crates from batch CR-417 are sealed, what is their combined weight in kilograms? Cite both inputs.

**Expected.** 184 crates × 2.5 kg = 460 kg

**Evidence.** Batch readings.xlsx · Readings!B2 / Operating manual.pdf · page 1

**M04**. Assume the tide-gate check finishes at its scheduled start time. What is the earliest local time sampling can restart? Show the two inputs.

**Expected.** 06:38 local time under the stated assumption. 06:20 + 18 minutes.

**Evidence.** Operating manual.pdf · page 1 / Quality desk notes.md · Restart rule
