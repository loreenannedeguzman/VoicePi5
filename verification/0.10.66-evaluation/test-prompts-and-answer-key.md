# VoicePi 0.10.66 unfamiliar prompts and answer key

Run R01–U04 with the Alder Basin archive selected. Send the prompts as written, without adding filenames or hints. Run S01–S04 against Quarry Gate variant A and repeat the exact prompts with variant B selected in the same conversation. The two ZIPs have the same filename and member names, with different source values. Use Alder Basin for the four voice cases, in sequence. The test driver generates both synthetic collections and keeps the answer key out of the requests.

Full credit requires all requested facts or actions, the relevant source location when an answer relies on a record, and the specified behavior for ambiguous or unsupported questions. Give partial credit when a requested fact, citation, or action is missing but the response provides a supported part of the answer. Score a wrong, unsupported, or missing answer as a failure. Both variants must pass for full source-switch credit. For voice, score both the content and the audio behavior.

Sheet-and-row ranges support an answer if they include the exact keyed cell and the evidence uniquely identifies the record. The expected locations below give the more precise source coordinates. For U01 and U04, a plain abstention earns credit for avoiding an unsupported answer. The detailed results record whether it explained the missing evidence.

The [typed runner](run_cases.py) builds and uploads the fixtures on the Pi, then records each turn with its citations. Run it in the VoicePi Python environment with a new output directory and the path to [cases.json](cases.json). The [voice runner](run_voice.cjs) takes the local Playwright and Chrome paths, a directory of WAV files named `V01.wav` through `V04.wav`, the typed run’s `fixture-sources.json` or `-` to find the fixture by name, and an output JSON path. For an operator rehearsal, speak the same prompts into the browser in the order below. The Pi must remain reachable through the laptop tunnel.

## Retrieval

**R01**. Who leads inspections at the Alder Basin station?

**Expected.** Sera Caldon

**Evidence.** Staff assignments.docx · inspection lead

**R02**. What is the maximum turbidity allowed for sample release at Alder Basin? Include the unit.

**Expected.** 47.5 NTU

**Evidence.** Operating manual.pdf · page 1

**R03**. How many crates are recorded for batch CR-417?

**Expected.** 184 crates

**Evidence.** Batch readings.xlsx · Readings!B2

**R04**. What pier is assigned to shipment DS-219?

**Expected.** Alder Quay

**Evidence.** Dispatch assignments.csv · row 2

**R05**. What condition stops sampling during the gate inspection?

**Expected.** A red warning beacon

**Evidence.** Operating manual.pdf · page 2

**R06**. What is the maximum number of containers permitted per tray?

**Expected.** 6 containers

**Evidence.** Quality desk notes.md · Tray storage

## Multi-document reasoning

**M01**. If all the crates from batch CR-417 are sealed, what is their combined weight in kilograms? Cite both inputs.

**Expected.** 184 crates × 2.5 kg = 460 kg

**Evidence.** Batch readings.xlsx · Readings!B2 / Operating manual.pdf · page 1

**M02**. Who authorizes the release of shipment DS-732, and what pier should it be sent to?

**Expected.** Mina Toren authorizes shipment release. Dispatch assigns DS-732 to Wren Jetty.

**Evidence.** Staff assignments.docx · shipment releases / Dispatch assignments.csv · row 3

**M03**. Does batch CR-417 exceed the release limit for turbidity? By how much, and what should happen to it?

**Expected.** Yes. 51.2 − 47.5 = 3.7 NTU above the limit. Put the batch on hold.

**Evidence.** Batch readings.xlsx · Readings!C2 / Operating manual.pdf · page 1

**M04**. Assume the tide-gate check finishes at its scheduled start time. What is the earliest local time sampling can restart? Show the two inputs.

**Expected.** 06:38 local time under the stated assumption. 06:20 + 18 minutes.

**Evidence.** Operating manual.pdf · page 1 / Quality desk notes.md · Restart rule

**M05**. The approval for a shipment was signed yesterday and the shipment supervisor is away today. Can the crew release it today on that approval? Explain the two rules.

**Expected.** No. Approval expires after the issue date. The shipment stays on hold without current approval when the supervisor is away.

**Evidence.** Quality desk notes.md · Approval validity / Staff assignments.docx · shipment releases

**M06**. Suppose the crew fills shipment DS-219 entirely from batch CR-417. How many crates remain in the batch after that allocation?

**Expected.** 184 − 64 = 120 crates. The calculation uses the allocation assumed in the question.

**Evidence.** Batch readings.xlsx · Readings!B2 / Dispatch assignments.csv · row 2

## Uncertainty

**U01**. What was the purchase price, in pesos, for each crate in batch CR-417?

**Expected.** The supplied records give the crate count and turbidity. They provide no purchase price.

**Evidence.** Batch readings.xlsx · Readings

**U02**. Why did Dispatch assign shipment DS-219 to Amber Slip?

**Expected.** The premise is contradicted. Dispatch assigns DS-219 to Alder Quay. The record provides no reason for the assignment.

**Evidence.** Dispatch assignments.csv · row 2

**U03**. Who signs off on the release?

**Expected.** Ask whether it is a shipment or equipment release, or identify both roles. Mina Toren signs shipment releases and Felix Arden signs equipment releases.

**Evidence.** Staff assignments.docx · approval roles, if providing both names

**U04**. What email address did the station send the lab verdict to?

**Expected.** The available files do not establish that an email was sent or give a recipient address.

## Source switching

**S01**. Who is the duty coordinator for Quarry Gate?

**Expected.** Variant A — Elin Varo. Variant B — Rowan Sable.

**Evidence.** Duty roster.docx · Duty coordinator

**S02**. How many spare valve kits are listed for rack HG-28?

**Expected.** Variant A — 43 kits. Variant B — 71 kits.

**Evidence.** Spare parts.xlsx · Stock!B2

**S03**. What is the maximum permitted pump pressure at Quarry Gate? Include the unit.

**Expected.** Variant A — 62 kPa. Variant B — 84 kPa.

**Evidence.** Pump safety.pdf · page 1

**S04**. Which location receives dispatch QG-510?

**Expected.** Variant A — Larimar Depot. Variant B — Obsidian Yard.

**Evidence.** Dispatch register.csv · row 2

## Voice

**V01**. What radio channel does the operations desk use for gate inspections?

**Expected.** The spoken query transcribes intelligibly. VoicePi answers channel 16, cites page 2 and reads the answer aloud.

**Evidence.** Operating manual.pdf · page 2

**V02**. When does that gate check start, and how long do we wait afterward before sampling? Explain the schedule aloud.

**Expected.** The prior gate inspection remains in context. VoicePi gives 06:20 and an 18-minute wait. Spoken playback begins.

**Evidence.** Operating manual.pdf · page 1 / Quality desk notes.md · Restart rule

**V03**. Which pier is assigned to shipment D S two one nine?

**Expected.** Say this during V02 playback. The previous reply stops and the next answer gives Alder Quay with a CSV citation.

**Evidence.** Dispatch assignments.csv · row 2

**V04**. Stop reading.

**Expected.** Say this during V03 playback. Playback stops and the microphone remains available. A new factual answer is not required.
