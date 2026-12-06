# VoicePi engineering record

## Build identity

- Project date is 2 December 2026, Asia/Manila.
- The active Raspberry Pi 5 build is **VoicePi5 0.10.72**, bundle `2635c1018bb47334`. The immediate rollback is **0.10.71**, bundle `504183f6a4e802ee`. The frozen demo release is **0.10.61**, bundle `235f88a1dc95bb1d`. [Open VoicePi5 on the laptop](http://127.0.0.1:18797/) · [Active release verification](verification/voicepi5-0.10.72-deployment.json) · [Frozen release manifest](verification/voicepi5-0.10.61-release.json)
- Earlier baseline checks include the 0.10.22 terminal attachment checks and the 0.10.21 live Gmail-to-GitHub trial. [Attachment checks](verification/terminal-attachments-01022.json) · [Owner trial](verification/github-menu-workflow-01021.json)
- The new Raspberry Pi 5 deployment root is `/home/loreenanne/voicepi-me4`. Services run on loopback ports 8797 for VoicePi, 8000 for the benchmark adapter, 8647 for Hermes, and 11437 for the embedding service. VoicePi uses its own Python environment, profile, data, and logs.
- Upstream Hermes revision is `106dcc65a7eaadd2d320a62f5aa3fdf5d88bd013`. The Pi ran its gateway on Python 3.14.10. The VoicePi app ran on Python 3.13.5. [Hermes source](https://github.com/NousResearch/hermes-agent/tree/106dcc65a7eaadd2d320a62f5aa3fdf5d88bd013)
- The benchmark revision is `eef79dd7a35edd1df27b7f8884e28c5a8e9754fc`. [Upstream benchmark](https://github.com/airimonda/me4-rag-bench/tree/eef79dd7a35edd1df27b7f8884e28c5a8e9754fc)
- Gemini model selections are `gemini-3.8-live`, `gemini-3.5-flash-lite`, and `gemini-3.8-flash-lite-tts` with the Aoede speech voice. The default alternate speech model is `gemini-2.5-flash-preview-tts`. The Nomic embedding model manifest is `0a109f422b47e3a30ba2b10eca18548e944e8a23073ee3f3e947efcf3c45e59f`.

## Pi build and release ledger

The retained build session begins on 2 December 2026. This ledger uses the original SSH command and result files from that session. The receipt time is the time the Windows relay wrote the Pi reply, shown in Asia/Manila. The full bundle SHA-256, original command and result hashes, and unchanged console excerpts are in the [Pi build receipts](verification/pi-build-receipts.json). Receipt `1139` records an early version readback. Receipt `2554` verifies the frozen VoicePi5 archive and the current Raspberry Pi 5 service.

A transfer receipt records checksum validation and staging. A switch receipt records the command that selected or queued a new `current` target. For queued switches, the table includes the later readiness receipt. An em dash marks a check without a receipt in that row. The final VoicePi5 row follows the original ledger entries.

| Transfer receipt time | Version | Pi source bundle | Transfer | Switch | Pi unit tests | Source hashes |
| --- | --- | --- | --- | --- | --- | --- |
| 2 Dec 15:08:49 | 0.1.0 | `c4016540a8fcd93e` | `0013` | `0013` | — | — |
| 2 Dec 15:12:52 | 0.1.0 | `931cfeca7052de39` | `0023` | `0023` | 12 (`0028`) | — |
| 2 Dec 15:26:17 | 0.2.0 | `523d84afc7b3b43b` | `0043` | `0043` | 12 (`0045`) | — |
| 2 Dec 15:49:25 | 0.3.0 | `e9379ef21b9eee09` | `0063` | `0064` queued, `0065` ready | — | — |
| 2 Dec 15:54:23 | 0.3.1 | `52eab7b53b174932` | `0073` | Isolated adapter `0074` | — | — |
| 2 Dec 15:59:30 | 0.4.0 | `a482ac73813da55c` | `0083` | `0084` | 16 | [Source](verification/candidate-v040-source.json) |
| 2 Dec 16:05:33 | 0.4.1 | `0885c01bbfff650a` | `0093` | `0094` queued, `0098` ready | 18 (`0098`) | [Source](verification/verified-v041-source.json) |
| 2 Dec 16:36:53 | 0.5.0 | `ec809619dbcc34e6` | `0108` | `0110` | 18 | [Source](verification/verified-v050-source.json) |
| 2 Dec 16:50:52 | 0.5.1 | `156c331e473f59b1` | `0116` | `0120` | 21 | — |
| 2 Dec 16:53:32 | 0.5.1 | `c31ae4a9a9de1d46` | `0128` | `0131` | 21 | [Source](verification/verified-v051-source.json) |
| 2 Dec 17:07:14 | 0.6.0 | `3c0447d44ec471a4` | `0145` | `0147` | 23 | — |
| 2 Dec 17:09:44 | 0.6.0 | `122047df803294e8` | `0154` | `0155` | 23 | [Source](verification/verified-v060-source.json) |
| 2 Dec 17:16:56 | 0.6.1 | `8b820727656fbfcf` | `0165` | `0166` | 24 | [Source](verification/verified-v061-source.json) |
| 2 Dec 17:31:22 | 0.7.0 | `355f608e65d5cbf0` | `0175` | `0177` | 25 | — |
| 2 Dec 17:36:27 | 0.7.0 | `b4def78253662f1b` | `0187` | `0188` | 25 | [Source](verification/verified-v070-source.json) |
| 2 Dec 17:41:01 | 0.7.1 | `694effbd9093fd33` | `0199` | `0200` | 26 | [Source](verification/verified-v071-source.json) |
| 2 Dec 17:47:02 | 0.7.2 | `2ed01c5d615764d5` | `0209` | `0210` | 28 | [Source](verification/verified-v072-source.json) |
| 2 Dec 18:13:50 | 0.7.3 | `8f766c2d27b4eb26` | `0221` | `0222` | 28 | [Source](verification/verified-v073-source.json) |
| 2 Dec 18:16:39 | 0.8.0 | `9a1e3385ed24e657` | `0232` | `0233` | 30 | [Source](verification/verified-v080-source.json) |
| 2 Dec 18:30:05 | 0.8.1 | `b4e271647932c265` | `0259` | `0260` | 30 | [Source](verification/verified-v081-source.json) |
| 2 Dec 18:32:21 | 0.8.2 | `9801595fc4174113` | `0270` | `0271` | 30 | [Source](verification/verified-v082-source.json) |
| 2 Dec 19:03:34 | 0.9.0 | `1449d5a5b6363678` | `0292` | `0293` | 33 | — |
| 2 Dec 19:09:28 | 0.9.1 | `5d6c887b73b5f1d5` | `0305` | `0307` | 33 | — |
| 2 Dec 19:11:50 | 0.9.2 | `02450dd15c3bc872` | `0324` | `0325` | 33 | [Source](verification/verified-v092-source.json) |
| 2 Dec 19:37:48 | 0.9.3 | `ffc54a6014a3dd6a` | `0355` | — | — | — |
| 2 Dec 20:44:28 | 0.9.3 | `f01428f1470aa9e9` | `0365` | `0366` | 34 | [Source](verification/verified-v093-source.json) |
| 2 Dec 20:51:56 | 0.9.4 | `496388015a9f63f0` | `0385` | `0386` | 34 | [Source](verification/verified-v094-source.json) |
| 2 Dec 22:51:27 | 0.9.5 | `91010c0c5ac4629c` | `0415` | `0416` | 34 | [Source](verification/verified-v095-source.json) |
| 2 Dec 22:55:21 | 0.9.6 | `ac12e155a5b71d39` | `0435` | `0436` | 34 | [Source](verification/verified-v096-source.json) |
| 2 Dec 23:04:36 | 0.9.7 | `4ec262ea30280e92` | `0465` | `0466` | 34 | [Source](verification/verified-v097-source.json) |
| 2 Dec 23:40:04 | 0.9.8 | `6d4610e0ad857be6` | `0485` | `0486` | 35 | [Source](verification/verified-v098-source.json) |
| 2 Dec 23:47:31 | 0.9.9 | `4d0b233fdaf48569` | `0515` | `0516` | 35 | [Source](verification/verified-v099-source.json) |
| 3 Dec 00:12:34 | 0.10.0 | `55041e97eeeaaf24` | `0545` | `0546` | 35 | [Source](verification/verified-v0100-source.json) |
| 3 Dec 00:18:50 | 0.10.1 | `c01f525570ec2510` | `0565` | `0566` | 35 | [Source](verification/verified-v0101-source.json) |
| 3 Dec 05:45:16 | 0.10.2 | `509e93a34e31a1e5` | `0585` | `0586` | 36 | [Source](verification/verified-v0102-source.json) |
| 3 Dec 07:49:58 | 0.10.3 | `a33b95ab96816576` | `0609` | `0610` | 37 | [Source](verification/verified-v0103-source.json) |
| 3 Dec 08:36:36 | 0.10.4 | `580eab5091c3b4b9` | `0631` | `0632` | 37 | [Source](verification/verified-v0104-source.json) |
| 3 Dec 09:24:49 | 0.10.5 | `3caf77da6e987e9a` | `0644` | `0645` | 38 | — |
| 3 Dec 09:26:30 | 0.10.5 | `f87fa878f3e82de2` | `0656` | `0657` | 38 | [Source](verification/verified-v0105-source.json) |
| 3 Dec 10:11:59 | 0.10.6 | `32e7c11cff4391e1` | `0679` | `0680` | 39 | [Source](verification/verified-v0106-source.json) |
| 3 Dec 10:39:45 | 0.10.7 | `403cbad75f0ef8b3` | `0702` | `0706` | 40 | [Receipts](verification/pi-build-receipts.json) |
| 3 Dec 10:43:04 | 0.10.7 | `ed10422be0ba8b9f` | `0719` | `0721` | 40 | [Receipts](verification/pi-build-receipts.json) |
| 3 Dec 10:45:33 | 0.10.7 | `505d9d40afb1e87f` | `0734` | `0743` | 40 | [Source](verification/verified-v0107-source.json) |
| 3 Dec 11:10:27 | 0.10.8 | `f03bbecc6c6edc5b` | `0760` | — | — | The first candidate failed the spoken-variant test in `0761` |
| 3 Dec 11:11:51 | 0.10.8 | `a923e49de03544a8` | `0769` | `0771` | 41 | [Source](verification/verified-v0108-source.json) |
| 3 Dec 11:34:23 | 0.10.9 | `a45a8058f7da84e2` | `0784` | — | 42 | The live title fallback matched two papers in `0785` |
| 3 Dec 11:35:11 | 0.10.9 | `9b675a518d6a92eb` | `0792` | — | — | Intermediate title-ranking candidate |
| 3 Dec 11:35:23 | 0.10.9 | `9c2a5e79e64a23eb` | `0799` | `0805` | 42 | [arXiv source snapshot](verification/verified-v0109-arxiv-source.json) |
| 3 Dec 11:40:28 | 0.10.9 | `e0debe52e2558955` | `0820` | `0822` | 43 | [Source](verification/verified-v0109-source.json) |
| 3 Dec 11:53:15 | 0.10.10 | `af6b637ed2f685df` | `0836` | `0838` | 43 | [Source](verification/verified-v01010-source.json) |
| 3 Dec 12:14:27 | 0.10.11 | `1a3ac925a7480aa5` | `0855` | `0857` | 44 | [Source](verification/verified-v01011-source.json) |
| 3 Dec 12:32:24 | 0.10.12 | `20ad601274a7a5be` | `0875` | `0877` | 45 | [Source](verification/verified-v01012-source.json) |
| 3 Dec 12:55:08 | 0.10.13 | `9da3c4095daf0f38` | `0894` | `0896` | 46 | [Source](verification/verified-v01013-source.json) |
| 3 Dec 15:33:21 | 0.10.14 | `4f532a5ffdf5f855` | `0918` | — | 47 | Candidate verified PDF exercise extraction on the Pi |
| 3 Dec 15:34:14 | 0.10.14 | `68b56d465e133bf5` | `0927` | `0928` | 47 | [Source](verification/verified-v01014-source.json) |
| 3 Dec 15:53:04 | 0.10.15 | `af9fe41106446f8d` | `0946` | — | — | Initial export candidate |
| 3 Dec 15:53:14 | 0.10.15 | `b94c7c266285df63` | `0954` | `0957` | 47 | [Source](verification/verified-v01015-source.json) |
| 3 Dec 16:15:43 | 0.10.16 | `9367257c101e6242` | `0973` | `0975` | 48 | [Source](verification/verified-v01016-source.json) |
| 3 Dec 16:37:09 | 0.10.17 | `8212687ba730366f` | `0995` | — | 48 of 49 | The fixture caught an incorrect website title |
| 3 Dec 16:37:50 | 0.10.17 | `451050fffddb1fe2` | `1004` | `1006` | 49 | Live check found an older review sheet in the output |
| 3 Dec 16:39:51 | 0.10.17 | `a631a1b110bfcdc4` | `1022` | `1024` | 49 | [Source](verification/verified-v01017-source.json) |
| 3 Dec 17:03:19 | 0.10.18 | `11e6ea91c06f8c5f` | `1040` | `1042` | 51 | [Source](verification/verified-v01018-source.json) |
| 3 Dec 17:11:21 | 0.10.19 | `d179501d0d138f8a` | `1057` | `1058` | 51 | Top-level navigation candidate |
| 3 Dec 17:13:02 | 0.10.19 | `af9d98be7cc66d45` | `1069` | — | 50 of 51 | The framed test visit changed the fixture’s form cookie |
| 3 Dec 17:15:19 | 0.10.19 | `3e7b8dd61afed2b0` | `1093` | `1094` | 51 | [Source](verification/verified-v01019-source.json) |
| 3 Dec 17:29:34 | 0.10.20 | `b7479e3804e1ea42` | `1107` | `1109` | 52 | [Source](verification/verified-v01020-source.json) |
| 3 Dec 17:45:44 | 0.10.21 | `3f1b92a6e02344d7` | `1126` | — | 51 of 52 | A repository follow-up rebuilt the site in the split replay |
| 3 Dec 17:46:30 | 0.10.21 | `f1533b564ec8e71f` | `1135` | `1137` | 52 | [Source](verification/deployed-source.json) |
| 5 Dec 11:33:42 | 0.10.61 | `235f88a1dc95bb1d` | `2545` | `2548` | 97 | [Freeze and live verification](verification/voicepi5-0.10.61-release.json) |

## Original setup and first benchmark runs

- **2 December, 15:08.** Receipt `0013` staged `c4016540a8fcd93e` and switched `current` to it. The first service launch returned exit 1 in `0014`.
- **2 December, 15:12–15:13.** Receipt `0023` staged and selected `931cfeca7052de39`. Receipt `0024` launched the services, `0025` recorded VoicePi 0.1.0 healthy, and `0028` recorded 12 unit tests with `OK`. The earlier benchmark CLI attempts returned exit 127 for the relative Python path in `0026` and exit 2 for a missing sample in `0027`.
- **2 December, 15:18 onward.** The upstream dev smoke run `20261202-151854` on the first working build produced 30 records with one adapter error. After `0043` selected 0.2.0 and `0045` passed 12 unit tests, run `20261202-152702` produced 30 records with three adapter errors. [First raw run](verification/smoke-v01-answers.jsonl) · [Second raw run](verification/smoke-v02-answers.jsonl)
- **2 December, 16:01–16:08.** Receipt `0084` switched to 0.4.0 and recorded 16 unit tests with `OK`. The retained upstream run began at 16:04:37 Manila time and completed at 16:08:35. It used 30 dev questions with external judging disabled. The 0.4.1 switch was queued at 16:06 with an explicit wait for this run. Receipt `0098` confirmed the 0.4.1 target, healthy service, and 18 passing tests at 16:09. [Original upstream run record](verification/smoke-v040-run.json) · [Raw answers](verification/smoke-v040-answers.jsonl)

The receipts retain the console output for the first healthy service and test run.

```text
runtime/931cfeca7052de39.zip: OK
Staged VoicePi release 931cfeca7052de39
{"ok": true, "name": "VoicePi", "version": "0.1.0"}
Ran 12 tests in 0.119s
OK
```

## Standalone deployment readiness

Release 0.10.21 runs its application, Hermes gateway, document processing, SQLite indexes, local embeddings, and file storage on the Raspberry Pi 5. The [Pi launch script](deploy/start_pi.sh) starts VoicePi and Hermes as separate processes. The laptop browser, microphone, and speaker were used during the owner’s tests through SSH forwarding to the Pi. The standalone layout uses the Pi’s browser at `http://127.0.0.1:8797/` with audio devices connected to the Pi. [Runtime connections](architecture.md)

Local extraction, retrieval, and calculations take place on the Pi. Gemini Live, Gemini 3.5 Flash-Lite synthesis through Hermes, and hosted speech require access to Google. Gmail, GitHub, and public literature and website retrieval also depend on internet access.

The deployment acceptance check is a cold boot with the laptop disconnected. Confirm that VoicePi, Hermes, and the local embedding service start automatically. Open the local page from the Pi browser and check that a spoken prompt produces a cited answer with audible playback through the Pi’s own speaker. Check that “Goodbye” stops listening. Automatic startup and this Pi-only audio path are pending verification.

## Recorded changes and checks from 0.1.0 to 0.8.2

| Step | Implemented and observed | Evidence |
| --- | --- | --- |
| First release, `931cfeca7052de39` | Pi standard suite passed 12 tests. Upstream HTTP client returned a real Hermes-generated gold answer with the correct page ID. Smoke produced 30 records, 1 adapter error, and retrieval scores of 90.76 nDCG@10 and 100 recall@10 over 8 questions. | [Run 20261202-151854](verification/smoke-v01-results.json) |
| Evidence and retrieval changes, `523d84afc7b3b43b` | Diagnosed web evidence wrongly labeled as documents and arithmetic deductions mislabeled as executed calculations. Reconciled roles against observed source types and added hybrid retrieval. The second upstream smoke produced 30 records and 3 Hermes deadline errors. Retrieval reached 92.41 nDCG@10 and 100 recall@10 over 8 questions. Three of six CRAG requests returned a cited-source answer through the evidence check, and three abstained. External judging was disabled. | [Run 20261202-152702](verification/smoke-v02-results.json), [evidence checks](voicepi/answer.py), [hybrid search](voicepi/index.py) |
| Public ViDoRe HR corpus | Upstream fetch completed on the Pi with 1,110 pages, 318 English questions and 1,731 relevance judgments. The first public retrieval-only run scored 51.19 nDCG@10 and 56.50 recall@10 over 318 questions, without retrieval errors. A local embedding batch exceeded its 30-second request limit, so this run used the keyword fallback. | Pi logs `logs/benchmark-vidore-hr.log` and `logs/vidore-hr-retrieval.log` |
| First live checks, `523d84afc7b3b43b` | A synthesized spoken question passed through the real Gemini Live connection. VoicePi cited page 1 of the PDF for 180 units and returned a 3.39-second WAV. The typed calculation correctly produced 130 eligible units and a 50-unit difference, but used CSV evidence for the identical workbook data. Python executed and the file tool created the requested artifact. The answer parser withheld it because the model used a different key for the otherwise valid quote. | [Live test driver](deploy/verify_pi.py), Pi logs `logs/live-documents-0.2.0.log`, `logs/live-python-0.2.0.log` and `logs/live-voice-0.2.0.log` |
| Hardening in 0.3.0 | Confirmed the observed backend errors were Gemini HTTP 429 responses under a 15-requests-per-minute free-tier cap. Disabled Hermes model-generated session titles and added a shared admission budget. Added file-format retrieval signals, source names in the independent verifier, and structural recovery for a mislabeled but text-checked evidence excerpt. | [Provider budget](voicepi/hermes.py), [evidence validation](voicepi/answer.py), [Hermes setup](deploy/configure_pi.py) |
| Scaling semantic ingest in 0.3.1 | Reduced representative passage size and batch size. Ingest keeps completed vectors and reports its vector count and any incomplete batch so a fallback run can be identified from its receipt. | [Indexer](voicepi/index.py), [benchmark adapter](voicepi/app.py) |
| Live regressions in 0.3.0, `e9379ef21b9eee09` | The typed audit cited the specified XLSX, DOCX, PDF and calculator results. It reported 130 eligible units and a 50-unit discrepancy. A follow-up cited cells A4, B4 and C4. Hermes executed Python, delivered a corrected file, and its download matched the recorded hash. A repeated synthesized speech test returned 180 units and a 3.50-second WAV. The image task read 42 newton meters through OCR. The original-image and GitHub completion assertions still failed. | [Live test driver](deploy/verify_pi.py), Pi logs `logs/live-*-0.3.0.log` |
| Image and Markdown provenance in 0.4.0 and 0.4.1 | The 0.4.0 trace showed original-image inspection correctly read 42 newton meters, but the draft cited the OCR result. It also showed GitHub retrieved the exact pinned file, but the draft mixed literal and displayed Markdown formatting. The 0.4.1 checks use the observed original-image receipt when its exact quote matches the OCR source and the file digest is the same. Markdown matching now handles mixed formatting and reports the original line. | [Image and Markdown evidence checks](voicepi/answer.py), [original-image tool](voicepi/runtime.py), [regression tests](tests/test_voicepi.py) |
| Voice session controls in 0.5.1 | The listening event displays “Hi, what’s on your mind today?” and requests speech. A completed standalone “Goodbye” closes the voice stream and cancels the active turn locally. The browser keeps the conversation visible. A trial showed an unsupported Gmail request ending without evidence. VoicePi now reports the connection or permission blocker directly for explicit Gmail requests. | [Voice bridge](voicepi/voice.py), [local replies](voicepi/runtime.py), [browser controls](voicepi/site/app.js) |
| Gmail in 0.6.0 | Reused the Pi’s Google Desktop OAuth client configuration and requested a fresh Gmail API read-only grant. The OAuth callback uses browser-bound state and PKCE. The first browser attempt failed the origin check. The revised setup accepts same-origin browser form navigation and preserves the origin check on turn APIs. A real Chromium form submitted to Google with only the read-only scope. | [Gmail adapter](voicepi/gmail_oauth.py), [setup and callback](voicepi/app.py), [Gmail authorization verification](verification/gmail-060.json) |
| Live Gmail in 0.6.1 | The owner completed consent. The first live empty subject search returned HTTP 204. The Gmail subject search now handles that response as an empty result. After deployment, token refresh, Gmail profile verification and a no-match subject search all passed. The live check read zero messages. | [Gmail adapter](voicepi/gmail_oauth.py) · [Live Gmail verification](verification/gmail-061.json) |
| Linked ZIP and interface in 0.7.0 | The owner trial cited only the repository README. The revised flow resolves the GitHub release, extracts the archive before drafting, and requires citations to the extracted contents. The public live retest retrieved roughly 9.37 MB in byte ranges from the 1.39 GB ZIP, extracted ten files, and cited pages 1 and 4 of the final paper. It skipped the oversized HDF5 member. The Gmail-to-GitHub route also passed a fixture test that used an HTML email and a small ZIP. Chromium verified the four indicator labels and the named female speech fallback under a simulated TTS limit. The live Gemini cue requests still hit HTTP 429. | [ZIP acquisition](voicepi/archive.py) · [ZIP and interface verification](verification/archive-ui-070.json) |
| Local music in 0.7.1 | Restored read-only lookup from the Pi’s music folder through typed and transcribed requests. Chromium played the selected track and confirmed pause, resume and stop. The audio endpoint served a test byte range. Chromium muted output during automation. | [Music lookup](voicepi/music.py) · [Local music verification](verification/music-071.json) |
| Local PDFs and speech in 0.7.2 | A live Chromium test opened Magnifica Humanitas from the Pi, rendered pages 1 and 2, read an extracted passage from page 2, then returned to page 1. The audio playhead advanced with Chromium muted. A later inspection found that page 2 lists headings. Both session cues used the local Flite voice in this release. | [PDF reader](voicepi/pdf_reader.py) · [Speech adapter](voicepi/voice.py) · [Local PDF and speech verification](verification/local-pdf-072.json) |
| Duplex controls and speech in 0.8.0 | Real Gemini Live accepted synthesized speech for the volume and PDF commands. Chromium verified that the music level dropped from 65% to 45%, fell to 16% during speech, and returned to 45%. The original PDF URL returned PDF bytes and selected page 2. The parser identified page 2 as headings and cited its first entry. The alternate Gemini TTS endpoint returned audio with Aoede while the primary endpoint returned HTTP 429. | [Voice, access and RAG verification](verification/access-rag-080.json) |
| Local and public source comparison in 0.8.0 | A real comparison indexed the Pi’s local Magnifica Humanitas PDF, fetched the official Vatican web page, and returned checked citations from both. Its observed end-to-end time was 70.67 seconds. | [Local reference discovery](voicepi/references.py) · [Voice, access and RAG verification](verification/access-rag-080.json) |
| Full ZIP acquisition in 0.8.0 | The production app downloaded 1,387,418,733 bytes from the PiVoxTEST GitHub release, matched the published SHA-256, and extracted all eleven files in 504.32 seconds. It saved the 2,450,472,504-byte HDF5 member with its own SHA-256. The app returned HTTP 206 for the requested HDF5 signature range. A separate fixture passed the complete Gmail subject, GitHub link, full download, extraction, and cited summary sequence. | [Archive acquisition](voicepi/archive.py) · [Voice, access and RAG verification](verification/access-rag-080.json) |
| Scoped RAG in 0.8.1 and 0.8.2 | The extracted final paper and LOEO CSV compared successfully. The first NASA web comparison abstained. Tracing showed unrelated uploads outranking the local paper, then showed the drafter combining quotes that did not appear consecutively. Explicit local or archive requests now scope the retrieval. Matching filenames receive a ranking boost, and the verifier keeps only independently observed excerpts. A focused retest cited the extracted paper and NASA’s data repository in 8.02 seconds. The broader prompt still abstained. | [Reference routing](voicepi/runtime.py) · [Quote verification](voicepi/answer.py) · [Scoped RAG retest](verification/scoped-rag-082.json) |

## Engineering decisions

The decision record connects each change to the observed problem, constraint, or operator request. The final column links the evidence available for that decision.

| When | Decision | Recorded reason and consequence | Evidence |
| --- | --- | --- | --- |
| 2 Dec · initial Pi setup | Give VoicePi its own Pi workspace and service processes. Keep Gemini Live for audio and use Hermes as the tool harness. | The project called for a fresh build alongside the existing PiVox installation. VoicePi reused ME3's request-scoped tool access, isolated execution, and artifact readback patterns. The Python environment, Hermes profile, and source releases live under `~/voicepi-me4`. | Pi launch and health receipts `0024`–`0025` in the [build ledger](verification/pi-build-receipts.json) · [Private service setup](deploy/configure_pi.py) · [ME3 workspace design](https://github.com/loreenannedeguzman/ME3_FULL_DUPLEX_VOICE_AGENT/blob/343dc7bb075e78c3749137509baad500b35c720b/ME3Deployment/docs/artifact_workspace.md) |
| 2 Dec · 0.2.0 through 0.4.1 | Base source roles and citations on observed excerpts and tool receipts. Keep a separate check for claim support. | Early runs mislabeled external and calculated evidence. Later visual and GitHub tests exposed an OCR citation selected after original-image inspection and a Markdown quote with mixed formatting. These cases drove checks against the original-image receipt and original Markdown text. | [Second smoke observations](verification/smoke-v02-answers.jsonl) · [Live result checks](verification/live-checks.json) · [Evidence verification](voicepi/answer.py) |
| 2 Dec · 0.3.0 and 0.3.1 | Disable Hermes model-generated session titles and reserve request capacity. Keep completed local vectors available when ingest is interrupted. | Gemini returned HTTP 429 during early runs. A 30-second embedding batch deadline forced the first public retrieval run to keyword search. The isolated repeat retained 1,098 semantic vectors and recorded both hybrid and lexical metrics. | [Provider budget](voicepi/hermes.py) · [Fallback retrieval record](verification/vidore-hr-fallback.json) · [Isolated repeat](verification/vidore-hr-hybrid.json) |
| 2 Dec · 0.4.0 to 0.4.1 | Wait for the active benchmark before switching the live service. | The 0.4.1 deployment command explicitly waited for the 0.4.0 verification process. The run finished at 16:08:35. The next readiness receipt recorded 0.4.1 at 16:09:31. | Queued and ready receipts `0094` and `0098` in the [build ledger](verification/pi-build-receipts.json) · [Benchmark run](verification/smoke-v040-run.json) |
| 2 Dec · 0.6.0 and 0.6.1 | Use Gmail read-only OAuth with browser-bound state and PKCE. Treat a no-content subject result as an empty result. | The first setup form failed the origin check. The revised browser navigation reached Google with the intended scope. The live empty search returned HTTP 204 and needed an explicit empty-result path. | [OAuth consent verification](verification/gmail-060.json) · [Empty search retest](verification/gmail-061.json) |
| 2 Dec · 0.7.0 through 0.8.0 | Resolve a linked ZIP to its release asset and cite content from extracted members. Keep a separate full-download path. | The first owner trial cited the repository README. The range preview retrieved ten readable members and skipped the oversized HDF5. The full path verified the publisher checksum and saved all eleven members. | [Preview and fixture evidence](verification/archive-ui-070.json) · [Full archive evidence](verification/access-rag-080.json) |
| 2 Dec · 0.9.4 through 0.9.9 | Keep on-device speech and verified excerpts available during hosted rate limits. | Hosted TTS returned HTTP 429. English and Spanish local speech returned WAVs in the forced-failure checks. On 0.9.9, alternate task-model probes returned HTTP 503 or timed out, so the deployed task model stayed in place. | [Speech fallback checks](verification/user-trial-repair-094.json) · [Quota and alternate-model probes](verification/user-trial-repair-099.json) |
| 3 Dec · 0.10.1 through 0.10.3 | Retain verified web sources in conversation state, give explicit URLs priority, and verify actual bytes for downloads. | “Open that official declaration” lost its source. Later, the essay search found an encyclopedia article about an anthology. The revised download flow exposed verified PDF candidates and preserved a text-copy label for HTML. | [Continuity replay](verification/web-context-0102.json) · [Public download replays](verification/public-documents-0103.json) |
| 3 Dec · 0.10.4 | Treat “download and extract” as full acquisition. Preserve the completed extraction receipt through a synthesis deadline. | Live Gmail lookup reached the correct asset. The preview branch left the archive store empty, and Hermes reached its deadline. The new route completed with a fixture during a forced deadline and later passed the owner’s fresh full download. | [Failure and fixture](verification/gmail-archive-0104.json) · [Owner archive receipt](verification/study-followups-0105.json) |
| 3 Dec · 0.10.5 | Open and inspect saved study files directly. Use calculated CSV results and Crossref records for the research follow-up. | After a verified download, the deck, author, results, infographic, and literature requests reached the Hermes deadline. The revised paths returned the original deck, page-1 byline, and checked CSV calculations. The significance table had blank p-values, and the research reply presented testable proposals with bibliographic citations. | [Study replay and source checks](verification/study-followups-0105.json) · [Archive research implementation](voicepi/archive_research.py) |
| 3 Dec · 0.10.6 | Give GitHub study reviewers a direct source-and-artifact route. Open the saved HTML in a sandboxed browser preview when requested. | The owner's original turn ended at the Hermes deadline. The Pi then found the pinned catalog and linked teaching PDFs. The direct route produced and checked the source bundle and 18 worked derivations without waiting for model capacity. | [Reviewer replay](verification/github-reviewer-0106.json) · [Reviewer implementation](voicepi/reviewer.py) |
| 3 Dec · 0.10.7 | Keep the reviewer’s source ZIP and topic list in conversation state for diagrams and notebook execution. Use a separate CPU sandbox and query arXiv directly. | The owner’s reviewer succeeded in 13 seconds. The three follow-ups each reached the Hermes deadline. Direct routes rendered the diagrams, measured the actual notebook model on MNIST, and cited new arXiv submissions. | [Owner file verification and Pi replays](verification/study-followups-0107.json) |
| 3 Dec · 0.10.8 | Keep a pending reviewer with the current conversation and verify spoken given-name variants through returned public profiles. | The two transcriptions produced zero exact GitHub matches. The name and repository clarifications fell through to Hermes. The new route requires a unique compatible profile and a course catalog with linked material. | [Spoken reviewer verification](verification/spoken-reviewer-0108.json) |
| 3 Dec · 0.10.9 | Keep arXiv result context and verify the selected versioned PDF before summarizing or saving it. | The alias and paper follow-ups missed the direct route. The first live fallback found two papers with similar terms, so title selection now requires an ordered match or returns a clarification. | [Paper follow-up verification](verification/arxiv-paper-0109.json) |
| 3 Dec · 0.10.9 | Use a prior public catalog commit with a checked hash when GitHub discovery is unavailable. | The first full replay returned HTTP 403 with zero GitHub core requests remaining. The successful owner run supplied a verified pin. The fallback fetches the pinned catalog and downloads its linked files again. | [Recovery evidence](verification/arxiv-paper-0109.json) |
| 3 Dec · 0.10.10 | Match short spoken aliases against whole-word windows in verified arXiv titles and resume a split paper request within the conversation. | The owner’s search passed. Short and dotted aliases missed the previous title matcher, and the standalone “paper” turn superseded the request. Multiple matching titles still require clarification. | [Short-title and split-turn replay](verification/arxiv-short-01010.json) |
| 3 Dec · 0.10.11 | Route explicit Gmail Excel requests to read-only attachment retrieval and exact decimal totals. Keep original downloads scoped to the requesting conversation. | “Go to my Gmail” missed the Gmail trigger, and the subject parser included “title.” A unique inbox match contained two workbooks. One contained the assistance amounts. | [Gmail Excel replay](verification/gmail-excel-01011.json) |
| 3 Dec · 0.10.12 | Keep verified workbook attachments available for queries in their conversation. Reconcile numeric totals and look up staff rows directly in the workbook. | The owner’s first voice turn passed. The follow-ups lacked a route back to its private attachments and reached Hermes. | [Workbook continuity replay](verification/gmail-followups-01012.json) |
| 3 Dec · 0.10.13 | Accept only microphone input transcriptions as spoken requests. Record input origin, handle subject-based “my email,” and recognize farewell courtesies. | The owner reported assistant-like text labeled You and an expanded farewell. The prior bridge accepted model-generated tool arguments, and the shorter Gmail and farewell matchers missed these routes. | [Voice origin verification](verification/voice-provenance-01013.json) |
| 3 Dec · 0.10.14 | Carry the email subject into a split exam request and assemble a page-cited exam from the selected PDFs. | The existing Gmail paths handled links and Excel attachments. The PDF study task reached Hermes before it had a selected attachment set. The inbox exposed a unique subject after accounting for spacing in the course identifier. | [Gmail PDF exam replay](verification/gmail-exam-01014.json) |
| 3 Dec · 0.10.15 | Export the current conversation’s numbered exam and key from the verified local attachments. Preserve visible equations and blank tables using bounded Poppler excerpts. | The owner’s voice trial created the exam. The next voice turn reused its Gmail subject, fetched the same inputs again, and showed the inline exam a second time. | [Export replay](verification/gmail-exam-export-01015.json) |
| 3 Dec · 0.10.16 | Compose Gmail retrieval, exam assembly, and PDF export in one turn when requested. Keep checked PDF links with the conversation’s exam. | The next voice trial combined creation and export and got a request to create the exam first. “PDF based on” and “Where can I find the mock exam PDF?” each replayed the Gmail step. | [Workflow replay](verification/gmail-exam-workflow-01016.json) |
| 3 Dec · 0.10.17 | Read qualified meal schedules from the selected Gmail workbook and render a static site. Deliver it through a sandboxed preview and the existing private-file route. | The owner’s request reached Hermes and failed. The email body was blank, and the menu was in the Excel attachment. VoicePi’s general artifact tool did not support HTML. | [Website replay](verification/gmail-menu-site-01017.json) |
| 3 Dec · 0.10.18 | Add local GitHub account setup and an explicit website commit route. Source the HTML from the current conversation and verify the remote bytes at the returned commit. | The owner’s menu website passed, and both GitHub publishing requests returned unknown results. The previous GitHub tool only inspected public repositories. | [GitHub setup and fixture checks](verification/github-connection-01018.json) |
| 3 Dec · 0.10.20 | Add explicit creation of a private repository in the connected personal account and allow it in the website commit turn. | The owner’s `menu` destination returned 404 during repository lookup. A push-only request can still target an existing repository. | [Repository creation verification](verification/github-repository-01020.json) |
| 3 Dec · 0.10.21 | Compose Gmail lookup, website rendering, repository creation and publication in one turn. Carry a selected Gmail subject into a site-generation follow-up. | The live transcript exposed a subject boundary error, a missing split-turn lookup, and repository phrases the previous matcher missed. | [Gmail-to-GitHub replay](verification/github-menu-workflow-01021.json) |

## Benchmark results

| Run | Scope | Observed |
| --- | --- | --- |
| 0.4.0 upstream smoke, `20261202-160437` | 8 retrieval, 8 gold, 8 end-to-end, and 6 CRAG records | 0 adapter errors. Retrieval was 92.41 nDCG@10 and 100.00 recall@10. CRAG abstained on 2 requests. Benchmark first-token p90 was 24.63 seconds with the verified JSON response path. |
| 0.3.1 public ViDoRe HR retrieval | 318 English queries over 1,110 pages, using upstream relevance judgments and scoring | Hybrid scored 51.58 nDCG@10 and 58.33 recall@10. The same indexed pack with lexical retrieval scored 51.13 and 56.35. The HTTP adapter completed all 318 queries, with 185.85 ms median and 366.30 ms p95. |

The public measurement used an isolated adapter instance on the Pi. It embedded 1,098 pages. Twelve pages had no extracted text in that measurement, which used the supplied Markdown without the deployment's private OCR wrapper. A cold index took 788.51 seconds. The v0.4.0 smoke and full public ingestion overlapped, so the smoke's 77.1 °C peak includes background indexing. The smoke used the dev sample with external judging disabled. [Smoke report](verification/smoke-v040-report.html) · [Public retrieval results](verification/vidore-hr-hybrid.json)

## Initial live checks and voice baseline

- The 0.4.0 mixed ZIP audit cited the DOCX protocol, the specified XLSX, the PDF, and calculator receipts. It returned 130 eligible units and a 50-unit difference. The typed follow-up located the excluded reading in cells A4, B4, and C4.
- The 0.4.0 Python task ran in the Bubblewrap namespace, produced 130 units, and generated `corrected.md`. The driver downloaded the file and verified its SHA-256 against the agent's artifact receipt.
- On 0.4.1, the original-image test answered 42 newton meters against an original-image inspection citation. The synthesized spoken request cited the executive summary PDF for 180 units and returned a 4.88-second WAV. A separate unknown-fact test asked for an absent serial number and returned an explicit abstention.
- The first 0.4.1 GitHub run timed out during a provider rate-limit window after the release transition. A fresh-window retry fetched the pinned `docs/ADAPTER.md`, verified the original Markdown line, and answered that `web` uses the supplied local HTML pages.

A registered personal database awaits setup. The automated audio test used a synthesized input waveform. The owner reported that the Edge microphone trial produced the expected answer to the executive-summary question. The later owner trials and their specific observations are recorded in the sections below. [Structured live evidence](verification/live-checks.json)

On 0.5.1, Gemini Live recognized a synthesized “Goodbye,” closed the WebSocket normally and returned a farewell receipt. The live greeting call returned a 1.98-second WAV on retry after a Gemini speech HTTP 429. A Chromium fixture simulated the TTS rate limit and confirmed the browser handed both cues to its speech synthesizer, released the microphone track and preserved the conversation. A separate pending-job test confirmed cancellation. A synthesized reference question still returned 180 units with a page 1 citation. An earlier attempt to generate the input for that question with Gemini speech received HTTP 429, so the retry used local speech to create the input and checked the cited text output. [Voice session verification](verification/voice-lifecycle-051.json)

The owner’s follow-up screenshot shows the exact greeting, a Gmail request marked **Needs setup or access**, and a standalone “Goodbye” followed by **Stopped** with the conversation still open. This records the visible outcome of the trial. The screenshot leaves the physical audio input and audible playback unverified. [Voice session verification](verification/voice-lifecycle-051.json)

## How to cite results in the submission

- Use the exact release identity and raw run records for performance claims. Record which tests used real provider access and which used deterministic test responses.
- Benchmark `gold` and `web` modes draw from their supplied pages. `e2e` uses VoicePi's own retrieval. All three use the same answer and evidence checks. JSON replies are complete-answer responses, so the benchmark's recorded first-token time includes verification.
- Dev runs diagnose integration and retrieval. The full comparable benchmark requires the official packs and external judging. Cost for native Gemini requests is unmeasured by the OpenRouter proxy.
- A WAV response establishes speech generation. A physical microphone and audible playback need their own observation.

Executable checks are in [test_voicepi.py](tests/test_voicepi.py) and [verify_pi.py](deploy/verify_pi.py). See the [architecture](architecture.md) for connections, ports, and tool boundaries.

| Product report section | Evidence to use |
| --- | --- |
| Product capabilities and interactions | [Agent guide](agent.md) for the shipped tool and source capabilities. [Architecture](architecture.md) for the runtime flow and deployment boundaries. |
| Implementation and deployment identity | [Pi build receipts](verification/pi-build-receipts.json) for build history and [deployed source manifest](verification/deployed-source.json) for the active file hashes. [Operator instructions](TECHNICAL_GUIDE.md) for the Pi setup and launch sequence. |
| Benchmark performance | [Upstream smoke result](verification/smoke-v040-results.json) and [public hybrid retrieval result](verification/vidore-hr-hybrid.json) for their measured scopes. Attach the final judged run and raw results when available, with the release, dataset, mode, judge, and measured latency and cost fields. |
| User acceptance | [Live Gmail-to-GitHub pass](verification/github-menu-workflow-01021.json), [Gmail and ZIP evidence](verification/gmail-archive-0104.json), [study follow-up evidence](verification/study-followups-0105.json), and the [live PDF exam and export evidence](verification/gmail-exam-workflow-01016.json). Keep owner microphone trials, typed replays, and the pending Pi-only cold boot distinct in the report. |

## Follow-up access and RAG validation on 2 December 2026

The owner’s manual 0.8.2 trial and the 13-case production replay exposed a source-binding failure. Opening Magnifica Humanitas and moving to page 10 worked. “Give a summary of the entire document” produced no active-document reference in the retrieval scope. The owner saw an abstention. A replay returned one citation from another source, confirmed by comparing the citation digest with the open PDF. Naming Magnifica Humanitas recovered the 47-page index, but the ordinary ranking seeded only three pages and the named summary replay also abstained. A whole-document summary needs a task scope bound to the active PDF and evidence that covers the document.

The Pi had nine visible regular files in Downloads and 53 in Documents at inspection. VoicePi can discover supported documents there for retrieval, but its runtime has no folder inventory operation or configured workspace reference folder. All three listing prompts abstained. The Documents and workspace requests took 60.2 and 63.2 seconds, including a wait for model capacity. “List my other music” missed the music intent parser. The explicit music-folder command reached the local library.

The page 10 readout reached the correct page and returned an evidence receipt. The selected text started mid-sentence and included a private-use footnote marker that confused the sentence splitter. The spoken PDF title variant produced no local match. The shorter title `Magnifica` resolved to one local PDF.

The deployed discovery backend used Wikipedia. The exact title *Magnifica Humanitas* appeared in its results, whereas *Pontificia Humanitas* did not return that title. The end-to-end search requests abstained for both titles. The Pi separately fetched the official Vatican page and found the title in its text. A conversation request with that exact URL answered and cited only the open local PDF, confirmed by the PDF digest. The explicit URL needs to control acquisition and citation. Unresolved spoken titles need context from the open PDF or a targeted clarification. [Official Vatican text](https://www.vatican.va/content/leo-xiv/en/encyclicals/documents/20260515-magnifica-humanitas.html) · [Access and RAG audit](verification/user-trial-access-rag-082.json)

In 0.9.2 the active-document path supplies bounded samples from across the selected PDF. Web routing uses fetched page content and retains the opening for title and subject questions. A saved archive can be retrieved from a fresh conversation by its name or reference to its members. A requested comparison between a paper and CSV results retrieves both source types and requires approved citations from both. Local listings and page instructions run directly against the Pi folders or open PDF. [Source routing](voicepi/runtime.py) · [Access and RAG repair replay](verification/user-trial-repair-092.json)

All 13 production replay checks passed. The summary of Magnifica Humanitas used samples from all 47 pages and cited multiple pages from that PDF. The replay resolved the garbled web title from the open PDF and cited the official Vatican text. An explicit Vatican link also produced web citations. The saved PiVoxTEST comparison cited page 4 of the paper and rows 93–97 of the LOEO CSV. A shorter comparison prompt also passed in a fresh conversation. [Access and RAG repair replay](verification/user-trial-repair-092.json)

The 0.9.2 voice replay streamed synthesized “¿Hablas castellano?” through the production Gemini Live WebSocket. It returned a Spanish transcript, a Spanish reply, and 4.05 seconds of generated WAV audio. This exercised the configured audio path with synthesized input. Physical microphone pickup and audible playback remain manual checks for this replay. [Access and RAG repair replay](verification/user-trial-repair-092.json)

## Second owner trial on 2 December 2026

The archive abstract turn reached the final paper in 0.9.2. The next turns lost the archive context and the spoken “NC Maps” failed to resolve to N-CMAPSS. VoicePi now retains the saved archive after successful retrieval, recognizes spoken title variants, verifies the HDF5 file on the Pi before giving its size, and grounds the abstract and findings in the final paper. An ambiguous “Ensembl” after an archive turn prompts a clarification. A short spoken qualifier can complete the preceding question. [Source routing](voicepi/runtime.py) · [Second owner trial replay](verification/user-trial-repair-094.json)

The original trial omitted Bookshelf from the permitted folder lookup. It could list Documents but the document reader excluded the two extensionless text files and missed the shorter name for the beach checklist. VoicePi now resolves those names in its local roots, checks that extensionless files decode as text, and requires both named sources in a content comparison. The replay retains source filenames and check metrics. [Local discovery](voicepi/references.py) · [Second owner trial replay](verification/user-trial-repair-094.json)

The original 795-character PDF summary generated audio in one retry and failed on a later retry when hosted speech required fallback. The Pi had no usable local voice model. VoicePi uses Gemini for ordinary replies, with on-device Flite for English or eSpeak NG for Spanish when hosted speech fails. Piper is optional. A full local reading returned playable WAV bytes, and the browser makes those bytes playable with a native control when autoplay is rejected. The browser can still interrupt active playback while listening. [Speech client](voicepi/voice.py) · [Second owner trial replay](verification/user-trial-repair-094.json)

The deployed build passed 12 owner-trial checks and the 13 earlier replay checks. It reported 2,450,472,504 bytes for the extracted N-CMAPSS HDF5. Chromium verified playback after a simulated autoplay denial, inline PDF access, and music volume restoration after speech. A forced hosted HTTP 429 returned locally generated audio in English and Spanish. Spanish text routing passed. The latest synthetic spoken Spanish replay was inconclusive, and live acoustic pickup and playback remain manual checks. [Second owner trial replay](verification/user-trial-repair-094.json)

## Third owner trial on 2 December 2026

The next owner trial reproduced two retrieval gaps and a comparison syntax gap. The named reader missed “Doctor's One” and `doctes1`. The comparison parser required a conjunction. The read-aloud path cited the beach checklist, and the next turn did not bring that document into retrieval. VoicePi now constrains approximate numbered filename matching to an observed family of files, handles a comma in the comparison, and rechecks matching excerpts from the local file for a follow-up. A failed comparison draft gets a second attempt with shorter excerpts from both files. If synthesis still fails verification, VoicePi gives side-by-side excerpts checked against the originals. [Source discovery](voicepi/references.py) · [Turn routing](voicepi/runtime.py) · [Third owner trial replay](verification/user-trial-repair-097.json)

Both Gemini speech paths request a conversational delivery. Reads up to 2,400 characters can try Gemini for the full text. Larger reads go to local speech. On 0.9.6, the alternate Gemini model generated the short test reply with Aoede. Both hosted models rate-limited the 1,600-character test, which generated a WAV locally. Perceived naturalness needs a listening check. [Speech client](voicepi/voice.py) · [Third owner trial replay](verification/user-trial-repair-097.json)

The six latest prompts passed with the original wording supplied as text. In 0.9.6, an archive findings check drew only on the abstract and missed the replay's later-page requirement. The same prompt passed on retest and cited pages 1, 3, 4 and 5. A comparison draft that combined statements from both documents was rejected by the verifier. The 0.9.7 fallback test required both excerpts to match their originals and used the real files on the Pi. Chromium verified PDF playback alongside music and restoration of the music level after speech. [Third owner trial replay](verification/user-trial-repair-097.json)

## Fourth owner trial on 2 December 2026

The prior build had no direct route for a saved archive inventory or for a PDF lookup inside Downloads. The whole-PDF route missed an approximate title and a title prefixed with “encyclical letter.” The PDF parser mistook “number 38” for a filename and local PowerPoint files had no opening action. VoicePi now checks the archive manifest and verifies each listed file on disk, shares PDF title resolution across lookup and summary, reads numbered paragraphs, and serves slide text with an integrity-checked original download. Local inventory and source discovery omit OAuth client credential files. [Archive, PDF and presentation routing](voicepi/runtime.py) · [Local discovery](voicepi/references.py) · [Fourth owner trial replay](verification/user-trial-repair-099.json)

An unfinished web search lost the intent when the next turn supplied its subject. VoicePi now reassembles short continuations after a dangling search phrase. For the vague Vatican declaration lookup, the official index provides a dated candidate and its direct link. VoicePi asks the user to confirm which declaration they mean. Brief unclear utterances prompt for rephrasing when the ordinary answer path finds no request. [Vatican doctrinal documents index](https://www.vatican.va/roman_curia/congregations/cfaith/doc_doc_index.htm) · [Fourth owner trial replay](verification/user-trial-repair-099.json)

All 15 latest prompts passed on 0.9.8 with the owner's wording supplied as text. Both summary requests sampled all 47 PDF pages. Number 38 was cited on page 10. Chromium verified all 11 archive members were visible, switched among seven text slides, and retrieved the original PowerPoint. A separate browser replay confirmed the PDF preview and that music volume returned to its prior level after speech. Version 0.9.9 answers exact checklist directives and explicit page title-and-topic requests directly when the source supplies the text. Both checks passed on the final build. [Fourth owner trial replay](verification/user-trial-repair-099.json)

The final Pi replay passed 27 of 34 checks. Gemini returned a daily quota error on both supported transports for the task model, and seven model-dependent turns reached the Hermes deadline. Restarting the dedicated gateway did not restore provider capacity. Alternate models returned HTTP 503 or timed out, so the task model configuration stayed as deployed. [Fourth owner trial replay](verification/user-trial-repair-099.json)

## Fifth owner trial on 3 December 2026

The PDF summary still entered Hermes during a provider outage. The spoken PowerPoint title replaced “Formation” with “Foundation” and missed the local deck. The Vatican search showed a verified candidate, but an opening command lost the link. VoicePi now reuses a verified summary for the exact PDF digest, can select cited passages when synthesis fails, allows a single similar word in a long presentation title, and carries the suggested official link in that conversation. It fetches the publisher’s page again and checks the heading before reporting success. [Fifth owner trial replay](verification/user-trial-repair-0101.json)

All 13 checks for the new transcript passed on the Pi with the original wording supplied as text. The cached summary covered the same 47-page file, the PowerPoint showed seven text slides with its verified original download, and the follow-up fetched and cited the publisher’s page. A fresh conversation requested a link before opening an unspecified declaration. With a forced provider outage and no saved summary, the PDF fallback returned four passages verified against their pages. Chromium showed the slide preview, public link, and saved-summary indicator. [Fifth owner trial replay](verification/user-trial-repair-0101.json)

On 0.10.0, Hermes timed out during earlier archive, comparison, and contextual web regression checks. In 0.10.1, local comparisons preserve citations during model failures by returning excerpts from both requested sources. A simple contextual web lookup can answer directly from title and topic headings in the fetched official page. All 32 final replay checks passed. The forced-outage tests verified the excerpt fallbacks against the real files. [Fifth owner trial replay](verification/user-trial-repair-0101.json)

## Public-source continuity on 3 December 2026

VoicePi now retains verified public results and the selected source in conversation state. The same resolver handles sources from general web search, explicit links, and the official-index lookup. A pronoun, displayed title, or numbered result identifies the source to fetch for the next turn. Ambiguous references prompt for a choice, and a new conversation starts without a candidate. Opening a source can return its verified link and excerpt directly. A follow-up summary uses only excerpts fetched from the selected source, with verified passages available if synthesis is unavailable. [Public-source resolver](voicepi/web_context.py) · [Turn routing](voicepi/runtime.py)

All seven continuity checks and 26 earlier replay checks passed against the Pi service with typed input. A search for *A Room of One’s Own* returned three Wikipedia results and asked for a choice when given “Open it.” The selected result opened with a verified citation, and the summary request returned checked excerpts from that result. An explicit RFC Editor URL switched the selected source, and “Open that document” followed the new URL. The replay also opened the Vatican declaration with “Open that official declaration” and verified that a fresh conversation carried no prior result. [Pi continuity replay](verification/web-context-0102.json)

## Public-document summaries and downloads on 3 December 2026

The owner's search and open commands both selected the Wikipedia article about the anthology. During a provider failure, the summary picked the opening cross-reference and stopped there. The download request went through Hermes and reached its deadline. VoicePi identifies the Wikipedia entry in its search response, extracts ordered body passages for summaries, and resolves download requests from the active source or a supplied URL. A download against a Wikipedia entry searches for candidate PDFs by the retained title and verifies the title from each candidate's first page. A scanned page can be checked with OCR. The downloader serves the original file bytes or a labeled text copy of HTML through an attachment after checking the saved file against its receipt. [Public document intake](voicepi/web_documents.py) · [Turn routing](voicepi/runtime.py)

The Pi replay found two verified copies of *Consider the Lobster*. With the original wording “Download the essay,” ranking selected the ETSU PDF and offered Columbia’s scan as an alternative. With the Columbia URL, the original seven-page attachment matched the bytes fetched independently from Columbia. OCR supplied four cited passages for the scan’s extractive overview, which took 81.25 seconds end to end. The RFC Editor trial verified a plain-text attachment from another publisher and confirmed that a fresh conversation asks which source to download. All nine new and 26 earlier typed replays passed. [Pi public-document replay](verification/public-documents-0103.json)

Public source reading requires accessible HTTPS. Search-based PDF discovery depends on the provider returning a candidate whose title can be checked from the file. Public summaries read up to 4 MiB, and direct document downloads accept supported formats up to 48 MiB. The archive pipeline handles larger ZIP downloads separately.

## Gmail archive trial on 3 December 2026

The owner’s 97.4-second turn ended at the Hermes deadline and left no saved archive. A scoped replay of the input matched one real Gmail message and its public GitHub release. The old route retrieved about 9.4 MB by byte ranges and extracted ten readable members in memory. The HDF5 member exceeded the preview policy. Earlier verification combined a real full GitHub download with a separate fixture for the Gmail-to-archive chain. [Original public download and fixture](verification/access-rag-080.json) · [Current trial diagnosis](verification/gmail-archive-0104.json)

The exact owner wording now selects full download mode. A model deadline preserves the extraction receipt and can return checked excerpts from substantive archive members for a summary request. The fixture verified local ZIP and HDF5 storage, citation provenance, and byte-for-byte ZIP readback after a forced model deadline. The live preview in 0.10.4 reached the GitHub release through the real Gmail message and returned cited excerpts from the final paper in 13.85 seconds. It left the archive store empty for the owner’s next full download. [Current trial and replay](verification/gmail-archive-0104.json)

## Saved study follow-ups on 3 December 2026

The owner’s Activity panel recorded 422.8 seconds for the full Gmail lookup, 1,387,418,733-byte ZIP download, extraction, and summary turn. The original receipt recorded fresh bytes and a match against GitHub’s published SHA-256. An independent pass rehashed the ZIP and all eleven extracted files and checked the signature and size of the 2,450,472,504-byte HDF5 member. The saved abstract cited page 1. The initial archive summary cited the final paper but included a bibliography entry. Five later requests reached the Hermes deadline. The significance turn was superseded, and the future-research request entered the document-title search and asked for an exact title. [Full archive and follow-up replay](verification/study-followups-0105.json)

VoicePi now resolves the presentation, paper byline, and measured results against the active archive. It generates an HTML infographic from the checked CSV and excludes the bibliography from excerpt summaries. The results route keeps the paper’s Unit 5 evaluation and the CSV fold averages separate. The significance file contains four rows with blank p-values. The literature route searches Crossref with the observed paper title and topic identifiers. The research route can combine checked passages, tables, and bibliographic metadata to propose experiments. This route inspects bounded text from each supported member and records limits on the evidence. [Study follow-up routing](voicepi/runtime.py) · [Archive calculations and literature acquisition](voicepi/archive_research.py)

All ten study checks and twenty-six earlier typed replays passed on the Pi. The deck’s eleven slides were listed and its download matched the manifest. Page 1 supplied the authors. The CSV infographic used 96 rows across 16 model-condition groups. The research fallback took 20.46 seconds and proposed additional held-out-unit validation, paired uncertainty estimates, and cost sensitivity analysis. It cited the local paper and tables plus three Crossref records. The microphone connection failure from the transcript was outside the typed replay. [Full archive and follow-up replay](verification/study-followups-0105.json)

In the subsequent owner-reported voice retest through the laptop browser, VoicePi listed the 11 files, read the abstract, opened the PowerPoint, verified the byline, generated the CSV infographic, checked the blank p-values, found related publications, and proposed follow-up experiments. Activity showed 20.5 seconds for the research-directions response. On 3 December at 09:39, receipt `0665` recorded removal of the original ZIP, 11 extracted files, 43 indexed passages, and three generated infographics. Receipt `0666` confirmed that the three checked indexes held zero PiVoxTEST passages. [Cleanup receipts](verification/pi-build-receipts.json)

## GitHub reviewer trial on 3 December 2026

The owner reported a Hermes deadline after 85.5 seconds. Before the fix, the Pi had no completed receipt or artifact for the prompt. Receipt `0672` independently found Rowel Atienza’s course catalog and read the linked slide PDFs. This localized the reproducible gap to completing a multi-step reviewer request and committing its output. The original timed-out turn’s intermediate work was unavailable. [Original probe and replay](verification/github-reviewer-0106.json)

The 0.10.6 build added a specific workflow for a public repository and a requested topic list. It reads a pinned catalog, inspects PDF text and notebook code, writes a SHA-256 manifest, and renders the guide. Original worked explanations in the supported generative-model topic library cover the mathematical steps. The source inventory identifies unreadable or missing material. Notebook code is inspected as text. [Reviewer implementation](voicepi/reviewer.py) · [Worked derivation source](voicepi/review_topics.py)

The first Chromium probe reached both files but its frame assertion missed the sandboxed renderer target. The corrected probe replayed the exact prompt and observed the inline guide in 15.66 seconds. It verified the five PDFs and nine notebooks against the ZIP manifest and counted 18 derivations across six topics. The release passed 39 unit tests on Windows and the Pi and 24 live regression prompts. The previously cleared PiVoxTEST archive was outside those live replays. [Chromium and regression evidence](verification/github-reviewer-0106.json) · [Build receipts](verification/pi-build-receipts.json)

## Study follow-up trial on 3 December 2026

The owner’s live Activity panel recorded 13.0 seconds for the reviewer. Receipt `0691` matched both owner artifacts to their saved SHA-256 values, verified all fifteen manifest entries including the catalog, and counted 18 worked derivations. The source ZIP was 9,954,498 bytes. The reviewer rendered prepared mathematical explanations alongside freshly fetched notes and code. The owner’s diagram, autoencoder, and arXiv requests then failed after 85.4, 85.0, and 85.1 seconds respectively. [File verification and replays](verification/study-followups-0107.json)

The first Pi PyTorch install stopped after an incomplete download from piwheels. The PyPI-only retry finished with CPU PyTorch 2.8.0 in the private study environment. An initial MNIST checksum check rejected the test image file. Receipt `0712` compared the downloaded bytes with the TorchVision source checks, and the revised build pinned both verified SHA-256 values. Receipt `0720` ran the notebook’s model definitions in Bubblewrap and recorded held-out MSE of 0.285477 before training and 0.072236 after two epochs. The training used 512 images and evaluation used a separate 128-image subset. [Build receipts](verification/pi-build-receipts.json) · [Experiment implementation](voicepi/study_experiments.py)

The arXiv refinement required a topic term in the title after the first query returned papers with incidental mentions in their abstracts. Receipt `0736` stopped before activation because its release check used a shortened bundle ID. Receipt `0743` activated the final release and ran the Pi unit suite. The final browser replay opened the six diagrams and six reconstruction pairs, and returned five live diffusion preprints in submission-date order. A further 24 typed regression prompts and all 40 unit tests passed. [Final follow-up evidence](verification/study-followups-0107.json) · [arXiv API manual](https://info.arxiv.org/help/api/user-manual.html)

## Spoken reviewer retest on 3 December 2026

Receipt `0752` removed 16 reviewer artifacts and two cached MNIST inputs before the owner’s voice retest. The original reviewer requests parsed all six topics. Receipt `0753` found two clarification receipts with zero generated artifacts and confirmed GitHub had no full-name matches for “Rowell Atienza” or “Ruella Atienza.” A surname search returned the actual GitHub account. The owner reported three deadline failures after short clarification or repeat turns. [Pi build receipts](verification/pi-build-receipts.json)

The first candidate reached the correct public profile for “Rowell” and failed its “Ruella” test. The diagnostic showed the exact search and public profile requests. The revised matcher handles a vowel and adjacent glide in the given name, keeps the remaining name tokens exact, and asks for a source if the bounded profile search is ambiguous. A repository clarification carries the original topics and preview preference into the next turn. Receipt `0770` verified all three names against the live catalog, and receipt `0771` activated the build after the candidate passed the Pi suite. [Reviewer implementation](voicepi/reviewer.py) · [Test and replay evidence](verification/spoken-reviewer-0108.json)

In the typed Chromium replay, “Rowell” produced and opened the six-topic reviewer in 12.84 seconds and validated the source ZIP. “Ruella” produced the same coverage in 12.13 seconds. The owner and repository clarifications resumed a reviewer with all six topics and the inline preview. “I will repeat the request” received a local acknowledgement in 0.11 seconds. Diagrams, the MNIST experiment, and arXiv retrieval passed during the same replay. Physical speech recognition for these phrases remains an owner test. [Chromium observations](verification/spoken-reviewer-0108.json)

## Spoken arXiv and paper follow-ups on 3 December 2026

The owner’s 0.10.8 voice run produced the reviewer in 13.8 seconds, diagrams in 0.0 seconds at the displayed precision, an autoencoder report in 4.8 seconds, and five recent arXiv results in 0.5 seconds. Receipt `0777` checked all four artifact hashes, all 15 ZIP entries including the catalog, six diagrams, six reconstruction pairs, and the submitted-date list. The same receipt reproduced the old alias and named-paper routing failures and verified that the requested seven-page WD-Mamba PDF was publicly readable. The user-facing failures took 85.4, 85.1, and 85.1 seconds respectively. [Owner run evidence](verification/arxiv-paper-0109.json)

VoicePi now recognizes the spoken “Archive” variant in a recent-papers query, remembers the official result links for the conversation, and resolves a title against them before falling back to the arXiv title index. The first candidate’s live check found two papers sharing “enhancing image synthesis.” The revised matcher requires an ordered title phrase and leaves close matches for the user to clarify. The verified versioned PDF supplies cited key passages and the original download. The PDF reader prefers the abstract and conclusion and inspects at most the first 40 pages for this route. [arXiv implementation](voicepi/arxiv.py) · [PDF overview](voicepi/web_documents.py) · [arXiv identifiers](https://info.arxiv.org/help/arxiv_identifier.html)

The first full-browser run on 0.10.9 reached GitHub’s core rate limit. Receipt `0812` separately replayed the arXiv prompts and checked the actual PDF download. Receipt `0813` confirmed zero core requests remaining. The next candidate used a verified public catalog receipt when discovery returned HTTP 403. Receipt `0821` refetched and validated the owner’s pinned catalog during the limit. [Recovery and browser evidence](verification/arxiv-paper-0109.json)

The final typed Chromium replay opened a freshly built reviewer in 11.0 seconds and verified all linked source files. Diagrams took 0.11 seconds and the autoencoder took 4.99 seconds. “Archive” returned five preprints in 0.42 seconds. The paper summary took 2.23 seconds and the download-plus-summary took 2.54 seconds. Chromium received the original 2,406,060-byte PDF with the same SHA-256 as the official download. The PDF summary cited pages 1 and 5. All 43 Pi unit tests and 24 regression prompts passed. [Final verification evidence](verification/arxiv-paper-0109.json)

## Short arXiv title and split utterance on 3 December 2026

The owner’s voice query “Find the most current papers in archive on diffusion models” returned five papers. Receipt `0829` confirmed their citations and reproduced the title-selection misses for “AW-Mamba,” “AW Mamba,” and “A.W. Mamba diffusion model.” The owner’s pasted Activity panel recorded two 85.1-second failures and two superseded fragments. The old matcher required more descriptive words for its near-title route, even though the full published title contains “A W-Mamba.”

The revised matcher compares contiguous title words with spaces and punctuation removed, while requiring an unambiguous match in the verified result set. A brief paper-type fragment may continue a preceding arXiv paper request in the same conversation. The receipt retains the joined intent along with the original fragment. [Implementation](voicepi/arxiv.py) · [Owner receipt and replays](verification/arxiv-short-01010.json)

The Pi’s Chromium replay typed the original words and submitted “paper” while the preceding summary request was active. The standalone summary took 3.04 seconds, the split request 1.53 seconds, and the compound PDF download and summary 2.54 seconds. The downloaded PDF matched the previously verified arXiv SHA-256. The normal speech endpoint returned a 58.45-second WAV. All 43 Pi unit tests and 24 regression prompts passed. Physical microphone and speaker behavior remains part of the owner’s live trial. [Browser and speech evidence](verification/arxiv-short-01010.json)

The subsequent owner voice retest confirmed the five-result arXiv search, three short-title variants, the separate “paper” continuation, the compound download and summary, and the farewell. The Activity panel showed 0.7–2.3 seconds for the paper turns. Receipt `0845` confirmed that each summary cited pages 1 and 5 and that the saved PDF matched the original arXiv checksum. The transcript shows some line-break artifacts in the selected passages. It records the written summary without an observation of audible playback. [Owner retest evidence](verification/arxiv-short-01010.json)

## Gmail Excel trial on 3 December 2026

The owner’s voice request reached the Hermes deadline at 85.3 seconds, and the Pi had no completed receipt for it. Receipt `0846` confirmed Gmail was connected and found one exact inbox match after treating “subject title” as part of the request wording. The selected message carried two original Excel files. Direct worksheet inspection distinguished the assistance register from the personnel checklist. [Trial evidence](verification/gmail-excel-01011.json)

The new route uses the existing read-only Gmail adapter and OOXML extraction. It saves both original attachments, then uses the recipient and amount columns to compute decimal totals. It excludes subtotal rows and reports numeric entries that lack a recipient. The independent worksheet calculation and candidate run agreed on the highest recorded amount, 8,000 at `Given assistance!B44, H44`, across 42 named amount rows. One amount had no recipient. [Workbook calculation](voicepi/workbook_analysis.py) · [Pi evidence](verification/gmail-excel-01011.json)

Receipt `0864` replayed the exact transcript in Chromium in 1.84 seconds. Browser clicks downloaded both workbooks and matched their Gmail attachment hashes. Requests from another conversation and requests without the conversation header were rejected. All 44 Pi unit tests and 24 regression prompts passed. The submission includes verification metadata. The Gmail attachments remain in the Pi’s private store. [Browser evidence](verification/gmail-excel-01011.json)

## Follow-up questions on Gmail workbooks on 3 December 2026

After receipt `0866` cleared four saved test copies, the owner’s voice turn fetched both Excel files and reported the highest recorded donation in 3.3 seconds. The total and named staff questions later reached Hermes deadlines of 85.4 and 85.1 seconds. The earlier staff overview question was superseded at 14.4 seconds. Receipt `0867` verified that the downloaded workbooks were present and that no completed result existed for the three follow-ups. [Owner retest evidence](verification/gmail-followups-01012.json)

The same receipt independently summed the recorded assistance entries and matched the workbook formula `SUM(H2:H47)` at `H48`. The 210,000 total includes 43 amount entries, one of them without a named recipient. The personnel lookup matched a unique checklist name at `B86` and checked the empty checklist fields at `C86:Q86`. The revised route keeps a conversation-scoped attachment set, checks each stored file hash on reuse, and calculates totals or reads named records locally. It clears this state on farewell. [Workbook calculations](voicepi/workbook_analysis.py) · [Pi test evidence](verification/gmail-followups-01012.json)

Receipt `0882` replayed the download and all three follow-ups in one Chromium conversation. The initial result took 3.06 seconds, and the follow-ups took 0.42, 0.52, and 0.42 seconds. The browser downloaded and verified both originals again. All 45 Pi unit tests and 24 regression prompts passed. [Final replay](verification/gmail-followups-01012.json)

## Spoken request origin and farewell on 3 December 2026

The owner reported three statements labeled You that they did not say. They also clarified that their farewell was only “Goodbye.” The display showed “Goodbye! Have a great day,” and the turn remained Working. Receipt `0886` verified that the typed Gmail request downloaded both original workbooks and answered the ranking, total and staff questions. The same probe showed that the previous email alias and extended farewell did not match. The superseded statements had no completed receipts, so their original Gemini events could not be recovered. [Owner report and Pi checks](verification/voice-provenance-01013.json)

The prior bridge could submit model-generated function arguments as spoken words. The new bridge accepts words only from Gemini Live’s input transcription channel and records the origin in the browser event and task receipt. The unit replay covers generated tool arguments, a generated output transcription, and a proposed longer farewell paired with the input “Goodbye.” The user’s original farewell remains intact. The read-only Gmail alias is restricted to a subject-based inbox request. [Voice bridge](voicepi/voice.py) · [Gemini Live event reference](https://aistudio.google.com/api-reference/live)

Chromium replayed the exact “my email” wording and verified both downloads and three workbook follow-ups. The synthetic audio replay sent the request and a separate “Goodbye” through the live Gemini bridge. The Pi recorded the microphone input origin, returned the expected workbook result, and closed the session on the transcribed “Goodbye.” All 46 Pi unit tests and 24 earlier-workflow regression prompts passed. [Browser and audio evidence](verification/voice-provenance-01013.json)

The owner’s subsequent microphone retest completed the Gmail request in 1.8 seconds, then answered the assistance total and staff lookup in the same conversation. Receipt `0907` verified the microphone origin on the request, both follow-ups and the plain “Goodbye,” checked both attachment hashes, and removed this run’s saved workbooks. “Bye-bye” was superseded in the owner’s transcript. The current farewell matcher accepted “Goodbye” and did not recognize “Bye-bye.” [Owner voice retest](verification/voice-provenance-01013.json)

## Gmail PDF mock exam on 3 December 2026

The owner reported 85.1- and 85.2-second deadlines for the split and combined requests. The first subject lookup was superseded after 22.8 seconds. Receipt `0908` reproduced the context gap and found one exact Gmail message with the spaced subject spelling. The message held five PDF study guides with 78 readable pages and worked solutions. [Gmail PDF exam evidence](verification/gmail-exam-01014.json)

The new route retains an explicit mail subject across an interrupted or completed lookup. It retries a compact course identifier with the adjacent letter-number spacing changed when the exact subject has no match. VoicePi saves the original attachments in its private store, checks their hashes, and locally separates the selected worked problems from their source answers. The inline answer key retains PDF and page attribution. The first staged candidate verified item extraction. The deployed interface displays the original exercise headings with the answers so that titles do not reveal answers in the question list. [Exam assembly](voicepi/mock_exam.py) · [Browser replay](verification/gmail-exam-01014.json)

The exact split and combined prompts completed in 12.87 and 6.58 seconds in Chromium. Both replays displayed ten worked questions and ten answers, two from each PDF, and verified all five original downloads. The Pi passed 47 unit tests and 24 earlier-workflow regression prompts. The browser replay used transcript text. [Final verification](verification/gmail-exam-01014.json)

The owner then created the ten-question exam by voice in 6.4 seconds. Receipt `0936` confirmed the microphone transcription origin on both turns. It also verified that the export request returned the same five source hashes. The original exam matcher saw “mock exam” and inherited the previous Gmail subject. [Owner trial and export replay](verification/gmail-exam-export-01015.json)

Receipt `0938` confirmed ReportLab 5.1.3 installed cleanly. The new route uses the last assembled exam in that conversation and rechecks the original attachment hashes before export. The PDF engine uses Poppler to preserve visible source notation where it can identify the question and solution boundaries. The question crop excludes the source solutions. The answer key prints each source filename and page. [Export code](voicepi/exam_pdf.py)

Receipt `0956` rendered both PDFs from the owner’s verified attachments. Visual inspection covered all four pages. After activation, receipt `0959` recorded the Chromium replay with the owner’s transcript text. It created the inline exam in 15.02 seconds and exported both PDFs in 4.36 seconds. The browser downloaded both files, their hashes matched, and the API rejected cross-conversation downloads. Receipt `0957` recorded 47 passing unit tests. Receipt `0963` recorded 24 passing earlier-workflow replays. [Release verification](verification/gmail-exam-export-01015.json)

Receipt `0964` cleared the prior test’s source and generated PDF copies before the owner’s next microphone run. Receipt `0965` recorded the combined request’s clarification and the two PDF follow-ups’ repeated attachment downloads. The fix applies PDF export after successful exam assembly on a combined request and recognizes PDF requests phrased as “based on” or as a filename lookup. It checks existing export hashes and returns the conversation’s existing links when the requested PDFs are already available. [Workflow files](voicepi/runtime.py)

Receipt `0977` replayed the owner’s transcript in Chromium. The combined request assembled 10 questions from five attachments and returned both PDFs in 10.78 seconds. A new conversation replayed the separate exam and “PDF based on” prompts, then found the same exam link in 0.15 seconds. The generated PDFs passed browser download, hash, page count, and conversation-access checks. The Pi suite in receipt `0975` passed 48 tests, and receipt `0982` recorded 24 passing earlier-workflow replays. [Workflow verification](verification/gmail-exam-workflow-01016.json)

Receipt `0983` verified the owner’s follow-up microphone trial. Gemini transcribed the exam export as “For the mock exam, make sure you create the PDF. And also a PDF for the answer key.” VoicePi returned the key in the first reply and generated the exam PDF when the owner asked for it. Both PDFs contained ten numbered items across two pages. The key included ten source-page citations. The Pi recorded the farewell and the owner accepted the two-turn result. The cleanup removed the matching test attachments and generated PDFs from the Pi and the two downloaded PDFs from the laptop. [Owner trial and cleanup](verification/gmail-exam-workflow-01016.json)

## Gmail menu website on 3 December 2026

The owner’s voice trial received “Hermes run state was failed” after 50.7 seconds. Receipt `0985` found one exact Gmail subject match and one Excel attachment. The retained ME3 preview service showed how PiVox served local static sites. VoicePi reuses the pattern of verifying the generated page and confining the preview to a sandbox. [Workbook and browser verification](verification/gmail-menu-site-01017.json)

Receipt `0996` caught a title that was taken from the Gmail lookup clause. The second candidate passed 49 unit tests, and receipt `1013` showed that it also included a review schedule from the prior year. The final candidate restricts a clearly named workbook edition to its matching monthly schedules. It uses verified Excel cell values and keeps them as escaped text. The page shows worksheet-column labels where the date and weekday disagree. [Menu renderer](voicepi/menu_site.py)

Receipt `1026` replayed the exact transcribed prompt in Chromium and opened the sandboxed preview after 8.31 seconds. It verified twelve month links, 384 populated worksheet columns, 2,998 menu entries, the narrow layout, the downloaded HTML checksum, and rejection of unrelated conversation and preview requests. The website is available as a self-contained local HTML file. Receipt `1024` recorded 49 passing tests and receipt `1031` recorded 24 passing earlier-workflow replays. [Release verification](verification/gmail-menu-site-01017.json)

Receipt `1032` verified the owner’s successful 5.5-second microphone trial. The saved HTML matched its recorded checksum and contained all 12 sections and 2,998 entries. The two GitHub publishing probes returned unknown results, with zero artifacts and no publication link. The deployed GitHub tool supports read-only repository inspection. [Owner microphone verification](verification/gmail-menu-site-01017.json)

## GitHub account connection on 3 December 2026

VoicePi now verifies the GitHub identity when an owner enters a fine-grained token through the loopback setup page. The token is stored in a private file on the Pi. A website commit request names the destination repository and uses the current conversation’s generated HTML. VoicePi verifies the expected blob and contents at the returned commit. The fixtures checked credential handling, repository routing, content readback, and the existing-file guard. [GitHub connection code](voicepi/github_account.py)

Receipt `1044` verified the deployed setup page in Chromium, the rejection of a cross-site form submission, and the authorization message for an unconnected publishing request. The Pi passed 51 unit tests and 24 earlier-workflow replays. The authenticated test requires the owner’s token and an explicit publishing destination. [GitHub connection record](verification/github-connection-01018.json)

The owner’s in-app browser showed “Origin is outside VoicePi” on the same setup link. The 0.10.19 fix lets the read-only setup document load with the embedded browser’s request headers. Cross-origin reads have no CORS grant, framing remains denied by the page policy, and form submission requires the local origin or same-origin navigation metadata plus the matching form cookie and nonce. Receipt `1097` verified those response boundaries. In the owner’s actual tab, a fresh setup URL opened the form. An invalid test value reached server-side validation, then a fresh page showed an empty token field. Authorization remained pending. [Setup origin verification](verification/github-setup-origin-01019.json)

After the owner completed authorization, receipt `1098` verified the saved account against GitHub’s authenticated user endpoint. At that point the commit fixture supplied the write-path evidence. The first verified live commit is recorded below. [Account verification](verification/github-setup-origin-01019.json)

Receipt `1099` checked the owner’s attempt to publish to `loreenannedeguzman/menu`. The saved website matched its checksum and the GitHub identity authenticated. Repository metadata returned 404 both with the VoicePi token and from the public API. The target was absent from the token’s complete visible owned-repository listing. The publish attempt stopped at repository lookup with no commit. [Live publish probe](verification/github-setup-origin-01019.json)

Release 0.10.20 handles standalone repository creation and a combined create-and-push command. An explicit creation request initializes a private repository with a README. A combined request checks the website’s saved bytes before creating the repository. If the commit fails after creation, the reply retains the repository link and creation receipt. GitHub accepts the narrower **Repository creation** write permission, alongside **Contents** write for the commit. [GitHub repository API](https://docs.github.com/en/rest/repos/repos#create-a-repository-for-the-authenticated-user)

Receipt `1109` recorded 52 passing Pi unit tests. The fixtures checked the private creation payload, retrying an existing repository, a permission refusal, and the rule that a push-only 404 does not trigger creation. Receipt `1112` checked the connected owner’s combined command in a fresh conversation and verified that VoicePi asked for the missing website before any GitHub write. Receipt `1116` recorded 24 passing earlier-workflow replays. [Release evidence](verification/github-repository-01020.json)

Receipt `1117` verified the refreshed token’s GitHub identity after the owner completed setup. The `menu` destination was still absent from the token’s view. The verification read GitHub and left repository creation and the commit for the owner’s explicit live command. [Updated token check](verification/github-repository-01020.json)

Receipt `1118` read the live microphone receipts. The first combined request treated the website clause as part of the Gmail subject. The second combined request saved a verified HTML file with no GitHub receipt. The split site and repository follow-ups returned unknown results. The target repository remained invisible to the connected token during the read-only check. [Owner failure evidence](verification/github-menu-workflow-01021.json)

The 0.10.21 route resolves the Gmail subject before interpreting the remaining clauses. It carries subject-only searches into a same-conversation site request and passes the new HTML to GitHub when the turn also explicitly asks for creation and a commit. Receipt `1127` caught a repository follow-up that triggered a second site build. The final site matcher requires a direct website creation request, so the follow-up uses the previously saved HTML. [Route implementation](voicepi/runtime.py)

Receipt `1136` passed all 52 Pi tests and replayed the two combined phrasings and the split flow using the real Gmail workbook with fixture GitHub writes. It also forced the GitHub commit step to fail after repository creation and verified retention of the preview, HTML and repository link. Receipt `1143` recorded 24 passing earlier-workflow replays. [Replay checks](verification/github-menu-workflow-01021.json)

The owner’s next microphone trial completed the full workflow in 17.8 seconds. Receipt `1144` verified the 12 menu sections and 12 source citations, the creation of the private repository, and its initialized README. The authenticated GitHub read fetched `index.html` at commit `ad456c7` and matched all 228,106 bytes against the saved Pi artifact. The same session recorded a successful voice farewell. [Live pass evidence](verification/github-menu-workflow-01021.json)

During the documentation refresh, receipt `1145` confirmed that VoicePi and its ME4 benchmark adapter were both healthy on release 0.10.21. The ledger audit compared all 303 entries with their retained Pi commands and responses. Every SHA-256 matched. [Pi build ledger](verification/pi-build-receipts.json)

## 3 December 2026 · Pi 5 legacy projects

Receipts `1146`–`1148` recorded the mounted storage, runtime paths, active services, and references to legacy directories. ONIT Pi Voice still ran from its installed directory. The system Ollama unit also referenced the ONIT tree. Some ME3 helper scripts still used the original checkout path.

Receipt `1149` moved seven entries into `~/Legacy Projects/`. ME3 received its checkout, development bundle, calendar helper and notices installer. VCM received its archived builds and tools. ONIT received two standalone installers. The move preserved the original ME3 checkout path through a symlink. The installed ONIT project, its service data, and the shared Ollama dependencies stayed in place. The Pi keeps the original and archived paths in `~/Legacy Projects/manifest.json`.

The move grouped about 32.0 GB on the same filesystem. The main filesystem had 44.8 GB available afterward. The post-move check confirmed VoicePi 0.10.21 on bundle `f1533b564ec8e71f`, the ME4 adapter, Hermes, OCR, and the Gmail and semantic-search configuration. ONIT Pi Voice was still active. Receipt `1150` recorded all 52 Pi unit tests passing after the move. [Pi build ledger](verification/pi-build-receipts.json)

Receipts `1151`–`1155` compared the Pi's standalone VCM archive with the VCM-HEY-PI deployment package at commit `7314542`. The retained copy matched both models, the E40 policy, and the response assets. Its touchscreen GUI and launcher differed from GitHub's copies, so the cleanup kept those local files and the final Python environment. [VCM deployment package](https://github.com/loreenannedeguzman/VCM-HEY-PI/tree/7314542ae5b595ad7f8a8feae5a1af985a682f60/4b%20-%20DEPLOYMENT/vcm_pi_package)

With the owner's authorization, receipts `1156` and `1157` verified and deleted 11 redundant Python environments with matching installation records and 5,704 evidence files whose SHA-256 hashes matched retained files. The Pi verified all 122 distinct evidence files from the two timing snapshots. Available storage rose from 44.81 GB to 65.44 GB, and the VCM archive fell to 2.52 GB. Both VoicePi health endpoints passed. The individual file hashes and retained paths are recorded on the Pi in `~/Legacy Projects/VCM/cleanup-20261203.json`. [Pi build ledger](verification/pi-build-receipts.json)

Receipt `1158` checked the retained launcher syntax, confirmed all 20 mapped response files, and repeated offline inference. E37 accepted the saved wake sample and E50 accepted the saved command under the E40 policy. The check used recordings and did not open the touchscreen or use the microphone. [Pi build ledger](verification/pi-build-receipts.json)

## 3 December 2026 · Windows PiVox trial and ME4 runtime

The Windows PiVox trial used a separate Ollama listener on port 11480 and a second listener on port 56495. Each process start time matched its trial log. The owner asked to end the trial. After the first listener closed, receipt `1159` verified that the running ME4 app's code, data, and Hermes profile all lived under `~/voicepi-me4/`. The second listener held the final archived PiVox log open. Its shutdown released that file, and the source log's SHA-256 matched the verified ZIP entry. [Pi build ledger](verification/pi-build-receipts.json)

The Windows transfer moved 14 folders and 30 standalone helper files from the development workspace into `F:\Duplex Project\Legacy Projects`. Four verified directory copies retained junctions at their original locations. Ten ZIP archives retained their original folder names and a file checksum manifest. The final Windows manifest recorded 319,678 source files totaling 22.78 GB and confirmed both PiVox listeners had closed. Receipt `1160` checked the deployed VoicePi release and benchmark adapter again after the archive transfer. Both answered on 0.10.21, and Hermes, OCR, Gemini configuration, Gmail configuration, and semantic search checks passed. [Pi build ledger](verification/pi-build-receipts.json)

The follow-up Windows source audit inventoried 20,441 Python source and stub paths, including 1,949 top-level scripts. It identified 484 scripts with direct legacy PiVox references and 13 scripts that prepared or updated those helpers. A reference check covered 46 current VoicePi runtime, deployment, test, and Windows support files. The transfer matched each of the 497 scripts by SHA-256 before removing its original. The receipt is under `F:\Duplex Project\Legacy Projects\PiVox\Python source archive`. The Windows health check returned VoicePi 0.10.21 after the transfer.

## 4 December 2026 · Terminal attachments and Mermaid explanations

The terminal client sends explicitly selected files to the existing upload service and submits a question with the returned collection ID. The browser's **Attach** control selects the uploaded source and uses the same service. Mermaid files use line-based extraction. For diagram questions, VoicePi supplies passages from the selected diagram before reasoning, since prompts such as “Explain this diagram” can have no matching words in the source. The answer still goes through exact quote and claim checks.

The first Pi test run exposed a mistake in the new test harness. It looked for a singular quote field while VoicePi returns a list of verified quotes. The corrected suite in receipt `1182` passed 53 tests. Receipt `1183` recorded two live CLI answers on an isolated Pi instance. One walked through a Mermaid upload in 10.4 seconds. The other cited the laptop terminal and SSH connections in the actual architecture Markdown in 15.6 seconds. Receipt `1184` checked the new deployed application, benchmark adapter, and browser Attach control. [Attachment checks](verification/terminal-attachments-01022.json)

## 4 December 2026 · Selected-document retrieval and raster diagrams

The owner’s trial rejected an extensionless diagram file and produced incomplete answers for a selected PDF. The original diagram was a 23,358 × 7,464 PNG. Its absent filename suffix caused the intake error, and its dimensions called for bounded detail views before visual reasoning. The supplied six-page proof-of-concept PDF contained numbered headings 1–8. The page text and rendered page 5 confirmed that sections 2.7 and 2.10 were absent and that the complete algorithm had yet to be demonstrated.

The first staged candidates recognized the image through its signature and correctly reported the missing section identifiers. The broader PDF questions still returned unknown. Inspection showed that layout extraction could join words, and receipt 1208 traced a second failure to an overlong source quotation that the evidence check discarded. A later draft treated a conceptual diagram as a formal specification. The final reading route uses linear page text for short selected PDFs, checks exact excerpts from the original file, and asks the verifier to check how each claim characterizes the source. Larger documents use indexed retrieval. A second synthesis attempt can answer from related material, with relevant excerpts available as a fallback. The numbered-section route remains optional.

Receipt 1254 passed 55 Pi tests, including unrelated documents and an extensionless diagram. Receipt 1255 replayed five prompts on the owner’s PDF. It answered the algorithm and architecture questions without section numbers, distinguished the proof of concept from a complete algorithm, and identified both missing dotted section numbers. The evaluation question returned a cited excerpt and said it could not verify a complete answer. Receipt 1256 read back the deployed application, benchmark endpoint, Attach control and runtime file hashes. The original diagram’s live terminal replay completed in 12.9 seconds with three visual observations tied to the original PNG’s SHA-256. The unrelated diagram fixture also verified a directed connection. These replays exercised the same attachment and task APIs as the browser. [Document and image checks](verification/document-reading-01023.json) · [Pi build ledger](verification/pi-build-receipts.json)

Receipt 1257 tested the original evaluation question and an informal follow-up against the deployment and the previously saved PDF. VoicePi repeated the limited result for the formal criteria question. It answered the follow-up about evaluating the curriculum in 5.6 seconds and verified six questions on page 3. [Evaluation replay](verification/document-reading-01023.json)

## 4 December 2026 · Microphone continuity and long-PDF reading outlines

The owner reported that the interface showed Stopped and that three recent questions about an attached PDF returned no verified answer. The Pi receipts recorded all five questions as typed. Two completed with citations and three returned unknown. Those receipts establish a separate retrieval issue. They do not identify a microphone disconnection.

The browser had released the microphone on any voice socket error or close. The revised client preserves the capture stream and selected source across temporary reconnects, discards any partial transcript, and greets once per listening session. A farewell or the microphone button releases capture and cancels retries. A simulated socket drop and farewell verified the browser event flow. The owner's physical microphone was not part of that check.

The first staged PDF replay retrieved the two biblical images from page 4, but its generated outlines left out major sections. The final route uses the actual printed divisions when they can be identified and cites their PDF pages. Otherwise, it builds a reading outline from the available passages. A heading lookup can recover source prose for a focused follow-up when the first retrieval did not produce a verified answer. During the second staged replay a malformed model reply stopped the first follow-up. The final release retries a malformed selected-PDF reply with focused passages and can return verified excerpts if synthesis still fails. These routes use the selected document and the user's question. [Session and reading replays](verification/session-reading-01024.json) · [Pi build ledger](verification/pi-build-receipts.json)

Receipt 1293 passed all 56 Pi tests. Receipt 1294 replayed all five questions successfully on the original 47-page PDF. Both outlines cited the introduction, five chapters, and conclusion. The biblical images answer cited page 4. Receipt 1295 verified the deployed 0.10.24 source hashes and read back healthy application and benchmark endpoints. [Session and reading replays](verification/session-reading-01024.json)

## 4 December 2026 · PDF pass and selected ZIP routing failure

Receipt 1296 confirmed five cited answers from the attached *Antiqua et nova* PDF. The Pi receipts identified these as typed turns. The cited locations tracked the historical and functional descriptions of AI on pages 2–3, the issuing dicasteries on pages 1 and 19, and the signatures, date, place, and discussion of charity on page 19. The three subsequent archive requests arrived as microphone transcripts and all returned unknown.

The selected `PiVoxTEST-AI221-v1.zip` had 10 members and 43 indexed passages with no intake issues. The original ZIP was present, and page 1 of `NASA_FINAL_PAPER.pdf` contained the abstract. The archive was retained as an upload with searchable passages. It had no corresponding loose member directory in the upload store. Source search returned the paper's first page for the abstract prompt, with `INDEX.md` ranked ahead of it. The saved-archive actions skip requests with an explicit upload selection, and the download/extract path requires a remote or previously saved archive reference. The selected upload consequently did not reach an archive inventory or extraction handler.

Receipt 1297 repeated a named abstract request and a two-paper comparison on the existing ZIP. Both returned unknown. Receipt 1298 attached the identical final-paper bytes to an isolated 0.10.24 instance. The standalone PDF returned the models and main result with a page 1 citation in 8.1 seconds. The results locate the failure in selected-ZIP handling. [Source verification](verification/source-intake-01024.json)

The proposed design is one active research collection per conversation, with a common manifest for source identity and a common path for opening, retrieving, and citing original members. Inventory and file export use the archive member records. The planner chooses per-file evidence for comparisons and coverage across sections for summaries. The design and cross-channel acceptance case are in the [architecture](architecture.md).

## 4 December 2026 · Selected ZIP actions and member research

The 0.10.25 implementation connects the selected uploaded ZIP to member inventory, local extraction, and evidence-backed reading. It uses the existing bounded ZIP reader and member writer. The extraction manifest records member paths, sizes, and SHA-256 hashes. VoicePi creates the extraction in a temporary directory, publishes the completed directory atomically, and rechecks hashes on reuse. Downloads refer to those verified files.

VoicePi resolves named members and document roles from the archive directory. It reads an abstract from the original member and requires verified citations from both named documents for a comparison. The final candidate also retains member references for natural follow-ups in the same selected collection. These behaviors were tested on an unrelated archive fixture.

Receipts 1308 and 1309 passed the first staged test suite and replayed the original uploaded ZIP. Receipts 1319 and 1320 repeated the tests and ZIP replay on the final candidate. The replay verified all ten exports against the ZIP's original member bytes, cited page 1 of the final paper for the abstract, and cited both PDFs for the comparison. Receipt 1321 read back the activated source and the application and benchmark health endpoints. Receipt 1322 confirmed the member listing and paper citation using the existing upload after activation. [Selected ZIP checks](verification/uploaded-zip-01025.json)

## 4 December 2026 · Large ZIP intake and document actions

The owner’s 0.10.25 transcript showed that a selected v1 ZIP could be listed, while the deck was sometimes summarized, the index was mistaken for an inventory request, and references and the complete results table returned unknown. Receipt 1323 recovered the original turn citations and confirmed that v2 was absent from the Pi upload and archive stores. The 1.39 GB v2 file remained on the laptop. The previous small-file intake limit was 48 MiB.

The implementation gives document actions distinct outputs. Opening a presentation returns its slide-text viewer and original download. An index request reads the index member. A table request displays the CSV rows and offers the original table. The bibliography extractor preserves the paper’s numbered references. Paper infographics retain evidence from the original PDF. A named local ZIP can be imported into the conversation, and a requested version is resolved before listing any members. The ZIP upload API streams large files to disk and indexes the readable members within its existing extraction budget. The archive directory supplies verified member sizes. Explicit Python requests execute the source from the selected archive with its inputs mounted read-only.

Receipt 1335 exposed unescaped spaces in the original-deck download URL. The next candidate encoded the artifact filename. Receipt 1358 verified the original 11-slide PowerPoint bytes, 96 CSV rows, five references, a paper infographic, a 49 MiB streamed ZIP, and an isolated script reading an archive input. The diagram replay on that build remained unverified. In the next image check, receipt 1372 also established that the isolated launcher initially lacked the OCR executable on its path. Subsequent testing used the same OCR path as the deployed launcher. The final image route retries vision, can recover readable labels through tiled OCR, and groups visible components when it can verify an explanation. [Archive action checks](verification/archive-actions-01026.json)

Receipt 1383 passed all 58 Pi tests. Receipt 1384 recovered three cited observations from the original diagram export. Those observations cover parts of the diagram, and the fine detail remains unverified. Receipt 1385 checked the deployed 0.10.26 runtime hashes and the application and benchmark endpoints. Receipt 1389 verified the original eleven-slide deck, index, all 96 results rows, and five page-5 references using the existing v1 upload on the deployment.

The live browser upload API accepted the actual 1,387,418,733-byte v2 ZIP through the laptop tunnel. Its saved archive digest matched the original. VoicePi listed its 11 members, reported the N-CMAPSS HDF5 member as 2,450,472,504 uncompressed bytes, and read the paper’s page-1 abstract directly from the selected v2 ZIP. The upload remains available in Settings for follow-up trials. [Archive action checks](verification/archive-actions-01026.json)

## 4 December 2026 · Reference follow-ups, schema accuracy, and PNG export

Pi receipts 1396 and 1397 recovered 14 completed microphone turns from the owner’s test against the selected v2 ZIP. A list of five references was grounded in the paper, but ordinal downloads could fall through to generic retrieval. The third reference opened a page without a download. The fourth-reference request returned the entire list. The README answer conflated the 26-column layout with the number of sensor measurements. The infographic had an HTML artifact and the PNG request went unfulfilled.

The 0.10.27 change retains numbered bibliography entries and a selected reference in collection-scoped conversation state. It resolves ordinals and immediate pronouns before generic web retrieval. Downloads use public links or title search and require a verified PDF title. A readable cited webpage can be saved as a labeled text file. A structured text schema uses the declared column count and numbered field labels across passages. When a paper infographic requests PNG, Pillow draws the same evidence-backed passages and page labels used in the HTML export.

The first candidate missed the README request before it reached member selection. It also found a DOI for reference 1 without a PDF. The next candidate recognized structured-source requests in the archive router and checked exact-title landing pages and public file links discovered by search. Receipt 1429 passed 58 Pi tests, including an unrelated ZIP fixture. Receipt 1430 replayed nine prompts on the original v2 ZIP, verified PDFs for references 1 and 4, saved the third reference as readable webpage text, and decoded the PNG. The original ZIP inventory and 11-slide presentation also passed. Receipt 1431 activated the release and verified the application and benchmark health endpoints. Receipt 1432 repeated the citation selection, column count, and ZIP inventory on the activated instance. These replays used the text interface. [RAG replay evidence](verification/rag-followups-01027.json)

## 4 December 2026 · Spoken ZIP names and confirmation

Receipt 1433 captured the owner’s microphone test on 0.10.27. Three transcribed names failed to match the one selected v2 ZIP. Two confirmations then reached generic RAG and returned a request to rephrase. A short Spanish acknowledgment also fell through to generic RAG.

For 0.10.28, filename resolution makes separators and case immaterial, recognizes glued version markers, and can use a unique close match to the selected ZIP for inventory. The match preserves numeric identifiers and explicit versions. Extraction requires an exact match or confirmation. A confirmation carries the original request only from the immediately preceding offer in the same conversation and collection. Common Spanish acknowledgments have a direct reply.

Receipt 1443 passed 59 tests. Receipt 1444 replayed the three microphone transcripts against the original ZIP and listed 11 files each time. The replay also asked for a missing v3, accepted confirmation to use v2, and checked the numbered bibliography follow-up, Spanish acknowledgment, and farewell. Receipts 1445 and 1446 confirmed the activated release, both health endpoints, and confirmation on the running app. The deployed Settings list contained one source. [Voice transcript replay](verification/zip-selection-01028.json)

## 4 December 2026 · Research across a selected ZIP and the public web

Receipt 1447 records the owner’s live microphone test on 0.10.28. Inventory, bibliography, authors, and paper findings returned evidence. The external lookup identified a citation in the ZIP and left no public PDF for the next turn. The mixed comparison then failed its two-source evidence check. Related-paper lookup and significance values returned unknown. One infographic request produced prose, another produced Markdown without verified claims, and readback opened the PowerPoint.

The 0.10.29 implementation resolves explicitly named references against the selected bibliography and verifies the public PDF before comparing it with the local member. Comparison retains the verified download and checks that both documents support the result. If synthesis cannot be checked, it shows source-labeled passages from both documents. Related-paper lookup uses the local paper to query the literature index. Infographic readback uses the generated content and its citations from the same collection. Significance lookup displays original CSV rows with blank cells intact.

The first staged regression run exposed a variable shared by related-paper routing and ordinary follow-up resolution. The fix separated those paths and restricted the new comparison route to public-source requests. Receipt 1482 passed 59 tests. Receipt 1483 replayed ten saved microphone transcripts against the original v2 ZIP on an isolated Pi instance. Both comparison phrasings returned a verified public PDF and citations from both papers, the related-paper query returned three links, and infographic readback cited the generated card text. The four significance rows had blank means and p-values. Receipt 1484 verified the activated release and both health endpoints. Receipt 1485 verified the deployed HTML preview, infographic readback, significance table, and selected ZIP inventory. [Archive-to-web RAG replay](verification/mixed-paper-rag-01029.json)

## 4 December 2026 · Continuity across archive research and publication

Receipt 1486 records a live 0.10.29 trial. ZIP listing, bibliography, infographic creation, local findings, and the significance table worked. General web queries skipped the active citation and produced unrelated search results. Spoken comparison requests identified one member, then dropped the comparison on clarification. The infographic had no handoff to GitHub publishing. The C-MAPSS size reply used the N-CMAPSS HDF5 size, and the LOEO reply selected the baseline row’s standard deviations without computing column maxima.

The 0.10.30 changes retain the selected citation through web lookup and acquisition, resolve spoken archive members independently, and preserve the pending comparison for a follow-up. Related web and arXiv requests can derive their topic from a paper in the selected ZIP. Numeric label files and summary column maxima use the original bytes for calculation. Infographic publication reuses the same-conversation HTML artifact, checks its digest, and passes it to the existing private-repository and commit verification path.

The first archive replay reached the arXiv topic with a leading title fragment and an acronym parenthetical. The final candidate cleaned the phrase and tries a shorter title-derived query if the first query has no results. Receipt 1522 passed 60 tests. Receipt 1523 replayed 19 turns on the owner’s ZIP, matched four spoken comparison phrasings, downloaded the fourth reference, returned three successful related-paper queries and five arXiv hits, and verified both GitHub phrasings with a simulated repository API. The replay checked the exact infographic digest supplied to the publisher. Receipts 1524 and 1525 verified the activated release, both health endpoints, the two label lengths, the dataset distinction, and the summary maxima. [Continuity replay](verification/research-continuity-01030.json)

## 4 December 2026 · Multi-step instructions and source precision

Receipt 1526 captured the 0.10.30 voice trial. A results follow-up lost the paper after a comparison. GitHub publishing discarded the repository name when account wording preceded the name. Speech variants of the fifth citation failed to resolve reliably. The slide-three infographic cited slides 1, 7, and 9.

The 0.10.31 change preserves archive-member references for results follow-ups, supports repository names before or after account wording, and passes the newly generated artifact through a combined create-and-publish request. The slide renderer limits evidence to the requested slide. Scholarly search checks a wider set of catalog candidates and uses a unique, strong title match for speech variants. On download failure it can check DOI-linked public repository copies. During verification the public eScholarship endpoints returned HTTP 403 from the Pi, so the app must surface the cataloged link and report the failed fetch.

The first staged replays showed that fallback results needed archive-member provenance and that opening a presentation cleared the bibliography even though the selected collection had stayed the same. The final build preserves both references in the conversation. Receipt 1567 passed 60 tests. Receipt 1568 replayed the owner’s sequence on the original ZIP, verified a cited results explanation and slide-3-only evidence, and matched the fifth paper by DOI with and without a preceding bibliography request. The fourth reference downloaded successfully after switching to the PowerPoint. The fifth returned an OpenAIRE-cataloged PDF link after the Pi could not retrieve it. Four simulated GitHub calls checked the named repository and exact generated bytes. Receipts 1569 and 1570 checked the active release and the slide scope and preview on the deployed application. [Multi-step replay](verification/goal-continuity-01031.json)

## 4 December 2026 · Public-paper sets, CSV infographics, and GitHub readback

Receipt 1571 captured the owner’s live 0.10.31 test. It establishes that VoicePi created the private NASA repository, committed `index.html`, and verified the stored file. The follow-up that asked to open the repository lost the verified destination. The named CSV had 96 rows, but the infographic request reached the prose renderer. The Arias Chao citation was resolved, while the bare PDF download lost the active citation. The related-paper results lacked a batch download and comparison route.

The 0.10.32 implementation reuses the calculated CSV chart, reads the confirmed GitHub destination from the latest conversation receipt, and carries public paper identities and readable evidence into later steps. A following download can save the accessible PDFs and report each unavailable copy. A comparison requires local and external evidence and can use abstracts where available. A combined request can search and compare without saving files. PDF acquisition checks registered publisher links, available repository copies, and the returned PDF title.

The Pi passed 60 tests and 13 transcript replay turns. The chart used 96 rows across 16 model-condition groups. The Arias Chao follow-ups retrieved and summarized a verified PDF. The related-paper download saved two PDFs and retained the SJSU landing page for the third. The comparison cited the local paper and all three public sources, using the SJSU abstract. The one-turn search and comparison finished in 16.26 seconds during replay. The GitHub readback used the owner’s recorded commit without another write. Activation verified 44 source hashes. The deployed smoke verified the archive inventory, the chart preview, slide-specific evidence, and the benchmark adapter. [Replay and deployment evidence](verification/paper-set-01032.json)

## 4 December 2026 · Reference availability, comparison graphics, and existing repositories

The owner’s 0.10.32 run was captured in receipt 1600. A bibliography availability request was mistaken for a title search. A repository PDF retry lost the selected link. A comparison request without the word “web” went to the local comparison route. Broad continuation matching also attached a fresh literature search to the previous comparison. The infographic renderer used only the local paper, and GitHub publication asked for a name even when the prompt already named the repository.

The 0.10.33 implementation checks reference availability without saving files, preserves the repository link on retry, and scopes comparison continuation to referential replies. It builds comparison HTML from the cited answer and both source types. An upload to an existing repository uses a content-derived filename. Explicit repository creation and verification continue through the private-repository flow.

The Pi fetched the exact PDF URL visible in the owner’s browser and received HTTP 202 with no PDF data. The public static repository link returned the same response. VoicePi keeps the browser link and identifies an attachment as the way to bring that copy into the research workflow. An authenticated read of the existing private GitHub repository confirmed its `index.html` before replay.

The Pi passed 60 tests and replayed 16 prompts from the reported workflow. The final bibliography check covered all eight entries in the selected paper and verified one publicly fetchable PDF in that run. The comparison infographic included citations from the local and public papers. The CSV chart still used 96 rows across 16 groups. The GitHub replay checked three intended uploads against a simulated write API, including the exact generated bytes, a repeat destination, and a clarified repository name. No repository was created by the replay. [Live transcript replay](verification/research-publication-01033.json)

The deployed build matched all 44 source hashes. The browser API served both infographic previews, kept the slide request scoped to slide 3, and returned the selected ZIP’s 11-file inventory. The Pi benchmark adapter and the laptop browser endpoint both reported 0.10.33. The replay did not exercise microphone capture.

## 4 December 2026 · Local source routing and delegated GitHub publication

Receipt 1630 captures failures from the owner’s 0.10.33 microphone session. The GitHub connection could read the private NASA repository. VoicePi skipped the publishing route when the artifact was called the findings infographic and misread the repository-name reply. Explicit delegation of a new repository name reached infographic generation without publishing it. The latest-research request reached the local comparison route. The book and checklist were available on the Pi, but neither was resolved from the wording used while the ZIP was selected.

The 0.10.34 implementation keeps local titles and music inventory independent of archive selection. PDF lookup accepts a uniquely matched joined title such as “Toyotakata” inside the named folder. A recent-research comparison queries the public catalog for dated topical matches. GitHub publication resolves an existing name from its clarification reply and derives a stable private repository name only after an explicit request to create a repository with a delegated name. A repeat request can reuse the verified path for the same artifact. A standalone acknowledgment completes locally.

The first staged run caught a variable collision between the previous artifact and the GitHub destination receipt. It also exposed that the new selected-archive test needed its own conversation to preserve the existing checklist follow-up test. Both were corrected before activating the release.

The 0.10.34 replay verified the spoken repository-name reply, delegated naming, and a repeat upload to the same path using simulated GitHub writes. It found the 332-page Toyota Kata PDF, returned a four-citation summary, listed nine music tracks, and read the checklist while the ZIP stayed selected. The same replay preserved the 11-file archive inventory, the results infographic, and the 47-page encyclical summary. Its latest-research comparison included a battery paper and repeated background excerpts. The 0.10.35 refinement prioritizes matches for the local study’s dataset family and surfaces cited numeric results when the model comparison cannot be verified. [Live transcript replay](verification/source-routing-01035.json)

The final Pi suite passed 60 tests. The replay compared the local result with a public study that reported a different best-performing model under its own evaluation setup. It identified three other sources for which only abstracts were available. The deployed smoke confirmed the archive inventory, music listing, checklist read, Documents listing, acknowledgment, slide preview, and benchmark adapter. GitHub access was checked with authenticated reads. The replay simulated creation and upload without changing the account. Microphone capture was outside the transcript replay.

## 4 December 2026 · arXiv follow-up continuity

In the 0.10.35 owner run, the ordinal download and summary kept the versioned RULix PDF and its checksum. Author lookup entered the general web answer route. Both infographic prompts fell through to the selected local paper, and both public-to-local comparison prompts reached the ZIP-only comparison. “Bye-bye” went to the assistant instead of ending the microphone session. Receipt 1672 records those outcomes.

VoicePi 0.10.36 retains the selected arXiv record and its Atom author metadata, reads the same saved PDF after checking its checksum, and resolves public paper references before routing the comparison to the local ZIP. The spoken disambiguation checks the selected short title against all current search results. Whole-title matches retain precedence. The voice bridge and typed input share the standalone farewell rule.

The first candidate’s regression fixture used a different consonant pattern from the reported speech variation. The next candidate corrected the fixture and retained identical application source. The Pi replay checked the real 11-file ZIP, the original versioned PDF, all four authors, two infographic requests, both comparison phrasings, an explicit local infographic, and the farewell. The PDF follow-ups completed after the replay disabled additional PDF fetches. [Live transcript replay](verification/arxiv-continuity-01036.json)

The final Pi suite passed all 60 tests. The browser API served the public infographic preview and verified the byline against the same selected record. The voice bridge test exercised “Bye-bye” as a completed transcription. The replay used saved transcripts and did not exercise laptop microphone capture.

## 4 December 2026 · Paper, comparison, and publication follow-ups

Receipt 1698 captures the owner’s 0.10.36 run. Unqualified “search from archive” missed the arXiv route. “What is the summary of that paper?” reached the general webpage answer instead of reusing the saved PDF. The infographic for the paper’s results and the infographic for the completed comparison both fell through to the selected NASA paper. The comparison itself passed. The repository-name clarification missed the wording “is named.”

VoicePi 0.10.37 treats the spoken archive alias as arXiv in unqualified research requests and keeps explicit local archive requests scoped to local sources. Paper results and summary follow-ups use the selected versioned PDF. The comparison graphic renders the completed answer and its original citations. The publication clarification keeps the exact HTML it was asked to push and resolves the named repository.

The 11-turn Pi replay exercised the owner’s wording with the actual ZIP and arXiv PDF. The comparison infographic reused the verified comparison with the answer model disabled for that turn. The GitHub test performed authenticated reads and simulated the upload, checking that the committed bytes would match the comparison infographic and use a separate filename. No GitHub write was made during the replay. [Live transcript replay](verification/task-continuity-01037.json)

The final Pi suite passed 60 tests. The deployed browser API served the paper summary, results infographic, and comparison preview. The benchmark adapter reported the same release. These checks replayed transcripts and did not test live microphone capture.

## 4 December 2026 · Single-paper download uses the scholarly resolver

Receipt 1713 captures the owner’s search followed by “Download that paper.” The selected source was a DOI record. The single-download route used the general web fetch, which returned HTTP 403 from the Pi. The existing scholarly resolver recovered the publisher PDF for the same record. Its eight pages and 2,593,482 bytes matched the SHA-256 of the PDF the owner downloaded in the laptop browser.

VoicePi 0.10.38 uses that existing resolver for a single selected scholarly paper. It retains the search context, generates a download receipt from verified PDF bytes, and remembers the saved artifact for later reading. The general document and arXiv routes retain their existing behavior.

The owner’s original PDF came from clicking the publisher’s Download PDF button. The new Pi replay independently downloaded the same bytes and summarized the saved copy with refetching disabled. All 60 tests passed. The deployed browser API served the independently downloaded artifact with the matching SHA-256. [Download replay and deployment evidence](verification/scholarly-download-01038.json)

## 4 December 2026 · Scholarly result selection and numbered replies

Receipt 1728 captures the owner’s 0.10.38 result-selection failure. Search returned the university paper at position two. A full-title summary request did not resolve that item, and the following author and download requests lacked a selected source. The clarification did not resume on “número dos” or “number two.”

VoicePi 0.10.39 resolves named scholarly sources across follow-up actions, keeps the selected source active, and replays a pending question after a numbered clarification response. Crossref or verified repository metadata supplies the byline. The summary can use the repository abstract. A DOI remains available for publisher and registered PDF lookup.

The first candidate caught a wording gap in the summary action. The final candidate recognizes “Give a summary” with or without “me.” The university’s public record and abstract were readable from the Pi. The registered PDF endpoint returned HTTP 403 during the probe.

The final Pi suite passed all 60 tests. The 17-turn replay checked the original archive reads, summary by title, byline lookup, both numbered clarification replies, an unavailable PDF, and the checksum of an accessible PDF. The deployed browser API confirmed author selection, the abstract response, and the accessible PDF download. The laptop endpoint and benchmark adapter both reported 0.10.39. [Replay evidence](verification/scholarly-selection-01039.json)

## 4 December 2026 · Local-to-public document search and comparison

Receipt 1755 captures four routing problems from the 0.10.39 owner trial. A search for similar papers asked which paper to compare. A direct comparison against an unspecified web paper reached the generic answer route without readable evidence from both sides. An arXiv lookup missed the active local topic, and its next request fell back to exact-title lookup. The archive inventory and local document comparison returned evidence.

VoicePi 0.10.40 resolves the named or active local document before related-paper discovery. An explicit comparison can retrieve a related public paper or resolve a supplied title or link. The same path supports a standalone document attachment as well as a ZIP member. A topic follow-up can keep the previous arXiv choice. For a scholarly comparison with one public paper, the resolver prefers verified PDF evidence and labels an abstract when it is the available source.

The first candidate intercepted a saved-archive research-path request as a literature lookup. The final route leaves research-path requests with their existing local-and-public workflow. The regression suite also checks a reservoir study and a standalone Markdown attachment. The comparison guidance distinguishes model training from held-out evaluation.

All 60 Pi tests and 10 replay turns passed. The owner’s wording returned a search list, compared the local and public PDFs, and retained the arXiv source for the next request. A direct DOI comparison and a separate Markdown attachment both produced local and external citations. The deployed browser API repeated the search, comparison, and arXiv follow-up. The laptop endpoint and benchmark adapter reported the same build. [Replay evidence](verification/document-comparison-01040.json)

## 4 December 2026 · Curriculum completeness and teaching artifacts

The ME4 live transcript exposed incomplete retrieval from a six-file archive. The answer cited the
flowchart’s 152 units without answering the unit question. Complete course lists, the capstone,
book discovery, and course drafts frequently returned an unknown result. The prerequisite trace
ended at AI 102 and omitted its prerequisite, MT 111. The reported PowerPoint was a Markdown file.
A folder request also matched the Pi’s Documents folder ahead of the selected archive. The Pi
inventory confirmed that the six loose files reside in the `Documents/me4` subfolder.

The source review reconciled 51 courses and 152 units, including 23 Applied Intelligence and nine
General Education courses. The program is explicitly hypothetical. The first 0.10.41 replay passed
the archive and curriculum checks and reopened a five-slide PowerPoint on the Pi. Its book
ranking admitted an emotional-intelligence title, the alignment mapping missed deployment,
and “using internet materials” mislabeled the CS 202 syllabus. Those results prompted tighter
book relevance, related-word matching for outcome coverage, and syllabus intent precedence.

The next replay verified the corrected book links and the CS 202 draft with retrieved book
descriptions. It also showed that a generic PowerPoint request could pick a topic using words in the
course title. The exporter now uses the first lesson for a generic request and matches a named
topic when supplied. A later replay caught a rejected AI 202 model draft. The outline workflow
now retains the course’s sourced topics, prerequisites, and proposed assessment when it cannot
complete the expanded lesson plan.

The release parses course rows and prerequisites from source structure. It uses the recorded
course description for the teaching task, explicitly labels drafts, and passes the previous
lesson plan into the PowerPoint exporter. The ARM64 deployment installed `python-pptx` 1.0.2.
The tests include an unrelated physics catalog and an editable five-slide lesson readback.
Release `b18c5b0d325e33e1` passed 62 tests and 23 replayed prompts. The deployed browser API
verified the six-file inventory, the 152-unit answer, the 23-course list, and a five-slide
PowerPoint download matching the prior lesson plan. It also checked the web-access toggle
and the earlier 11-file research archive. The laptop endpoint and benchmark adapter
reported the same release. Live microphone capture and playback remain separate acceptance
checks. [Curriculum replay](verification/curriculum-01041.json)

## 4 December 2026 · Compound questions and publication of generated drafts

The owner's 0.10.41 voice replay verified the archive inventory, credit count, full major list,
prerequisite chain, AI 101 teaching plan, PowerPoint, and public book lookup. The General Education
question missed the catalog route because its interrogative was “which.” A compound capstone and
alignment question returned only the objective list. The CS 202 request omitted public suggestions
when it said “public sources.” Both publication requests re-entered syllabus generation and failed
to commit the existing draft.

The catalog now evaluates separate read-only requests against the same parsed data and preserves each
part's sources. A local question with an unverified first result can retrieve additional in-scope
passages. The publishing route runs ahead of draft generation and resolves saved artifacts by
conversation, filename, and requested course or type. The multiword repository name is normalized
to a GitHub slug. This route reuses the existing private-repository creation and file verification
client. It checks the local checksum before sending a commit and preserves an existing different file.

The tests use a distinct physics catalog and a facility archive, check that publication cannot use
another conversation's artifact, and simulate GitHub creation, upload, and immutable readback. The
first candidate exposed interactions with inline infographic publication and the existing PDF heading
lookup. The final route preserves both paths. Release `a0962425e7c74957` passed 64 tests and 17 replay
turns. Both publication wordings used the same saved Markdown bytes. A PowerPoint commit verified
destination clarification. The production browser API checked the nine General Education courses,
the capstone and program alignment reply, and the saved publication target. The connected GitHub
identity passed a read-only check. Repository creation and writes were simulated, and the replay used
recorded utterances.
[Validation and deployment evidence](verification/compound-publication-01042.json)

## 4 December 2026 · Long curriculum questions and spoken summaries

The owner's 0.10.42 trial returned the eight correct semester rows but inserted an unnecessary
semester-selection question. The initial reply omitted the core credit share, the explanation of
machine-learning foundations, the capstone and internship details, and the requested spoken summary.
The second prompt mentioned multiple course codes and titles. The single-course route treated them
as ambiguous. Selecting AI 202 supplied its correct direct prerequisites and dependents but left
the original course-path and course-description questions unanswered.

The report workflow calculates credits, enumerates source-defined terms, and traverses each course
direction independently. It uses descriptions from the selected catalog and grounds academic
preparation explanations in course topics and prerequisite relationships. The speech endpoint can
receive a separate student summary while the complete response and evidence remain in the browser.
For a long read-only question on another document collection, per-clause lexical retrieval
supplements the broad search. Regression fixtures use unrelated optics and reservoir records.
The first deployed candidate exposed a narration-order issue during review. Course highlights
now keep semester order, placing introductory machine learning before deep learning in the
spoken summary. Release `f1409dcb53e7a5c6` passed 67 tests and seven replay turns. Both full
prompts passed with paragraph breaks and in the flattened format produced by speech
transcription. The browser API verified the eight rows, the credit share, distinct prerequisite
answers, the 11-file research archive, and a 38-second WAV for the student summary. Replayed
transcripts and synthesized audio were checked separately from physical microphone capture
and speaker playback.
[Replay and deployment evidence](verification/curriculum-reports-01043.json)

## 4 December 2026 · Organization chart and curriculum

The owner’s 0.10.43 trial showed that “what” and “documents” in an analytical request could trigger
the local Documents inventory. The inventory route now requires a recognizable request to list a
folder. The new chart reader uses positions and connectors in the selected PDF. It joins course
records from the same collection to department topics and distinguishes academic matches from
reporting paths. The chart groups AI Ethics & Policy under Human & Social AI without a visible
connector to the chair’s box. The regression fixture tests the same distinction with unrelated
departments in a synthetic marine-science chart.

Release `fc187187106af702` passed 69 tests and seven replay turns. Both transcript forms returned
the six relevant departments with evidence from both PDFs. The deployed browser API verified
that actual folder listings, the ZIP inventory, and the previous credit lookup still work.
The laptop tunnel was restored through the owner’s interactive Pi login.
[Replay evidence](verification/organization-chart-01044.json)

## 4 December 2026 · Context and coherence in the live curriculum test

The 0.10.44 owner run correctly returned the archive inventory, academic totals, prerequisites,
and chart associations. The curriculum table appeared after the written discussion, the
program summary listed course titles, and the progression reply left the student to infer what
could be taken next. The Pi receipt confirmed that a narration string existed. Browser
playback was unverified. The transcript rendered Documents in the singular, which bypassed the
folder route and exposed the active ZIP inventory instead.

Version 0.10.45 groups courses by area and places the semester table after the totals. It compares
term loads with the flowchart, gives an explicit answer for the stated prerequisite scenario,
explains what changes as learning progresses, and uses a year-by-year synthesis for speech.
The chart answer groups academic links within the named school and in related schools. Folder
inventory recognition accepts the spoken singular. The speech route records audio delivery,
and the browser labels the playback state.

Release `0736a8f204b0481f` passed 69 regression tests and seven replay turns, including four
questions read from the live receipts. The deployed browser API verified the revised layout
flag, singular folder routing, active ZIP listing, cross-school associations, and a 39-second
summary WAV with a delivery receipt. The replay did not exercise a physical microphone or speakers.
[Live-test verification](verification/live-curriculum-org-01045.json)

## Retained smoke files

- [First run results](verification/smoke-v01-results.json) and [raw observations](verification/smoke-v01-answers.jsonl).
- [Second run results](verification/smoke-v02-results.json), [raw observations](verification/smoke-v02-answers.jsonl), and [upstream HTML report](verification/smoke-v02-report.html).
- [Clean smoke results](verification/smoke-v040-results.json), [raw observations](verification/smoke-v040-answers.jsonl), and [upstream HTML report](verification/smoke-v040-report.html).

## 0.10.46 syllabus and publication

In the owner’s 0.10.45 test, the standalone progression question fell through to passage
retrieval, the PDF request returned a Markdown outline without arXiv references, and the
combined request started publication before generating a syllabus. The updated progression
route uses the selected catalog and flowchart. A syllabus request sends the course title and
topics to arXiv, checks the returned metadata for topical relevance and recency, and puts the
cited preprints and reading exercises in the requested PDF. Empirical figures are reserved for
the source excerpts to avoid changing a study's reported quantities in the teaching examples.
A combined publication request
passes the newly generated file to the existing GitHub commit and readback code. The release
verification records live arXiv retrieval and an isolated simulation of GitHub writes.

## 0.10.47 syllabus publication continuity

The owner’s 0.10.46 test produced a readable three-page PDF with research exercises and four
arXiv citations. The original request supplied both a display name and an explicit GitHub slug.
Publication missed the account phrasing and the slug. The follow-up mentioned a repository and
the PDF without repeating GitHub, so it fell through to general answering. The release recognizes
the slug in the creation clause and binds a follow-up upload to the pending artifact in the same
conversation and document collection. The production artifact and repository check are recorded
separately from the isolated publication replays. [Verification](verification/live-syllabus-publication-01047.json)

## 0.10.48 retail inventory and market prices

The inventory dashboard route identifies inventory workbooks before generic archive comparison.
It reads typed values and locators from each workbook, compares unique product specifications,
and reports the recorded selling price, cost, and stock. ShopMetro results carry their observed
time and product-level links. Exact specification matches contribute to the price benchmarks.
Approximate offers and failed lookups are visible in the dashboard. A refresh updates a separate
market snapshot so the original generated artifact remains reproducible. The live test checks
the workbook inputs, the current market lookup, and the dashboard from the same request.

## 0.10.49 retail expansion follow-up

The live inventory rerun produced a new artifact. Its expansion follow-up fell into the inventory
route and returned a second inventory dashboard. The expansion intent now runs first. It adds
structured branch profiles and can reuse the earlier matched inventory after checking both source
fingerprints. The dashboard displays the geographic distribution by directory region, a staffing
and operating-cost scenario, and current public references with their scope. Regional supply
coverage and speculative calculations are kept distinct from actual market evidence.

### December 5, 2026 live test and cleanup

The owner’s two prompts produced separate inventory and expansion dashboards. The inventory
dashboard read 1,555 7-Eleven rows and 1,395 Mighty Mart rows. It matched 1,116 pairs and
flagged 718 rows as unmatched or uncertain. Three pairs were checked against workbook price
and stock cells. The public sample returned two exact and six approximate price references.
The owner’s inventory refresh advanced the price timestamp from 01:50:51 to 01:52:07 PHT.

The expansion follow-up reused the identical comparison after checking both workbook
fingerprints. It added 88 fictional branch profiles, with 48 in Luzon, 26 in Visayas, and 14 in
Mindanao. Independent browser verification confirmed 13 profiles under the Ilocos filter and
tested the Beverages filter. Changing the scenario from two Standard stores with 12 staff each
to three Kiosks with eight staff each kept headcount at 24 and changed the hypothetical monthly
payroll and electricity subtotal from ₱589,920 to ₱533,220. The expansion browser check refreshed
the public price and operating-cost timestamps to 01:58:45 PHT. Both turns have summary-audio
delivery receipts.

The two reports and two saved refresh snapshots were removed from the Pi. Both dashboard links
are unavailable, and the source ZIP checksum was preserved. The existing release stayed active.
The laptop tunnel served a fresh, stopped conversation with `ME4 Documents.zip` selected and no
requests submitted. [Verification record](verification/retail-expansion-01049.json)

## 0.10.50 Sources panel

The composer now keeps the voice, send, and stop controls. Sources handles upload, selection,
and per-file removal. Confirmation names the upload and explains that VoicePi deletes its
stored copy and search index. Selecting Remove on the active upload resets the selection to
All uploaded files. Separate files on the laptop and generated exports are outside the removal
scope.

Release `42b1b6efbeeae2be` passed 78 tests. The deployed browser test canceled removal once,
removed a disposable ZIP and document, and verified that removing the unselected document kept
the active selection. The Pi confirmed that both disposable copies and their search indexes
were gone. The ME4 and PiVox test ZIPs remained available.

## 0.10.51 Academic peer comparisons

The owner’s chart benchmark was routed to a local leadership roster. The program-discovery
question retrieved the local curriculum, and the arXiv request did not resolve its spoken topic.
Comparisons with peer universities now check public institutional evidence without a web-search
keyword. For the same workflow, program-discovery requests look up comparable degrees and the
arXiv route handles the spoken source and topic together. The local ZIP route also distinguishes
a file found on disk from an upload in Sources.

The exact prompts were replayed. The academic comparison used the fictional UAI chart and
official pages from UT San Antonio and UT Austin. The chart documented four schools and 13
department-chair roles. The comparison identified academic responsibilities to clarify and
explained the data needed for a staffing judgment. The program lookup cited official pages
from the University of the Visayas, Tennessee Knoxville, and Florida International University.
The arXiv query found one verified preprint from the preceding year. The ordinary web search
was limited on the Pi, so the comparisons used live official pages from the topic-matched
source directory. No local copy of `ME4 Documents.zip` was found in the Pi’s Documents folder.

## 0.10.52 Local folders and multi-part research

The live test exposed two distinct issues. The ZIP was absent from Documents, and the ZIP route
returned before any later tasks ran. An explicit search for the existing `me4` folder also fell
through to general answering. The new route finds named folders and archives within the requested
Pi directory. A combined request can use an unambiguous unpacked folder after reporting the
missing archive. A ZIP inventory request still requires the archive itself.

The local selection supplies the original file bytes to the chart and curriculum readers and
stays available for follow-up turns. Each subtask records its outcome. The originality step can
reuse the official program pages found earlier in the request. Curriculum evidence limits are
listed per outcome when requested. The staged replay located all six files and completed the
five subtasks without populating Sources. Release `9c19dda5c4edab54` passed 81 regression tests.
The deployed replay repeated the missing-ZIP check, returned the six-file folder listing, and
completed all five subtasks from the on-disk files. It produced two evidence tables and left the
upload directory and Sources selections intact.

## 0.10.53 Home folder and per-file BM25 verification

The curriculum audit now cites course descriptions and states what they establish about
intended coverage and assessed outcomes. It no longer reports word matches as curricular
coverage. The originality comparison recovered all three verified public programs and stated
what evidence would be needed to trace the local curriculum's provenance. The deployed
academic replay answered all five subtasks.

The six ME4 documents moved from `/home/loreenanne/Documents/me4` to
`/home/loreenanne/me4`. SHA-256 matched for all six files before and after the move.
With no upload selected, the deployed replay located the folder and used SQLite FTS5 BM25
without semantic fallback to verify all six answers. It checked the branch name, both exact
inventory cells, the flowchart legend, minimum internship hours, and the NLP & Speech chair.
The replay also verified direct access to the relocated org chart PDF and farewell handling.
Release `f11c9e07a4ee61de` passed 82 tests.

## 0.10.55 Public questions after local BM25

The owner's first benchmark verified all six ME4 file answers. The following eight public
questions returned no verified answer. The Pi receipts showed that the first new question
inherited the local folder. The seven later questions reached general answering without that
folder. BM25 was scoped to the original request. The failures came from local routing and
the lack of source discovery for self-contained public questions without search wording.

Release `92847d5ebada480b` passed 85 tests. The live service replay answered all six BM25
questions and all eight subsequent questions in a single conversation. It checked the Pi clock
and time zone, cited a film plot and the vocal group's recognition, used the USGS earthquake
catalog, verified the officeholder and a dated exchange quote, and returned the official WYD
website link. A separate staged test forced an exchange-provider timeout and retrieved a dated
cross-rate from the European Central Bank. The pastoral letter replay downloaded the publisher's
23-page English PDF and verified the served file's SHA-256. A direct read of the local org chart
and farewell passed after the public tasks. The ME4 file hashes and Sources list matched before
and after the replay.

## 0.10.57 Named folders and unfamiliar follow-ups

The owner's second transcript exposed two local routing gaps. The locator required the
search location before the folder name. An older request also still named Documents after
the folder moved. Search now accepts both word orders and checks other configured locations
when the requested root is empty, while reporting where the match was found. A different
folder name in the regression tests verifies this behavior. The BM25 path also checks for
an explicitly labelled field under a matching identifier and includes both excerpts in its evidence.

Public follow-ups now plan search subjects from the new request and its active public source
when relevant. The publication route preserves the user's named title and verifies the downloaded
file. The exchange-rate route can use a follow-up currency clarification. The rebuilt service
passed 89 tests. The public replay could retrieve the Vatican encyclical and its PDF, resume the
currency lookup, and answer the Gladiator cast question. The accessible event pages were insufficient
to confirm the Seoul anthem during the replay. The legislative replay found historical material,
so it did not establish the current SOGIE bill stage.

The deployed conversation API replay for `81e163600bf928ca` kept the ME4 ZIP selected in the
interface. It located the actual folder from both Home and the older Documents request, verified
all six new BM25 details including both inventory cells, answered an unrelated Nobel Prize question,
and completed all five academic subtasks. A separate conversation verified the Holy See link,
asked for clarification of the ambiguous title, verified the served encyclical PDF, and resumed
the won-to-peso lookup. The six original file checksums and Sources list matched before and after.

## 0.10.58 Public tools and local replenishment analysis

The 5 December public and dashboard replay ran on `a3fe9b87cb66042a`. The final release
`ae428b90e8c812e4` passed 94 Pi tests. A same-conversation
test confirmed that interrupting a running dashboard task cancels that turn and lets the new
clock request finish. A new turn can resolve a named local folder, read its files directly, and
finish the replenishment task even with an empty Sources selection. The six ME4 source hashes
and Sources list matched before and after. Pi receipts `2382` and `2383` record the deployed
source checks, public tool replay, and turn interruption.

An independent BM25 replay found `/home/loreenanne/me4` and correctly cited the Mighty Mart
quantity, but the answer verifier missed an explicit diagram legend sentence. The final release
can return a matching definition verbatim from retrieved passages and defer ambiguous cases.
Pi receipts `2399` and `2400` verify the final release and both citations. The dashed-arrow
definition came from flowchart page 2 and quantity 109 came from `Inventory!M3`. The next
unrelated question in that conversation returned the live Dubai clock. The dashboard link
still loaded against the final release.

Quezon City’s forecast came from Open-Meteo. The named AccuWeather request disclosed that its
API key was unavailable, provided an AccuWeather link, and attributed the fallback forecast to
Open-Meteo. Dubai time and the dated EUR–PHP reference rate passed. The spoken input “Opus Day”
resolved to the official Opus Dei collection. The Friendship letter download matched the served
artifact’s SHA-256 and contained 20 pages. The Sarov replay cited two matching public articles
and reported five deaths with attribution. The news route preserves verified excerpts if synthesis
exceeds its deadline.

The operations dashboard loaded 88 simulated branches and 2,950 inventory rows. It verified
three cells per workbook. For recorded stock levels, 23 of 1,555 7-Eleven rows and none of 1,395
Mighty Mart rows were strictly below their retailer’s reorder points. Five and three rows,
respectively, were equal to their reorder points. Neither inventory names an identifier matching
a directory branch or distribution centre. Both workbooks record a simulated Metro Manila store,
30-day sales totals, and supplier lead times. Demand variability and branch-level replenishment
remain undetermined.

Browser checks covered branch search, branch format, hours and geography, and inventory retailer
and category. A hypothetical 25-unit stock threshold flagged 308 rows. Subtracting 10 units from
each simulated stock value raised that count to 562. Both counts matched an independent calculation
from the dashboard inputs. The mobile layout had no page overflow at 412 CSS pixels. The narration
endpoint returned 1,646,238 audio bytes. The browser replay used text inputs and verified generated
audio without a physical-microphone run.

## 0.10.59 Spoken names, downloads and local inventory workflows

Pi receipt `2402` verified all six files in `/home/loreenanne/me4`. The failed inventory request
had two routing gaps. The named-folder parser skipped “Pi5 directories” and a stray transcription
line. The pricing dashboard also required a Sources selection after local discovery. The same
dashboard workflow now accepts folder, archive and Sources inputs. Repeated farewells, including
“Goodbye. Goodbye.”, stop on that turn.

The deployed browser test started with Sources empty and built a fresh dashboard from 1,555
7-Eleven rows and 1,395 Mighty Mart rows. It found 1,116 unique pairs and 718 unmatched or uncertain
rows. It checked original price and stock cells for three matched pairs. SKU search, retailer and
category filters, percent calculations and the unmatched view passed. Clicking Refresh market prices
advanced the saved check time from 10:45:52 to 10:46:01 PHT. The ShopMetro sample yielded two exact
and six approximate references after refresh. The narration endpoint returned 2,477,358 audio bytes.

Both Pope Leo XIV prompts reached the readable biography through the official Vatican directory.
The slightly misheard encyclical title resolved to the sole close match in the publisher’s material.
The replay verified the Vatican PDF signature, its 47 pages and the artifact checksum. A separate
low-confidence request asked for clarification. The accented title-only reply then completed the
original download. That initial low-confidence search took 53.6 seconds during concurrent replay.

Dated news search now retrieves article text and returns complete statements if synthesis falls
back to source excerpts. Publisher metadata supplies publication dates when available. The search
feed date helps prioritize candidates. It does not supply a displayed publication date. Pi receipts
`2432`–`2434` record staging and the deployed public replay. Receipts `2448` and `2449` cover the final
date-handling update. The public replay verified that the six original hashes and Sources list matched.

## 0.10.60 Release rehearsal repairs

The transcript exposed three separate routing and verification problems. A compound BM25 row was
marked verified after one supported field. Chart analysis returned before the academic progression
analysis and omitted the flowchart source. Spoken papal ordinals and fragmented public-update
requests missed their tools. A separate sentence requesting a PDF had also been folded into the
document title, and a later named download could return a text copy of a publisher page.

BM25 now verifies requested fields independently within the matching passage or row. It supports
explicit table requirements, organizational role labels and directional legend entries in retrieved
PDF text. The six-file rehearsal verified both branch fields, both price and shelf cells, the arrow
legend, the course prerequisite, the total quantity and the named officer. The combined academic
reply checked the catalog and flowchart totals and cited all three PDFs. It traced both the robotics
and generative AI prerequisite paths and identified chart-based associations as inferred.

The public replay used the microphone transcription wording for the Pope biography and the Bolton
update. VoicePi resolved the Vatican publisher title, kept the PDF format on the second request,
and summarized the same 47-page PDF by title. Rehearsals checked the forecast fallback, Dubai time,
the KRW–PHP rate, and farewell. Pi receipt `2497` contains the staged transcript replay and 97
passing tests. Receipt `2498` records the deployed health and source manifest. Live receipt `2499`
verified all six BM25 rows, checked the three evidence sources in the combined reply and generated
narration audio. Both download turns returned the same PDF checksum. The six original source hashes
and the Sources list matched before and after. The existing inventory dashboard loaded after the
update. The replay used transcripts and synthesized narration. The physical microphone and speaker
still require a live check.

## 0.10.61 Spoken curriculum, dashboard assumptions and syllabus publication

The owner's previous receipts show two distinct retail artifacts. The expansion report reused
the 1,116 matched pairs after checking both workbook fingerprints and loaded 88 fictional
branch profiles. The stored artifacts had no manual market refresh receipts or saved requested
starting assumptions. The syllabus turn returned a catalog PDF with no verified arXiv readings
and stopped before repository creation. Files remained available in `/home/loreenanne/me4`.

The spoken locator now accepts a named folder on the Raspberry Pi and a named curriculum inside
that folder. The requested course calculation or progression runs on the resolved source. An
explicit pause or stop-reading prefix stops browser narration and leaves the following question
available for its tool. The transcript replay returned 152 units and 51 courses, narrated the
curriculum progression, answered the Dubai clock and returned to the curriculum for AI 306.

The expansion report stores its requested starting payroll inputs before rendering the dashboard.
The deployed browser replay verified three source-cell pairs and live price refresh, advancing
the check time from 11:35:28 to 11:35:37 PHT. The fresh expansion reused the inventory comparison
and opened with ₱249,600 monthly payroll. Changing to three stores and eight staff recalculated
payroll to ₱499,200.
The syllabus search splits catalog topics into smaller arXiv queries and uses four recent preprints
in the verified AI 203 draft. The live replay checked the links in the generated PDF and located
the CNN assignment on page 2. The staged GitHub transport verified a private creation request,
commit-pinned read-back, matching SHA-256, and a collision that asked for a new name before
writing. The live research replay created a local PDF. It did not write to the user's GitHub.

Pi receipts `2546`–`2549` cover the staged replay, the prior retail audit, the deployed release
manifest and the live narration and draft checks. All 97 Pi tests passed. Original source hashes
and the Sources list matched. Physical microphone and speaker playback and a real account
publication remain release rehearsal checks.

### 5 December 2026 live release sign-off

The owner's follow-up rehearsal completed the microphone, narration and private publication
checks on 0.10.61, deployed bundle `235f88a1dc95bb1d`. Pi receipts `2552` and `2553` correlate
the microphone turns with the audio served by the Pi. The owner's browser transcript records
the first summary finishing and the second stopping before the Dubai response. The next
curriculum turn correctly returned AI 303 as the direct prerequisite for AI 306. The surprise
query used the USGS catalog, and the farewell stopped the conversation.

Both retail dashboards passed on this bundle. The [inventory dashboard](http://127.0.0.1:18797/retail/pwdCq9J_T03Q6jdGtlXp9pAlkvIFZlX0)
recorded a fresh price check from 11:35:28 to 11:35:37 PHT. The
[expansion dashboard](http://127.0.0.1:18797/retail/-6CfWkxNeB0wcHz8V1ETow940KSINPMm) reused
the inventory comparison and recalculated monthly payroll from ₱249,600 to ₱499,200.

The live AI 203 turn created a verified three-page syllabus containing four arXiv reading labs.
The same-conversation follow-up located the convolutional-network assignment on page 2.
An authenticated read confirmed the GitHub repository was private and returned the exact
6,813 PDF bytes from commit `f8646743a369509c0890de822ae2226a26bb6c7b`.
Both copies have SHA-256 `881647707c144f8ad793377d76f2e50ee0cea86789149596c0b7420094624d11`.
[Local PDF](http://127.0.0.1:18797/api/artifacts/D-nRO3mv2cpUKUDMpLH2ZyBHgNrLrG3X/AI%20203%20draft%20syllabus.pdf) · [Commit-pinned PDF](https://github.com/loreenannedeguzman/VoicePi5-AI203-Release-01061/blob/f8646743a369509c0890de822ae2226a26bb6c7b/AI%20203%20draft%20syllabus.pdf)

### 5 December 2026 release freeze

VoicePi5 0.10.61 was frozen at 11:52:28 PHT. The Raspberry Pi 5 Model B Rev 1.1 reported version 0.10.61 on the running service. The listening process’s source path resolves to `/home/loreenanne/voicepi-me4/releases/235f88a1dc95bb1d`. All 70 packaged files match that directory byte for byte, and all 65 entries in the deployed source manifest match the frozen archive. The laptop browser link returned HTTP 200.

The read-only Pi package is `/home/loreenanne/voicepi-me4/frozen/VoicePi5-0.10.61/VoicePi5-0.10.61.zip`. Its SHA-256 is `235f88a1dc95bb1df7d84b05ce5b530e000b0e05b9aa54d670c4b134990ad207`. The Pi keeps the freeze event in `logs/release-freeze.jsonl`. [Open VoicePi5 on the laptop](http://127.0.0.1:18797/) · [Frozen package](releases/VoicePi5-0.10.61.zip) · [Release manifest](verification/voicepi5-0.10.61-release.json)

### 6 December 2026 source-grounding deployment

VoicePi5 0.10.66 removed prewritten instructional material, demo-specific archive routing, bundled peer suggestions, and replay of saved PDF summaries on new requests. Short multipart questions now retrieve evidence for each part from the selected source.

All 104 Pi unit tests and seven live file checks passed. The live check used two ZIPs with identical filenames and member names in the same conversation. The cited file hashes and answers changed with the selected contents. The Pi verified all 70 frozen rollback files. The laptop browser returned HTTP 200 after cleanup. Verification fixtures were removed from Sources, and four older Pi test artifacts and temporary diagnostic files were deleted. [Deployment record](verification/voicepi5-0.10.66-deployment.json)

### 6 December 2026 calculation and embedding follow-up

The Pi's default Ollama service was running on port 11434. VoicePi uses a separate, loopback-only Ollama instance on port 11437 with its already-installed Nomic model. The dedicated `voicepi-embeddings.service` was installed as a user unit, enabled, and verified with lingering enabled for the Pi user. Two smoke-test embeddings returned 768 dimensions each. The indexing code stores normalized 256-dimensional vectors. The cold ViDoRe HR run embedded 1,099 text passages and ranked 318 queries. [Benchmark comparison](README.md#retrieval-after-restoring-embeddings)

VoicePi 0.10.71 binds arithmetic operands to source excerpts and explicit user assumptions, executes the formula, and verifies the resulting claim. If a proposed calculation treats an inferred total as a cited input, the assistant can revise its formula using the original counts. Ordinary archive questions can continue to collection-wide retrieval when a tentative file match leaves a question unanswered. The Pi passed 110 unit tests, verified the release archive hash and all 70 frozen rollback files, and served the laptop browser with HTTP 200. The final retest returned five full passes and one partial pass. It removed the four synthetic source uploads and verified that the seven pre-existing sources were still listed. [Deployment record](verification/voicepi5-0.10.71-deployment.json) · [Retest results](verification/0.10.71-retest/results.json)

### 6 December 2026 automatic playback latency

In paired Pi sessions on 0.10.71, the browser waited for the completed hosted speech response before playing it. Speech requests took 2.86–8.60 s after a verified answer was ready. Some turns spent additional time waiting for Gemini Live transcription to commit or for the Hermes provider budget to admit the answer request.

On 0.10.72, automatic playback rendered the same verified reply with the Pi’s local Flite voice. The hosted voice is available through **Read aloud**, and automatic playback can fall back to hosted synthesis if the local engine is unavailable. The two modes use separate audio caches. Across two sessions per build, median speech request time fell from 4.20 s to 0.36 s and median input-to-playback time fell from 25.09 s to 17.02 s. All six answers retained the expected facts and citations. Both interruption and stop-reading checks passed in the browser. The Pi passed 112 unit tests. The 0.10.71 archive and its deployed source manifest were verified for rollback. [Deployment record](verification/voicepi5-0.10.72-deployment.json) · [Paired browser timings](verification/0.10.72-voice-latency/results.json)
