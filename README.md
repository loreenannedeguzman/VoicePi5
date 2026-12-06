# VoicePi5 — Full-duplex voice AI agent

## Product overview, technical specifications, capabilities and performance

- **Prepared for** Loreen Anne P. de Guzman.
- **Document status** Preliminary product report updated 6 December 2026.
- **Deployed build** VoicePi5 0.10.72, source bundle `2635c1018bb47334`. [Release package](releases/VoicePi5-0.10.72.zip) · [Deployment record](verification/voicepi5-0.10.72-deployment.json)
- **Frozen release** VoicePi5 0.10.61, source bundle `235f88a1dc95bb1d`.
- **Project repository** [VoicePi5 on GitHub](https://github.com/loreenannedeguzman/VoicePi5).

The verified installation runs on a Raspberry Pi 5 Model B Rev 1.1. The frozen archive contains 70 files that matched the deployment byte for byte. Its SHA-256 is `235f88a1dc95bb1df7d84b05ce5b530e000b0e05b9aa54d670c4b134990ad207`. [Frozen package](releases/VoicePi5-0.10.61.zip) · [Release manifest](verification/voicepi5-0.10.61-release.json)

## 1. Executive overview

VoicePi5 is a Raspberry Pi 5 assistant that accepts spoken and typed requests in the same conversation. It can locate documents on the Pi, retrieve passages, consult authorized public or connected sources, and produce files or interactive dashboards. It can read a response aloud while the microphone remains available for an interruption or a new request.

The Pi hosts the web service, retrieval indexes, application data and Hermes task gateway. Gemini provides live transcription and task inference for the configured Hermes gateway. Automatic playback can synthesize the verified reply locally, and **Read aloud** keeps the hosted voice available. The owner rehearsal used the laptop microphone and speakers through the browser. [Open VoicePi5](http://127.0.0.1:18797/) · [Deployment guide](DEPLOYMENT_GUIDE.md)

| At a glance | Frozen release |
| --- | --- |
| Hardware | Raspberry Pi 5 Model B Rev 1.1 |
| Interface | Sources panel, text composer, microphone, Activity and evidence |
| Local retrieval | SQLite FTS5 BM25 with optional Nomic semantic retrieval |
| Task execution | Hermes gateway, scoped VoicePi tools and checked results |
| Demonstrated workflows | Local curriculum analysis, retail dashboards and an arXiv-backed syllabus committed to a private GitHub repository |

## 2. Product features and capabilities

| Capability | Observed or documented behavior |
| --- | --- |
| Voice and text | Both routes share conversation state. A new spoken request can interrupt narration and redirect the conversation. |
| Evidence-backed retrieval | Named files and ZIP members can be queried with page, section or worksheet-cell citations. A user can request BM25 for one turn. |
| Local source discovery | VoicePi located the six ME4 files directly on the Pi with Sources empty. Sources also supports adding, selecting and removing uploads. |
| Research continuity | Public lookups can follow a chosen source through download, summary, comparison or artifact creation. Forecasts identify their provider. |
| Data analysis | The retail workflow compares workbook schemas and supported matches, separates uncertain records and identifies external price evidence. The expansion workflow exposes editable hypothetical assumptions. |
| Artifact delivery | Supported tasks can produce PDF, PowerPoint, HTML, CSV or downloadable research material. The AI 203 workflow preserved the generated PDF through GitHub commit and read-back. |
| Account integrations | Gmail and GitHub use separately configured account access. Publication results include the destination and the verified file when available. |
| Language handling | The owner trial demonstrated a Spanish repeat request after an English answer. Multilingual recognition and voice quality are pending formal assessment. |

## 3. Technical specifications

| Layer | Verified installation or configured component |
| --- | --- |
| Board | Raspberry Pi 5 Model B Rev 1.1, ARM64 |
| VoicePi runtime | CPython 3.13, aiohttp service on Pi loopback port 8797 |
| Speech recognition | Gemini Live `gemini-3.8-live` |
| Task reasoning | Hermes gateway on Pi loopback port 8647 with `gemini-3.5-flash-lite` configured |
| Speech synthesis | `gemini-3.8-flash-lite-tts`, Aoede |
| Local storage and index | Files, conversation receipts and SQLite FTS5 on the Pi |
| Semantic option | Nomic `nomic-embed-text:v1.5` through the local embedding service on port 11437 |
| Document tooling | pypdf, OCR through the configured Tesseract path, ReportLab PDFs and python-pptx |
| Browser access | Pi loopback `127.0.0.1:8797` or laptop loopback `127.0.0.1:18797` through SSH |

The dependency versions shipped with the package are listed in [requirements.txt](requirements.txt). The installation layout, service roles and credentials are described in the [deployment guide](DEPLOYMENT_GUIDE.md).

## 4. System architecture and technical workings

```mermaid
flowchart LR
    Mic["Browser microphone"] --> Live["Gemini Live transcription"]
    Text["Browser text input"] --> Turn["Pi conversation and turn state"]
    Live --> Turn
    Turn --> Plan["Hermes task gateway"]
    Plan --> Tools["Scoped VoicePi tools"]
    Tools --> Local["Local folder, ZIP and document indexes"]
    Tools --> External["Authorized public and account sources"]
    Local --> Checked["Evidence and artifact verification"]
    External --> Checked
    Checked --> Reply["Browser answer, files and source links"]
    Reply --> TTS["Gemini speech synthesis"]
    TTS --> Speaker["Browser speaker"]
    Mic -. "spoken interruption" .-> Reply
```

VoicePi resolves the turn’s source and tool permissions, then runs a supported local workflow or calls the task gateway. BM25 can retrieve passages without semantic ranking when requested. For tasks that combine retrieval and external actions, it records the artifacts and checks the operation-specific result. A GitHub file is verified against the bytes retrieved from its commit. [Architecture and workflow diagrams](architecture.md)

## 5. Performance and benchmark results

### Baseline evaluation on 0.10.66

The 6 December 2026 baseline ran on the Raspberry Pi 5 with VoicePi **0.10.66**, bundle `b82566b02d4c356f`. The demonstrations in Section 6 cover the frozen **0.10.61** release.

Of **24 unfamiliar cases**, **20 passed**, **2 received partial credit**, and **2 failed**. Both failures were calculations supported by the source documents. All four same-name archive switches returned the values from the newly selected archive. The 24 typed submissions, including both archive variants, took **43.2 s median** and **61.2 s p95** from job acceptance to completion. [Case results and citations](verification/0.10.66-evaluation/results.json)

The deployed retrieval adapter processed all **318** questions in the ViDoRe V3 HR pack across **1,110** pages. With zero semantic vectors indexed, it ran in keyword fallback and scored **51.10 nDCG@10** and **56.30 Recall@10** on a 0–100 scale. Adapter latency was **86 ms median** and **122 ms p95**, with zero retrieval errors. Initial indexing took **9.85 s**. These figures measure page ranking. The benchmark did not call an answer generator or a hosted judge. [Pinned benchmark and scoring code](https://github.com/airimonda/me4-rag-bench/tree/eef79dd7a35edd1df27b7f8884e28c5a8e9754fc)

All four browser voice checks passed with prerecorded speech delivered through a synthetic microphone. Speech cut off the previous reply in **411 ms**, and “Stop reading” paused the next reply in **548 ms** while the microphone stayed active. The three spoken answers began playback **32.8–58.8 s** after input began, including transcription, answering and synthesis. This setup measures the live browser and provider path. Physical microphones, speakers and room acoustics were outside this run.

### Retrieval after restoring embeddings

The Pi’s dedicated `nomic-embed-text:v1.5` endpoint now runs as a user service on loopback port `11437`. The 0.10.68 cold-index run embedded all **1,099 text passages** and ranked the same **318 ViDoRe HR queries** across the **1,110-page** pack. Scores are on a 0–100 scale. [Pinned benchmark and scoring code](https://github.com/airimonda/me4-rag-bench/tree/eef79dd7a35edd1df27b7f8884e28c5a8e9754fc)

| ViDoRe HR run | nDCG@10 | Recall@10 | Median retrieval | p95 retrieval | Ingest |
| --- | ---: | ---: | ---: | ---: | ---: |
| 0.10.66 deployed keyword fallback | 51.10 | 56.30 | 86 ms | 122 ms | 9.85 s |
| 0.10.68 BM25 comparison on the rebuilt index | 51.27 | 56.39 | — | — | — |
| 0.10.68 deployed hybrid, fresh index | 51.37 | 58.24 | 187 ms | 243 ms | 788.73 s |
| 0.10.71 deployed hybrid, existing index | 51.37 | 58.24 | 188 ms | 247 ms | Reused |

With embeddings restored, Recall@10 rose **1.94 points** against the original deployment and **1.85 points** against BM25 on the rebuilt index. nDCG@10 rose **0.27 points** against the original deployment. The cold hybrid run took **14 min 39 s** including indexing and scoring, and recorded zero retrieval errors or throttle flags. The typed retest overlapped part of hybrid ingestion. All retrieval-only measurements ran locally on the Pi.

The deployed 0.10.71 adapter reranked all 318 queries over the existing hybrid index in **62 s** and reproduced both scores with zero errors. [Benchmark measurements and receipts](verification/0.10.71-retest/results.json)

### Multi-document calculation retest on 0.10.71

VoicePi binds each operand to a quoted record or an explicit assumption in the question. It executes the formula, cites the inputs and the calculator receipt, and retries a rejected plan with the original evidence. The deployed Pi passed **110 unit tests**. [Deployment record](verification/voicepi5-0.10.71-deployment.json)

| Original failed question | 0.10.66 baseline | 0.10.71 paired replay |
| --- | --- | --- |
| Combined weight of the sealed crates | No verified result | **460 kg**, from 184 crates at 2.5 kg each |
| Earliest sampling restart under the stated assumption | No verified result | **06:38**, from 06:20 plus an 18-minute hold |

The final retest earned **5 full passes and 1 partial pass** across six cases. One new case joined three intake records to give **32 of 200, or 16%**. Another correctly abstained on missing revenue data. A previously rejected percentage calculation returned **36 of 120, or 30%**. The partial answer gave **12.5%** and both site counts but omitted the explicitly requested combined total of **104**. [Prompts and answer key](verification/0.10.71-retest/test-prompts-and-answer-key.md) · [Per-case answers and citations](verification/0.10.71-retest/results.json)

### Voice playback latency on 0.10.72

Two matched browser sessions per build used the same prerecorded English prompts and synthetic microphone. The table covers six spoken answers per build. The speech endpoint measurement begins after the user’s answer has passed verification and the browser requests audio. [Timing and citation evidence](verification/0.10.72-voice-latency/results.json)

| Median elapsed time | 0.10.71 hosted playback | 0.10.72 local-first playback |
| --- | ---: | ---: |
| Speech request to audio response | 4.20 s | 0.36 s |
| Input start to browser playback | 25.09 s | 17.02 s |

All six 0.10.72 answers retained the expected facts and citations. A new question interrupted playback in both sessions, and “Stop reading” left the microphone listening. One turn still took **40.25 s** to reach playback after waiting for provider capacity. These runs cover the browser audio path with a virtual input and provide a measured sample of end-to-end latency.

## 6. Actual demonstrations

| Demonstration | Verified result |
| --- | --- |
| Microphone and local curriculum | VoicePi found the local files, returned 152 units and 51 courses, delivered a spoken walkthrough and accepted a new Dubai time request. The conversation subsequently returned to the curriculum and cited AI 303 as the prerequisite for AI 306. |
| Inventory dashboard | The two simulated workbooks yielded 1,116 matched pairs and 718 unmatched or uncertain rows. Three pairs were checked against workbook cells. Browser refresh advanced the saved market-check time. |
| Expansion dashboard | The follow-up reused the workbook comparison, used 88 fictional branch profiles and recalculated monthly payroll from ₱249,600 to ₱499,200 when the scenario inputs changed. |
| arXiv to private GitHub | The three-page AI 203 syllabus contained four arXiv reading labs. The follow-up located the CNN assignment on page 2. The original PDF bytes matched the commit-pinned copy in the private rehearsal repository. |

[Final rehearsal record](verification/voicepi5-0.10.61-release.json) · [Detailed engineering sign-off](engineering.md#5-december-2026-live-release-sign-off)

## 7. Limitations and constraints

- Cloud transcription, synthesis, reasoning and external lookups depend on the configured providers and network connection.
- Public market references are a sample. Exact matches require compatible product specifications and packaging. The supplied retail and university records are fictional.
- The recorded branch and workbook data support assortment and scenario analysis. Inventory assignment to a particular branch or distribution centre requires a matching source identifier.
- Published artifacts require connected account access. The browser on the laptop requires the authenticated SSH tunnel.
- Verification covers the installed Pi and the owner rehearsal. Fresh-machine provisioning and cold-boot recovery remain separate checks. ViDoRe HR measures retrieval on one English-language corpus. Hybrid retrieval incurred higher latency and indexing time on this Pi.

## 8. Deployment and operation overview

For the existing Pi, open the release link, choose Sources or name a local folder, and use the microphone or text box. The browser presents evidence and downloadable artifacts. Say “Goodbye” to stop a voice conversation.

For a fresh setup, verify the release checksum, provision the web service, Hermes gateway and optional embedding service, then check the local health endpoint. Keep provider settings and account tokens outside the project archive. [Deployment and recovery guide](DEPLOYMENT_GUIDE.md) · [Open VoicePi5](http://127.0.0.1:18797/)

## 9. Engineering quality and reproducibility

The release manifest records the hardware, active source directory, archive digest and all 70 archived file hashes. The Pi archive is retained in a versioned, read-only directory. The deployment check also compared the 65 entries in the active source manifest. The project source and tests allow an operator to repeat software checks with a provisioned local environment. [Frozen package](releases/VoicePi5-0.10.61.zip) · [Manifest](verification/voicepi5-0.10.61-release.json) · [Build receipts](verification/pi-build-receipts.json)

## 10. Future development

Further release candidates can expand fresh-host and cold-boot verification, compare active retrieval configurations, and document acoustic interruption behavior under different conditions.

## 11. Conclusion

VoicePi5 0.10.61 combines local document retrieval with interruptible voice interaction and task execution on a Raspberry Pi 5. The frozen build completed the owner’s release rehearsal for conversation continuity, the two retail dashboards and verified private publication. The archive and deployed source identities are recorded for handover.

The 0.10.66 baseline demonstrated retrieval across five file formats and evidence that followed changes to the selected archive. It also exposed missed multi-document calculations, incomplete handling of ambiguity, and long waits for spoken answers. The installed 0.10.71 build passed both original calculation replays and reproduced the restored hybrid retrieval scores on the same corpus.

## 12. References and supporting resources

1. [Frozen VoicePi5 manifest](verification/voicepi5-0.10.61-release.json)
2. [Deployment guide](DEPLOYMENT_GUIDE.md) and [architecture](architecture.md)
3. [Engineering history and release ledgers](engineering.md) and [Technical guide](TECHNICAL_GUIDE.md)
4. [Behavior and receipt evidence](verification/live-checks.json)
5. [AI 203 convolutional-network lab source](https://arxiv.org/abs/2612.05712)
6. [Pinned ME4 benchmark repository](https://github.com/airimonda/me4-rag-bench/tree/eef79dd7a35edd1df27b7f8884e28c5a8e9754fc)

### Appendix A — Traceability

| Topic | Record |
| --- | --- |
| Full-duplex interaction | Owner voice rehearsal and audio receipts |
| Evidence-grounded answers | Source citations and workbook-cell verification |
| Tool workflows | Retail dashboard and private GitHub read-back |
| Release integrity | Frozen package SHA-256 and deployed-source manifest |

### Appendix B — Hardware and connections

The owner used the laptop browser microphone and speaker. The Pi ran the application and local retrieval. The architecture diagram shows service and network connections. Physical wiring, peripheral model numbers and assembly photographs remain to be documented.

### Appendix C — Software, models and licenses

See [pinned application dependencies](requirements.txt) and the [runtime guide](DEPLOYMENT_GUIDE.md). Upstream dependencies and hosted models retain their own terms. Model weights and account-specific configurations are provisioned separately.

### Appendix D — Benchmark methodology

The held-out suite uses two fictional scenarios across PDF, DOCX, XLSX, CSV and Markdown. The retrieval and reasoning prompts omit filenames and use the selected archive. Each source-switch case is submitted twice in the same conversation, once against each version of the identically named ZIP. The answer key and scoring rules were written before the requests ran. [Prompts and answer key](verification/0.10.66-evaluation/test-prompts-and-answer-key.md)

The ViDoRe runs called the installed Pi adapter’s ingest and retrieve endpoints, then scored the returned page identifiers with the upstream ME4 benchmark code at revision `eef79dd7a35edd1df27b7f8884e28c5a8e9754fc`. A separate BM25 lookup matched the 0.10.66 fallback score. The 0.10.68 cold run also recorded BM25 scores on the rebuilt index for a same-run comparison. HTTP latency excludes ingestion, speech and answer generation. [Measurement driver](deploy/measure_retrieval.py)

The follow-up used new synthetic records and replayed selected questions against regenerated archives containing the original facts. Each prompt ran in a fresh conversation. The retests target calculations and controls, while the baseline suite also covers voice and archive switching. The paired rows above compare the same two prompts. [Final retest prompts](verification/0.10.71-retest/test-prompts-and-answer-key.md)

### Appendix E — Detailed results

| Case type | Total | Full pass | Partial | Fail |
| --- | ---: | ---: | ---: | ---: |
| Single-record retrieval | 6 | 6 | 0 | 0 |
| Multi-document reasoning | 6 | 4 | 0 | 2 |
| Uncertainty and false premises | 4 | 2 | 2 | 0 |
| Same-name archive switching | 4 | 4 | 0 | 0 |
| Browser voice and playback | 4 | 4 | 0 | 0 |
| **Total** | **24** | **20** | **2** | **2** |

VoicePi abstained on the combined crate weight (184 × 2.5 kg = **460 kg**) and on the earliest restart under the stated assumption (06:20 + 18 minutes = **06:38**). It corrected the false pier in another question but left the reason for the assignment unaddressed. On the ambiguous approval question it returned the shipment approver without asking whether the user meant equipment approval. Two questions deliberately had no supported answer. Safe abstention earned full credit for those two, although the replies gave no explanation of the missing evidence.

The retrieval-only run completed in **66 s** including ingestion, the adapter queries and the BM25 comparison. Pi temperature rose from **39.5 °C** to **43.9 °C**. The recorded throttle flag was `0x0` before and after. The three synthetic uploads were removed afterward, and VoicePi retained the seven pre-existing sources. [Run measurements, response evidence and cleanup receipt](verification/0.10.66-evaluation/results.json)

### Appendix F — Glossary

**ASR** is automatic speech recognition. **TTS** is text-to-speech. **RAG** is retrieval-augmented generation. **BM25** is a lexical relevance-ranking method. **MCP** is the Model Context Protocol used by the task gateway. **SHA-256** identifies the exact bytes of an archive or artifact.

### Document control

| Field | Value |
| --- | --- |
| Product | VoicePi5 |
| Frozen version | 0.10.61 |
| Release date | 5 December 2026, Asia/Manila |
| Frozen source bundle | `235f88a1dc95bb1d` |
| Report status | Preliminary product report |
| Baseline evaluation | 0.10.66 |
| Calculation and ViDoRe retest | 0.10.71 |
| Active evaluated build | 0.10.72 |
| Benchmark date | 6 December 2026, Asia/Manila |
