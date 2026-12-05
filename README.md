# VoicePi

VoicePi runs on a Raspberry Pi 5. Gemini Live receives microphone audio. A dedicated Hermes Agent gateway plans tasks and uses run-scoped VoicePi MCP tools. VoicePi applies citation checks before delivering an answer. Google Gemini TTS reads the same answer shown in the conversation.

## Verified release

**VoicePi5 0.10.61 is frozen and deployed** on the Raspberry Pi 5. The running service and all 70 files in its original release archive were verified on 5 December 2026. The laptop browser link uses the authenticated SSH tunnel. [Open VoicePi5](http://127.0.0.1:18797/) · [Frozen package](releases/VoicePi5-0.10.61.zip) · [Release manifest](verification/voicepi5-0.10.61-release.json)

[Product report](PRODUCT_REPORT.md) · [Deployment guide and demo setup](DEPLOYMENT_GUIDE.md) · [Architecture diagrams](architecture.md) · [Engineering and release record](engineering.md)

VoicePi 0.10.61 recognizes spoken local folder requests without a named subdirectory, completes the curriculum request in the same turn, and routes an explicit playback interruption into the next question. The expansion dashboard preserves requested starting assumptions. The AI syllabus workflow retrieves recent arXiv readings by catalog topic and can report a verified GitHub commit checksum and the assignment page. [Pi source manifest](verification/deployed-source.json)

VoicePi 0.10.60 verifies compound BM25 questions field by field within the named file. A combined curriculum and organization-chart question can use all three PDFs and generate a spoken summary. Spoken papal ordinals, interrupted news wording and a separate PDF instruction are supported in the verified public-source flow. [Pi source manifest](verification/deployed-source.json)

VoicePi 0.10.59 can build and refresh a pricing comparison dashboard from workbooks in a named Pi folder. It accepts folder requests with a stray transcription line, verifies Vatican profiles and original encyclical PDFs, and resumes a pending download when the user confirms its title. [Pi source manifest](verification/deployed-source.json)

VoicePi 0.10.58 can use local branch and workbook records to build a replenishment dashboard with source checks, inventory filters, and separate stock scenarios. Local BM25 can cite an explicit definition from a retrieved legend. Public requests can retrieve daily forecasts, resolve a publisher’s PDF by topic, and consult readable news articles with sources retained if synthesis times out. [Pi source manifest](verification/deployed-source.json)

VoicePi 0.10.57 accepts both word orders for named folder searches. If the requested location is empty, VoicePi can look in its other configured locations and report where it actually found the folder. New public requests can use a contextual search plan, with source verification before an answer or download.

VoicePi 0.10.55 treats a local BM25 request as a single turn. Self-contained public questions can use public sources in the same conversation, and document follow-ups can still use the selected local files. Current-time answers come from the Pi clock and the installed time zone database. Exchange rates include their publication date and can fall back to the European Central Bank feed. Earthquake updates include the catalog search window.

VoicePi 0.10.53 can find a named folder at the top of the Pi’s home directory and run a file-scoped BM25 lookup with page, section, or workbook cell citations.

VoicePi 0.10.52 can locate a named folder on the Pi and read its existing files directly. Requests that combine local source discovery and analysis can continue with the matching folder when the named ZIP is absent.

VoicePi 0.10.51 can compare a selected organization chart with official university sources and look up comparable degree programs. The comparison distinguishes structural overlap from staffing levels and identifies which responsibilities the chart leaves unclear.

VoicePi 0.10.50 puts upload, selection, and removal in **Sources**. Remove deletes the upload stored by VoicePi and its search index after confirmation.

VoicePi 0.10.49 handles retail expansion follow-ups using the selected branch directory and inventory workbooks. The December 5 live test verified two fresh dashboards, inventory continuity, public refresh, and scenario recalculation. Both generated dashboards were removed after verification. [Live test and cleanup](verification/retail-expansion-01049.json)

VoicePi 0.10.48 can compare two inventory workbooks, verify Philippine public prices through ShopMetro, and deliver a searchable retail dashboard with workbook cell references and an on-demand market refresh. [Live workflow verification](verification/retail-dashboard-01048.json)

VoicePi 0.10.47 recognizes an explicit GitHub repository slug in a combined syllabus request. When VoicePi needs a repository name, a follow-up can name and create the destination while keeping the original PDF. [Live test and publication replay](verification/live-syllabus-publication-01047.json) · [Syllabus workflow verification](verification/syllabus-publication-01046.json) · [Pi source manifest](verification/deployed-source.json)

VoicePi 0.10.30 carries reference, archive-member, and infographic context across voice turns. Its related-paper search uses the selected archive paper’s topic, and its numeric queries use the original files. [Continuity replay](verification/research-continuity-01030.json) · [Pi source manifest](verification/deployed-source.json)

VoicePi 0.10.29 downloads and compares public papers with selected ZIP members, finds related papers using the local study, reads back generated infographics, and shows significance-test CSV values with blanks preserved. [Archive-to-web RAG replay](verification/mixed-paper-rag-01029.json) · [Pi source manifest](verification/deployed-source.json)

VoicePi 0.10.28 recognizes close spoken names for the selected ZIP during inventory and resumes the original request after an explicit source confirmation. [Voice transcript replay](verification/zip-selection-01028.json) · [Pi source manifest](verification/deployed-source.json)

VoicePi 0.10.27 keeps the numbering and selected entry of a paper’s bibliography across follow-ups. It verifies public PDF downloads, labels webpage downloads as text, preserves documented column counts, and exports cited paper infographics as PNG on request. [RAG replay evidence](verification/rag-followups-01027.json) · [Pi source manifest](verification/deployed-source.json)

VoicePi 0.10.26 streams large ZIP uploads to disk and can import a named ZIP from the Pi's folders. Its archive actions open presentations, display result tables, read bibliographies, generate paper infographics, and explicitly run supported Python members in isolation. [Archive action checks](verification/archive-actions-01026.json) · [Pi source manifest](verification/deployed-source.json)

VoicePi 0.10.25 added selected ZIP inventory and extraction, original abstract reads, and comparisons citing both members. [Selected ZIP checks](verification/uploaded-zip-01025.json)

VoicePi 0.10.24 added microphone reconnection, cited reading outlines, and heading-aware retrieval in selected PDFs. [Reading and voice session checks](verification/session-reading-01024.json)

VoicePi 0.10.23 added ordinary questions from selected PDFs and support for image attachments with no filename extension. The Pi passed 55 tests and replayed questions on the owner’s PDF. [Document and image checks](verification/document-reading-01023.json)

VoicePi 0.10.22 added file attachments from the terminal and browser message box. The staged Pi answered a plain Mermaid upload and the architecture document with cited source lines, and the release passed 53 Pi tests. [Terminal attachment checks](verification/terminal-attachments-01022.json)

VoicePi 0.10.21 completed the owner’s spoken Gmail-to-GitHub trial on 3 December 2026. It turned the emailed Excel workbook into a 12-section menu website, created a private repository, and committed `index.html`. The GitHub file matched the HTML saved on the Pi byte for byte. The user’s Activity panel recorded 17.8 seconds. The release passed 52 Pi unit tests and 24 regression replays. [Live trial and regression evidence](verification/github-menu-workflow-01021.json)

## Run on the Pi

The application listens on `http://127.0.0.1:8797/`. The ME4 benchmark adapter listens on `http://127.0.0.1:8000/`. Browser microphone capture needs a secure origin. Open the local Pi URL on the Pi itself or forward the port over SSH and open the forwarded localhost URL.

Open **Sources** to add ZIPs or documents, select which uploads to use, or remove an upload. **Activity** follows requests in the current browser conversation and lets you jump to their replies.

The existing PiVox service and its data have their own paths. The new deployment lives under `~/voicepi-me4` and uses separate processes, dependencies, configuration, receipts, and source releases. Access to a provider credential can be provisioned on the Pi. Keep provider keys out of source and logs.

For a project already staged as `~/voicepi-me4/current`, start the two components from separate shells.

```sh
sh ~/voicepi-me4/current/deploy/start_pi.sh gateway
sh ~/voicepi-me4/current/deploy/start_pi.sh voicepi
```

The reviewed Hermes source revision is `106dcc65a7eaadd2d320a62f5aa3fdf5d88bd013`. Its gateway requires Python 3.14. VoicePi is tested separately on Python 3.13. `deploy/configure_pi.py` writes the private configuration using a provisioned `GEMINI_API_KEY` or, when explicitly selected, the existing on-device key. Set separate environment options before launch if the operator changes models or connects a service.

To reproduce the software setup on another Pi, put this source under `~/voicepi-me4/current`, create `~/voicepi-me4/.venv`, and install [requirements.txt](requirements.txt) into that environment. Prepare the pinned Hermes checkout in `~/voicepi-me4/hermes` with `uv sync --locked --no-dev --extra mcp` and install its `aiohttp` gateway dependency. Then run `current/deploy/configure_pi.py` with the private Hermes Python and a Gemini credential supplied in the environment. The app detects Poppler, Tesseract, Bubblewrap and LibreOffice from its launch environment. Run the separate Ollama service on `127.0.0.1:11437` with the `nomic-embed-text:v1.5` model to reproduce hybrid retrieval. [Runtime connections](architecture.md)

On the current Pi, `sh current/deploy/start_pi.sh voicepi` adds the privately installed OCR wrapper when it exists. The task budget reserves capacity for verification and likely tool calls. It keeps the Google model on the observed free tier and shows waiting status in the conversation when the budget is busy.

## Source and tool workflow

- Attach a `.mmd` or `.mermaid` file, or a Markdown file with a Mermaid block, and ask “Explain this diagram.” VoicePi reads the selected diagram source and cites the lines that support its explanation. Use **Read aloud** for a typed answer.
- Add a ZIP, a local document, or several files. VoicePi indexes text with page, slide, sheet/cell, row or line locators. It combines keyword retrieval and local Nomic semantic search when the private embedding service is configured. Supported Office formats include DOCX, XLSX, PPTX, ODT, ODS and ODP. LibreOffice is needed for legacy binary Office files. Tesseract and Poppler handle OCR-dependent pages. Intake reports unsupported or unreadable members and bounds archive expansion.
- Ask questions in one voice and text conversation. Hermes can discover available sources, search and read indexed passages, open an original image, calculate, and create a downloadable artifact. A calculation receipt records the observed value. Main claims carry source roles and reference exact excerpts. A separate Hermes turn checks whether the evidence supports each claim.
- Public HTTPS and GitHub reads capture source provenance. A configured Brave key enables broad web search and Wikipedia search is available as the default discovery connector. The Python runner uses Bubblewrap, with networking disabled and the selected upload mounted read-only.
- Ask for a GitHub study reviewer by naming the public repository or its owner and listing the topics. VoicePi checks public profiles for common spoken given-name variants, reads the pinned course catalog, and downloads matched notes and code. If it asks which repository you mean, say the owner and repository name or give its link in the same conversation. The source ZIP contains the catalog, original fetched files, and a SHA-256 manifest. The guide includes worked derivations for supported topics and opens inline when requested.
- During a GitHub discovery limit, VoicePi can reuse a matching catalog commit from a successful reviewer receipt. It fetches the catalog by commit, checks its recorded checksum, downloads the linked files, and reports that it used the previous pin.
- After generating a reviewer, ask for diagrams for each topic or ask VoicePi to run the autoencoder code in the same conversation. The results show a two-epoch CPU experiment using the verified model definitions, 512 MNIST training images, and 128 held-out images. Ask for recent arXiv papers on a topic to query the live preprint feed by submission date.
- After an arXiv search, say the paper title, a distinctive part of it, or the result number in the same conversation. Ask VoicePi to summarize the paper, download its original PDF, or do both in one turn. VoicePi can carry a separately transcribed “paper” into the preceding paper request. The summary cites passages from up to 40 readable PDF pages. When a spoken title is ambiguous, pick from the listed links or supply the arXiv link.
- Set `VOICEPI_SQLITE_DATABASE` to an approved local database to enable read-only SQL. With a Google Desktop OAuth client installed privately on the Pi, open `/setup/gmail` from the loopback browser address to authorize Gmail read access. Ask for Gmail in the request when you want VoicePi to look up a subject, read a selected message, or extract a named attachment.
- To download Excel attachments and find the highest donation total, ask VoicePi to find the message by subject in Gmail and specify the attachments. Open the download links from the same conversation. VoicePi checks `.xlsx` recipient and numeric amount columns and cites the cells used in the result.
- In the same conversation, ask for the total assistance, an overview of the staff sheets, or a staff member by name. VoicePi verifies the saved attachments before inspecting their worksheets and cites the cells or sheet used.
- For a mock exam, name the Gmail subject and ask VoicePi to download the PDFs and show the exam and answer key. You can also find the email first, then ask for the exam in the same conversation. VoicePi selects from readable worked exercises or uses source definitions for completion questions. The answer key gives the PDF and page for each answer.
- Ask for the mock exam and answer key as downloadable PDFs in the original Gmail request or as a follow-up in the same conversation. Ask “Where can I find the mock exam PDF?” to get the link for that exam. VoicePi uses ReportLab for the two private downloads. Poppler preserves the original equation and table layout for exercises with identifiable question and answer boundaries.
- To generate a menu website, name a Gmail subject containing the Excel menu workbook and ask for a website featuring the menu. VoicePi reads schedules with weekday columns and meal rows. You can preview the page in the conversation or download a self-contained HTML file.
- To connect GitHub publishing, open `/setup/github` on the VoicePi loopback URL. Create a fine-grained token on GitHub for your personal resource owner, select the repositories you want to use, and set **Contents** to **Read and write**. Enter the token only on the VoicePi setup page. After creating a menu website, say “Push the website to my GitHub repository owner/repository” in that conversation. VoicePi commits `index.html` to the existing repository’s default branch and checks the committed file.
- To create the destination too, enable **Repository creation** write access on the token. Say “Create a private GitHub repository named menu,” or add “and push the website to it” after generating the site in the same conversation. VoicePi creates a private repository in the connected personal account and initializes it with a README. Keep **Contents** write access for the website commit.
- The Gmail lookup, website generation, repository creation and commit can also run from one request. For separate turns, name the Gmail subject first, then ask for the menu website in the same conversation. If the GitHub step fails, the local preview and HTML download are still available in the reply.
- A request to find a message by subject in “my email” uses the same connected Gmail account. VoicePi starts spoken requests from Gemini Live input transcriptions and records the input origin. Saying “Goodbye” ends the voice session, including when followed by a standard farewell such as “Have a great day.”
- For a ZIP summary, give VoicePi the ZIP or GitHub link, or ask it to find a GitHub link in an email by subject. “Download and extract” saves the complete ZIP and its extracted members on the Pi with SHA-256 checksums. A preview can retrieve selected members by byte ranges. A summary can cite excerpts from saved or inspected members if synthesis times out.
- Saved archives can be found by name in a new conversation. Say “Compare the paper and CSV results from the extracted PiVoxTEST files.” After download, the verified release is stored under `~/voicepi-me4/data/archives/8b2b2debaf505d1fe9e858882cfb9e3f581ba5d42b56287271d232aca5eb30ce/files/PiVoxTEST-AI221/` on the Pi. Its paper is in `papers/`, its tables in `results/`, and the HDF5 dataset in `data/N-CMAPSS/`.
- Ask VoicePi to play music from `~/Music` or open a PDF in `~/Downloads` or `~/Documents`. `VOICEPI_MUSIC_DIR` and `VOICEPI_PDF_DIRS` allow alternate local folders. The browser PDF link opens the original on the selected page. When the primary Gemini TTS model is unavailable, the app tries the alternate Gemini model with the same voice.
- Ask what is in Bookshelf, Downloads, Documents or the VoicePi workspace. Ask to read a file by name or compare two named files. The default workspace is `~/voicepi-me4/workspace`, configurable with `VOICEPI_WORKSPACE_DIR`. `VOICEPI_REFERENCE_DIRS` can override the folders used for document discovery. Ask for a summary after opening a PDF, or ask for a comparison of local files with public evidence. VoicePi opens an explicit web address directly and checks the answer against it.
- Ask a follow-up about a named file just read. VoicePi checks matching text from that file and cites its location. Spoken variations of numbered filenames are resolved against the files in the configured folders.
- Ask for the saved PiVox ZIP’s extracted files to check the local manifest and list the members. Downloads listings omit local OAuth client credentials. Ask to open a presentation to view its extracted slide text and download the original deck.
- After selecting a saved study archive, ask for the author byline, an overview of the results, the significance table, or a CSV infographic. The paper’s held-out case and calculations over the CSV folds are reported separately. Ask for related papers or future research paths to use the study title for a Crossref lookup and cite the available records.
- After opening a PDF, ask for a numbered paragraph or one of its sentences. VoicePi cites the paragraph and PDF page. If a web search breaks after an incomplete subject phrase, the next short phrase can complete it.
- After a web search, ask “Open it,” “Open the second result,” or “Summarize that document.” VoicePi keeps the verified links in that conversation and asks you to choose when multiple results fit. Opening or summarizing the selected source fetches it for fresh citations.
- Ask “Download it” to get a browser download link for the active document. From a Wikipedia result VoicePi looks for a title-matched public PDF. A direct link lets you choose the exact copy. When the document is a web page, VoicePi can save a labeled text copy. Summaries use the document body, including OCR text from supported scanned PDFs.
- A simple summary request can reuse a previously verified answer when the PDF digest matches. During a model outage, an uncached PDF can return selected passages with page citations. After VoicePi offers an official declaration, ask it to open that declaration to verify and link the publisher’s page.
- After finding the saved PiVoxTEST collection, ask “What were the main findings?” by naming the paper, or ask “How big is the dataset?” VoicePi checks the extracted originals. A file named directly for read-aloud can use local speech for the displayed text, including longer readings. When the browser requires a playback gesture, a player appears under the reply.
- Gemini Live keeps the spoken language in the transcript. The conversation supports Spanish for basic exchanges such as “¿Hablas castellano?” and uses the configured Aoede voice for supported Spanish replies.
- For on-device speech, the Pi needs FFmpeg with the Flite filter for English and `espeak-ng` for Spanish. VoicePi can also use a privately installed Piper model. The current Pi uses a private eSpeak NG installation under `~/voicepi-me4/runtime/espeak/`.
- Gemini uses the configured Aoede voice with a conversational delivery style. Direct reads of up to 2,400 characters can use Gemini in full. Longer reads and requests that hit hosted speech limits use the on-device voice. [Gemini speech style documentation](https://ai.google.dev/gemini-api/docs/speech-generation)
- The conversation shows exact citations and file downloads. The service records completed turns under its own data directory. Press **Stop** to stop a pending request or audio, or speak a correction while listening.

## Attach files from a terminal

From the VoicePi source directory on the laptop, with the SSH tunnel open, run:

```powershell
python -m voicepi.cli --port 18797 --file architecture.md "Explain the Mermaid diagrams in this file."
```

Use port 8797 when running the command on the Pi. Repeat `--file` to ask about several files together. For a follow-up, use the printed `--collection` and `--conversation` IDs. The terminal prints the answer and source locations. Use `--json` for the full answer and evidence record.

## Benchmark

Use the upstream [ME4 benchmark](https://github.com/airimonda/me4-rag-bench/tree/eef79dd7a35edd1df27b7f8884e28c5a8e9754fc). Its `/ingest`, `/retrieve`, and `/answer` endpoints use VoicePi's actual retrieval and answer verification. The `gold` and `web` modes use only supplied sources. Benchmark file paths are confined to `CRB_DATA`. Returned IDs identify pages, and benchmark responses use the allowed JSON protocol, so measured first-token time equals completed response time.

```sh
export CRB_DATA="$HOME/voicepi-me4/benchmark-data"
export CRB_CONFIG_DIR="$HOME/voicepi-me4/benchmark-config"
export CRB_RUNS="$HOME/voicepi-me4/benchmark-runs"
cd ~/voicepi-me4/benchmark
../.venv/bin/python -m crb fetch --dev
../.venv/bin/python -m crb run --smoke --no-judge --student voicepi
```

The dev run is a protocol and regression check. Use official datasets and judge credentials for a comparable score. Gemini native calls bypass the OpenRouter token proxy and the benchmark reports token cost as unmeasured for those calls.

For a public pack retrieval-only check, run [measure_retrieval.py](deploy/measure_retrieval.py) using the upstream `crb` package on the Python import path. It measures the actual adapter with upstream nDCG and recall functions and reports the installed vector count and ingest warnings. [Engineering record](engineering.md)

## Product report and post-benchmark deployment

1. Record the benchmarked VoicePi release and source bundle, corpus and query counts, retrieval and answer modes, judge settings, and the observed accuracy and latency. Save the raw run alongside the report. Record cost as unmeasured when the model provider did not report it. The [engineering record](engineering.md) maps current test evidence to report sections.
2. Stage the release selected for deployment under the Pi’s `current` path. Use the setup and launch instructions above to provision the Pi’s private model configuration, run Hermes and VoicePi, and connect the local embedding service. Keep the [deployed source manifest](verification/deployed-source.json) and recorded benchmark release identity with the deployment handoff.
3. Configure boot-time startup for the local services, then cold-boot with the laptop disconnected. Use the Pi browser, microphone, and speaker to verify the greeting, a spoken question with a cited answer, audible playback, and “Goodbye.” Record that acceptance result separately from benchmark scores. Boot-time startup and this physical test are pending.

The [agent guide](agent.md) describes the product capabilities. The [architecture](architecture.md) shows the Pi-hosted services, the laptop test path, and the external service connections.

## Tests

```sh
cd ~/voicepi-me4
PYTHONPATH="$PWD/current" .venv/bin/python -B -m unittest discover -s current/tests -v
```

The local test suite covers archive limits, mixed-format extraction, stable page IDs, transactional ingest, benchmark scope, citation and semantic rejection, tool authorization, and the upload-to-answer HTTP path with deterministic model responses.

### Optional autoencoder experiment runtime

On the Pi, the experiment uses a separate CPython 3.13 environment at `~/voicepi-me4/runtime/study-python`. The tested ARM64 setup used the CPU PyTorch 2.8.0 wheel. Bubblewrap mounts the private environment and checksum-verified MNIST input directory read-only, with networking disabled. The regular VoicePi Python environment has its own dependencies.

```sh
cd ~/voicepi-me4
python3 -m venv runtime/study-python
PIP_CONFIG_FILE=/dev/null runtime/study-python/bin/python -m pip install --index-url https://pypi.org/simple --only-binary=:all: 'torch==2.8.0'
```

On first use, VoicePi retrieves the public MNIST image files when public access is enabled. Later runs can use the verified copies in `runtime/study-data/mnist`.
