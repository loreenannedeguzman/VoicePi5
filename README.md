# VoicePi5 — Full-duplex voice AI agent

## Product overview, technical specifications, capabilities and performance

- **Prepared for** Loreen Anne P. de Guzman.
- **Document status** Preliminary product report for the 5 December 2026 release.
- **Release** VoicePi5 0.10.61, frozen source bundle `235f88a1dc95bb1d`.
- **Project repository** [VoicePi5 on GitHub](https://github.com/loreenannedeguzman/VoicePi5).

The verified installation runs on a Raspberry Pi 5 Model B Rev 1.1. The frozen archive contains 70 files that matched the deployment byte for byte. Its SHA-256 is `235f88a1dc95bb1df7d84b05ce5b530e000b0e05b9aa54d670c4b134990ad207`. [Frozen package](releases/VoicePi5-0.10.61.zip) · [Release manifest](verification/voicepi5-0.10.61-release.json)

## 1. Executive overview

VoicePi5 is a Raspberry Pi 5 assistant that accepts spoken and typed requests in the same conversation. It can locate documents on the Pi, retrieve passages, consult authorized public or connected sources, and produce files or interactive dashboards. It can read a response aloud while the microphone remains available for an interruption or a new request.

The Pi hosts the web service, retrieval indexes, application data and Hermes task gateway. Gemini provides live transcription, task inference for the configured Hermes gateway, and hosted speech synthesis. The owner rehearsal used the laptop microphone and speakers through the browser. [Open VoicePi5](http://127.0.0.1:18797/) · [Deployment guide](DEPLOYMENT_GUIDE.md)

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

Benchmarks will be added in a later report revision. The current evidence covers functional release rehearsal and source integrity. It includes 97 passing Pi unit tests and live owner checks for narration, interruption, local document retrieval, dashboard refresh and GitHub publication. Formal benchmark measurements remain pending. [Engineering verification](engineering.md)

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
- Verification covered the installed Pi and the owner rehearsal. Fresh-machine provisioning, cold-boot recovery and formal benchmark measurements remain separate checks.

## 8. Deployment and operation overview

For the existing Pi, open the release link, choose Sources or name a local folder, and use the microphone or text box. The browser presents evidence and downloadable artifacts. Say “Goodbye” to stop a voice conversation.

For a fresh setup, verify the release checksum, provision the web service, Hermes gateway and optional embedding service, then check the local health endpoint. Keep provider settings and account tokens outside the project archive. [Deployment and recovery guide](DEPLOYMENT_GUIDE.md) · [Open VoicePi5](http://127.0.0.1:18797/)

## 9. Engineering quality and reproducibility

The release manifest records the hardware, active source directory, archive digest and all 70 archived file hashes. The Pi archive is retained in a versioned, read-only directory. The deployment check also compared the 65 entries in the active source manifest. The project source and tests allow an operator to repeat software checks with a provisioned local environment. [Frozen package](releases/VoicePi5-0.10.61.zip) · [Manifest](verification/voicepi5-0.10.61-release.json) · [Build receipts](verification/pi-build-receipts.json)

## 10. Future development

The next report revision can add the ME4 benchmark method, frozen adapter identity, measured results and limitations. Further release candidates can expand fresh-host and cold-boot verification, compare retrieval configurations, and document acoustic interruption behavior under different conditions.

## 11. Conclusion

VoicePi5 0.10.61 combines local document retrieval with interruptible voice interaction and task execution on a Raspberry Pi 5. The frozen build completed the owner’s release rehearsal for conversation continuity, the two retail dashboards and verified private publication. The archive and deployed source identities are recorded for handover.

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

Reserved for the frozen benchmark method and scope.

### Appendix E — Detailed results

Reserved for the measured tables, sample sizes and supporting receipts.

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
| Benchmark status | Pending |
