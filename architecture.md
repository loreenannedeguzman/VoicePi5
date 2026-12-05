# VoicePi architecture

VoicePi’s runtime, data, and retrieval run on the Raspberry Pi 5. All service ports shown bind to the Pi's loopback interface.

## Browser and audio deployment

```mermaid
flowchart LR
    subgraph Laptop["Laptop used in validation"]
        LaptopAudio["Laptop microphone and speaker"]
        LaptopBrowser["Browser · localhost 18797"]
        LaptopTerminal["Terminal client · localhost 18797"]
        LaptopAudio <-->|"Capture and playback"| LaptopBrowser
    end
    subgraph Unit["Raspberry Pi 5"]
        PiAudio["Pi-connected microphone and speaker"]
        PiBrowser["Pi browser · localhost 8797"]
        Service["VoicePi · loopback 8797"]
        Process["Local Hermes, embeddings, files and indexes"]
        PiAudio <-->|"Capture and playback"| PiBrowser
        PiBrowser <-->|"HTTP and WebSocket"| Service
        Service <--> Process
    end
    LaptopBrowser <-->|"Authenticated SSH port forwarding"| Service
    LaptopTerminal <-->|"Upload, submit and read answer over SSH tunnel"| Service
    Unit <-->|"HTTPS when required"| Cloud["Gemini, Gmail, GitHub, Crossref and public web"]
```

VoicePi5 0.10.61 is deployed from the frozen source bundle `235f88a1dc95bb1d`. The service on the Raspberry Pi 5 was verified on loopback port 8797, and the laptop browser route was verified through the authenticated SSH tunnel on port 18797. The owner used the laptop microphone and speaker during the release rehearsal. [Open VoicePi5 on the laptop](http://127.0.0.1:18797/) · [Frozen release manifest](verification/voicepi5-0.10.61-release.json) · [Deployment instructions](DEPLOYMENT_GUIDE.md)

After the user starts the microphone, the browser keeps capture available when a voice WebSocket
disconnects. It reconnects with the same conversation and current selected source. A farewell or
the microphone button ends capture and clears pending reconnects.

Numbered references from a selected archive retain the collection, source member, original number, and evidence location in conversation state. A later reference action resolves against that list or the selected entry. Public acquisition checks the cited link or matches the publication title in a public catalog, then verifies the downloaded title against the PDF text. A saved webpage has a separate text format and receipt. The infographic exporter uses one set of cited passages for HTML and for the optional PNG.

Archive selection compares canonicalized filenames before looking for a close transcription match. Approximate matching applies to read-only inventory when the current upload is the unique close match and its numeric identifiers agree. A mismatch can offer the selected upload. Confirmation resumes the original request only in the same conversation with that collection still selected.

For a public-paper comparison, the runtime resolves the local archive member and public title independently. It saves the verified PDF and supplies page evidence from both documents. If synthesis is unavailable, it presents labeled passages from the two sources. Related-paper search uses the local paper title, while significance-table values come directly from the original CSV. Infographic readback refers to the generated findings and their page citations.

An archive turn can resolve each named member across spoken spacing and separators. A clarification preserves the comparison request while the conversation and collection match. Web and arXiv searches can derive a topic from a verified local paper. GitHub publication resolves the generated infographic by conversation and collection, verifies its stored checksum, and passes those bytes to the existing authenticated commit and readback path.

Archive follow-ups carry the original member paths observed in the current collection. A results question reopens the referenced paper. Slide-specific rendering filters extracted passages by the requested slide before selecting evidence for HTML and PNG. A combined infographic and publishing request hands the newly generated artifact to the publisher and retains the preview if the publish step fails.

Literature lookup retains the set of matched public sources. Acquisition keeps a verified PDF and a readable abstract as distinct results. A comparison uses the selected local paper and the retained public set. Saving the PDFs requires a download request. A results CSV uses numeric grouping for its infographic, and GitHub readback links to the repository from a confirmed publication receipt.

A bibliography availability check verifies candidate PDFs in parallel under a shared deadline. The comparison renderer passes local and public evidence into the artifact manifest. GitHub uses the connected account to resolve a short repository name and derives an existing-repository upload path from the generated HTML’s hash. The commit is checked against the saved artifact bytes.

A named local read or a scoped Bookshelf summary can resolve outside the selected ZIP. Music inventory runs directly against the configured folder. When the user explicitly requests repository creation and delegates naming, VoicePi derives a stable name from the artifact filename and checksum. A current-research comparison filters the public catalog by publication date and checks topical matches before comparing source excerpts.

An arXiv result keeps its versioned record, verified byline, and selected PDF together within the conversation. PDF follow-ups may read the saved bytes after checking their checksum. Explicit comparisons resolve an arXiv title independently from the local ZIP member. A close spoken variant can use the active paper when it uniquely matches the short name among the search results.

A completed comparison retains its checked answer, source citations, and collection for reuse in later turns. The infographic renderer can use that evidence directly. A GitHub destination clarification retains the requested artifact in the same conversation and collection so the eventual upload can verify its bytes.

Single-paper downloads and batches share PDF resolution for scholarly records. Once the PDF title is verified, the selected source retains the saved file identity and checksum. The next summary can read those verified bytes even when the publisher page is unavailable.

Scholarly references resolve against the ordered search results by title or explicit number. A clarification retains the pending question for a subsequent number response in the same conversation and collection. The author route uses scholarly metadata, and a repository abstract stays distinct from a full PDF.

Document research resolves the local source before querying a catalog. A comparison either uses a specified public source or discovers a related paper from the verified local document. A one-paper comparison prefers the accessible original and reports when it can use only the abstract. Both sides provide their own citations. A DOI can be resolved through its registered title and publisher links.

## Task and evidence flow

### Verified research-to-publication workflow

```mermaid
sequenceDiagram
    actor User
    participant Browser
    participant Pi as VoicePi on Raspberry Pi 5
    participant Local as Pi documents and index
    participant Research as arXiv
    participant GitHub
    User->>Browser: Request a cited syllabus and private publication
    Browser->>Pi: Submit turn and selected source scope
    Pi->>Local: Resolve the named folder and course entry
    Local-->>Pi: Catalog text and page references
    Pi->>Research: Search for recent readings by course topic
    Research-->>Pi: Paper metadata and abstracts
    Pi->>Pi: Generate and validate PDF with assignments
    Pi->>GitHub: Create the requested private repository and commit PDF
    Pi->>GitHub: Retrieve the file at its commit SHA
    GitHub-->>Pi: Committed PDF bytes
    Pi->>Pi: Compare downloaded and generated SHA-256 values
    Pi-->>Browser: Local PDF, commit-pinned link and matching checksum
```

The live AI 203 rehearsal used the named local ME4 folder, four arXiv preprints and a private repository. The publication receipt binds the artifact checksum to its immutable GitHub revision. [Frozen release manifest](verification/voicepi5-0.10.61-release.json) · [Product report](README.md)

VoicePi implements its own retrieval-augmented generation pipeline. VoicePi extracts and indexes
documents, controls the selected sources, retrieves evidence, and checks citations. Ollama supplies
local embeddings. Hermes coordinates reasoning and verification with the configured Gemini model.

An attachment becomes the active source for ordinary content questions. VoicePi reads short PDFs
in page order and uses indexed retrieval for larger documents. PDF extraction checks whether
plain text restores words that layout extraction joined. A dotted section number, when supplied,
limits the evidence to that heading and its continuation pages. Citations identify physical PDF pages.
Outline requests draw on pages across the selected PDF. When a longer PDF answer comes back
unverified, VoicePi can look for a matching heading in the original PDF and read the prose that follows it.

Raster uploads can be recognized by their file signatures when their names have no extension.
VoicePi keeps the original bytes and uses bounded overview and detail views for large images.
Image observations cite the original digest. Mermaid text and Markdown diagrams keep their line citations.

```mermaid
flowchart TB
    Browser["VoicePi browser client<br/>Pi localhost or laptop SSH tunnel"]
    Terminal["VoicePi terminal client<br/>local files and question"]
    subgraph Pi["Raspberry Pi 5 · VoicePi"]
        API["VoicePi HTTP service · 8797<br/>turn state, uploads, citations and downloads"]
        Audio["Gemini voice bridge<br/>PCM input and input transcript only<br/>records microphone origin for task turns"]
        Session["Local session controls<br/>mic ready, welcome and farewell"]
        Speech["Speech output<br/>fixed cue pair and reply audio"]
        LocalVoice["On-device speech output<br/>English Flite, Spanish eSpeak NG, optional Piper"]
        Media["Local music and PDF reader<br/>music folder, PDF folders and uploads"]
        Route["Source routing by VoicePi<br/>open PDF, local folders, saved archives and web"]
        WebContext["Public source context<br/>verified results and selected source per conversation"]
        PublicDoc["Public document reader<br/>PDF discovery, body extraction and checked downloads"]
        Reviewer["GitHub study reviewer<br/>pinned catalog, selected PDFs and notebook source<br/>worked derivations and verified bundle"]
        PendingReview["Pending reviewer in the current conversation<br/>requested topics and preview preference"]
        StudyFollow["Study follow-ups<br/>conversation topic list, diagrams and execution reports"]
        Papers["arXiv paper follow-up<br/>title fragment or result number, verified versioned PDF<br/>page passages and original download"]
        Torch["Isolated study runner<br/>CPU PyTorch and read-only verified MNIST"]
        NamedFiles["Named file reader<br/>local documents and PowerPoint text<br/>per-conversation source for follow-ups"]
        WholePDF["Whole-PDF overview<br/>verified summary receipts or cited page samples"]
        Extract["Archive and format reader<br/>Office XML, pypdf, CSV, HTML, Mermaid and code<br/>Poppler + Tesseract for OCR"]
        RemoteZIP["Public ZIP acquisition<br/>release assets, ZIP member extraction and receipt"]
        SavedZIP["Pi archive store<br/>full ZIP, extracted files and SHA-256 manifest"]
        Study["Saved-study follow-ups<br/>verified bylines and slides, CSV calculations and infographic"]
        LocalIndex["On-demand local reference index<br/>Pi documents and extracted files"]
        Index["Local SQLite document/source indexes<br/>separate interactive and benchmark stores<br/>FTS5 keyword ranking and dense vectors"]
        Embed["Local Ollama · 11437<br/>Nomic Embed Text v1.5"]
        Answer["Answer and evidence checks<br/>source IDs, exact quotes and receipt readback"]
        Hermes["Hermes Agent gateway · 8647<br/>task planning, tool selection and verifier turns"]
        MCP["VoicePi MCP server · stdio<br/>run-scoped capability calls"]
        Tools["Tool implementations<br/>source search/read/vision, calculator,<br/>Bubblewrap Python and artifact writing"]
        Mail["Gmail adapter<br/>read-only REST calls and private refresh token"]
        MailBooks["Gmail Excel workflow<br/>exact subject, original attachments,<br/>recipient totals and worksheet cells"]
        MailExam["Gmail PDF exam workflow<br/>selected message, original PDFs,<br/>worked exercises and page-cited answer key"]
        MenuSite["Gmail menu website<br/>selected XLSX workbook, meal schedules,<br/>worksheet citations and static HTML"]
        GitHubPublish["GitHub repository creation and website publishing<br/>private Pi credential, explicit repository,<br/>commit and byte verification"]
        ExamPDF["Exam PDF export and lookup<br/>conversation's assembled exam, checked source bytes and PDFs<br/>Poppler excerpts and ReportLab PDF generation"]
        MailFiles["Private attachment and exam export store<br/>conversation-scoped browser download"]
        MailFollow["Workbook follow-ups<br/>reconciled totals, staff headers and named records"]
        LocalDB["Optional registered SQLite file<br/>read-only SELECT"]
        Receipts["VoicePi data<br/>input hashes, answer receipts and artifacts"]
        Adapter["ME4 HTTP adapter · 8000<br/>health, ingest, retrieve, answer"]
        Runner["Upstream CRB runner on Pi<br/>ViDoRe and CRAG files"]
    end

    subgraph Google["Google services"]
        Live["Gemini Live · 3.8 Live<br/>microphone interpretation and utterance capture"]
        Model["Gemini task model<br/>3.5 Flash Lite via Hermes"]
        TTS["Gemini speech · Aoede<br/>3.8 Flash-Lite TTS or 2.5 Flash Preview TTS"]
        OAuth["Google authorization<br/>desktop loopback consent"]
        Gmail["Gmail API<br/>subject search and selected message reads"]
    end

    Person["User"] -->|"Speech or typed question"| Browser
    Person -->|"ZIP or files"| Browser
    Person -->|"File paths and question"| Terminal
    Browser -->|"Cited answer, artifact or WAV playback"| Person
    Sources["Optional authorized network sources<br/>public HTTPS and GitHub"]
    CourseFiles["Public course files<br/>GitHub API and linked Google Drive PDFs"]
    ArXiv["Public arXiv<br/>Atom metadata and original PDFs"]
    Literature["Crossref public HTTPS<br/>bibliography and available abstracts"]
    Browser -->|"Typed text and uploads"| API
    Terminal <-->|"Uploads, selected collection and cited answer"| API
    Browser <-->|"Local WebSocket · PCM and transcript"| Audio
    Audio <-->|"Streaming PCM, transcript and immediate acknowledgment"| Live
    Audio -->|"Ready event and completed farewell transcript"| Session
    Session -->|"Listening cue or close microphone stream"| Browser
    Session -->|"Supersede active turn and record farewell"| API
    Session --> Speech
    Audio -->|"Recognized user turn"| API
    API --> Extract --> Index
    API <-->|"Track lookup, PDF page and exact sentence"| Media
    Media -->|"Opaque track or page URL via API"| Browser
    API -->|"ZIP summary request"| RemoteZIP
    Mail -->|"Selected message link"| RemoteZIP
    RemoteZIP <-->|"HTTPS or byte ranges"| Sources
    RemoteZIP -->|"Extracted member citations"| Answer
    RemoteZIP -->|"Full archive and per-file checksums"| SavedZIP
    API --> Route
    API -->|"Repository-based study guide request"| Reviewer
    Reviewer <-->|"Verify public profile and catalog, then fetch sources"| CourseFiles
    Reviewer <-->|"Keep or resume the request when source details are clarified"| PendingReview
    Reviewer -->|"Verified HTML and source ZIP"| Receipts
    Receipts -->|"Verified catalog commit and checksum during GitHub discovery limits"| Reviewer
    Reviewer -->|"Preview and download links"| API
    Reviewer -->|"Selected topics and source ZIP receipt"| StudyFollow
    API -->|"Diagram or notebook follow-up"| StudyFollow
    StudyFollow -->|"Verified model definitions and bounded test"| Torch
    Torch -->|"Measured errors and reconstructions"| StudyFollow
    StudyFollow -->|"Sandboxed visual previews and downloads"| API
    API <-->|"Topic-filtered newest-first HTTPS query"| ArXiv
    API -->|"Keep the verified result list"| WebContext
    WebContext -->|"Resolve the title or continue a separately transcribed paper reference"| Papers
    Papers <-->|"Official title lookup or versioned PDF"| ArXiv
    Papers -->|"Page citations and PDF checksum"| Receipts
    Papers -->|"Cited overview and download"| API
    Media -->|"Current PDF path and page"| Route
    Route -->|"Inventory or reference discovery"| LocalIndex
    Route -->|"Find archive by name"| SavedZIP
    Route -->|"Resolve spoken filenames"| NamedFiles
    NamedFiles -->|"Read, compare or recheck cited text"| Answer
    NamedFiles -->|"Slide text and verified original download"| API
    SavedZIP --> LocalIndex
    SavedZIP -->|"Verified PDF, PPTX, CSV and other readable members"| Study
    Study <-->|"HTTPS search by observed title"| Literature
    Study -->|"Local evidence and literature for research directions"| Answer
    Study -->|"Original presentation or calculated infographic"| API
    SavedZIP -->|"Verified members, final paper and dataset size"| Answer
    Route -->|"Open-PDF summary"| WholePDF --> Answer
    Route <-->|"Explicit link, source re-fetch or web search"| Sources
    Route <-->|"Store verified candidates and resolve follow-up references"| WebContext
    Route -->|"Download or whole-source overview"| PublicDoc
    PublicDoc <-->|"Public HTTPS file and title-based PDF search"| Sources
    PublicDoc -->|"Page text, OCR and ordered source passages"| Answer
    PublicDoc -->|"Verified browser attachment"| Receipts
    Receipts -->|"Download by an opaque link"| API
    Route -->|"Observed public excerpts"| Answer
    LocalIndex -->|"Bounded local passages"| Answer
    Index <-->|"On-device embeddings"| Embed
    API --> Answer
    Index -->|"Selected source passages"| Answer
    Answer <-->|"Budgeted draft and verifier runs"| Hermes
    Hermes <-->|"Model requests and tool decisions"| Model
    Hermes <-->|"MCP tool calls and results"| MCP
    MCP <-->|"Loopback HTTP with current turn scope"| API
    API <-->|"Dispatch and evidence registration"| Tools
    Tools <--> Index
    Tools <-->|"Read-only queries"| LocalDB
    Tools <-->|"Read when configured and allowed"| Sources
    Browser <-->|"Setup page and loopback callback"| API
    Browser <-->|"Read-only account consent"| OAuth
    API -->|"Validate callback and exchange code"| Mail
    Mail <-->|"Token exchange and refresh"| OAuth
    Tools -->|"Only with per-turn Gmail permission"| Mail
    Mail <-->|"GET only"| Gmail
    API -->|"Explicit Gmail Excel request"| MailBooks
    API -->|"Subject lookup or in-session mock exam request"| MailExam
    MailExam <-->|"Selected message and attached PDFs"| Mail
    MailExam -->|"Checked original PDFs"| MailFiles
    MailExam -->|"Inline questions and answer key"| API
    MailExam -->|"Source coverage and PDF page evidence"| Receipts
    API -->|"Gmail menu website request"| MenuSite
    MenuSite <-->|"Selected message and Excel attachment"| Mail
    MenuSite -->|"Source digest and checked HTML checksum"| Receipts
    MenuSite -->|"Static HTML file"| MailFiles
    Browser -->|"Authorize GitHub through local setup"| GitHubPublish
    API -->|"Explicit website commit request and repository"| GitHubPublish
    API -->|"Explicit private repository creation"| GitHubPublish
    MailFiles -->|"Verified HTML from the current conversation"| GitHubPublish
    MenuSite -->|"Newly generated HTML in one combined request"| GitHubPublish
    GitHubPublish <-->|"Authenticated HTTPS · repository creation, contents and commit"| GitHubWrite["GitHub REST API"]
    GitHubPublish -->|"Verified commit and source checksum"| Receipts
    MailExam -->|"Same numbered questions, answers and source hashes"| ExamPDF
    API -->|"Export exam or answer key as PDF"| ExamPDF
    MailFiles -->|"Saved source PDFs and checked existing exports"| ExamPDF
    ExamPDF -->|"Separate exam and answer key files"| MailFiles
    ExamPDF -->|"Export receipt and download links"| API
    MailBooks <-->|"Selected message and attachment bytes"| Mail
    MailBooks -->|"Checked originals"| MailFiles
    MailFiles -->|"Download with conversation header"| Browser
    MailFiles -->|"Sandboxed menu preview with a private URL"| Browser
    MailFiles -->|"Current conversation attachment set and hashes"| MailFollow
    API -->|"In-session workbook follow-up"| MailFollow
    MailFollow -->|"Cited total, sheet description or row"| API
    MailFollow -->|"Cell-level evidence"| Receipts
    MailBooks -->|"Worksheet-cell evidence and totals"| Receipts
    MailBooks -->|"Cited result"| API
    Tools -.->|"Selected original image via Hermes"| Hermes
    API -->|"Welcome, farewell or verified answer"| Speech
    Speech <-->|"Gemini first"| TTS
    Speech <-->|"Long named reads or hosted speech failure"| LocalVoice
    Speech -->|"WAV response"| API --> Browser
    Answer --> Receipts
    Tools --> Receipts
    Runner --> Adapter
    Adapter -->|"ViDoRe ingest and retrieval"| Index
    Adapter -->|"Document retrieval or supplied gold/CRAG context"| Answer
```

The answer service resolves evidence IDs against observed sources, checks the quotes against the stored text, and asks a separate Hermes turn to verify support for each claim. The application releases the checked text to the browser and uses the same text for speech. Tool progress travels through turn state and the browser's polling path. Source text and provider responses do not grant tool authority.

The browser shows the conversation and task activity. The activity panel reflects the job stages and timing returned by the service for requests on that page. Sources holds upload, selection, and removal. Removing an upload deletes its indexed passages and vectors and the copy stored in the upload directory. The indicator uses four states. Connection or playback errors appear in the conversation.

Academic peer comparisons and requests for comparable degree programs can infer a need for public evidence. Public searches discover candidate university pages. If they yield too few usable pages, a topic-matched directory supplies additional official URLs. VoicePi reads the official pages at request time and uses those passages alongside the selected documents. The directory stores links and topic labels.

When the microphone session becomes ready, the browser displays the fixed greeting and requests its WAV. VoicePi dispatches completed transcriptions and acknowledges Gemini tool calls promptly while the task runs independently. A standalone farewell cancels active work and releases the microphone. Both greeting and farewell use the configured voice. The app tries a second Gemini TTS model when its primary model is unavailable.

Local music commands and PDF navigation run directly in VoicePi after transcription. Track streams and original PDF links use opaque URLs generated for the completed turn. The browser lowers the track during speech and restores the chosen volume afterward. A sentence readout supplies observed page text to the conversation before generating audio. PDF and other local documents also enter the retrieval path for evidence-based analysis.

VoicePi binds a request for an overview to the open PDF and gives Hermes bounded excerpts from across that file. The answer cites multiple pages. Web searches can use an open document's public link to resolve an approximate title. Web-only requests use fetched public evidence. Local and web comparisons use both sources, and saved archive comparisons that name the paper and CSV use both file types. Gemini Live preserves the spoken language before passing the turn to VoicePi.

Saved archive follow-ups keep their source in conversation state. VoicePi checks the local member list against the manifest and reads the final paper for its abstract and findings. It checks the extracted HDF5 file before reporting its on-disk size. Named local reads return text with line or page citations. A numbered PDF paragraph adds its paragraph and page locator. The PowerPoint preview shows extracted slide text and provides the original deck. The browser offers an audio control when autoplay requires a gesture.

Study follow-ups read from the active archive and recheck file hashes. The author and presentation routes use the original paper and deck. The results route keeps the paper’s findings separate from grouped CSV calculations and checks whether p-values are present. The infographic is calculated from the CSV and served as an HTML attachment. The literature route uses the local title to retrieve Crossref records, with abstracts where available. Research directions can use verified local and external records in a bounded Hermes run. If synthesis is unavailable, the fallback labels its proposed experiments and cites the local results and the literature records.

VoicePi ties a reusable PDF summary to the digest in its verified receipt. If the model fails on a PDF without a verified summary, VoicePi can cite exact passages from its page samples. Public fetches and checked web citations supply verified candidates to the current conversation. A follow-up resolves against the selected source, an exact displayed title, or a numbered result. Multiple unresolved candidates prompt for a choice. VoicePi fetches the selected document again and checks the evidence before opening it or sending its excerpts to Hermes. An explicit URL takes priority, and an unavailable model can leave cited excerpts for a summary request.

For a public summary, VoicePi prepares ordered passages from the body and uses OCR for scanned PDF pages where available. If synthesis fails, the response identifies its direct excerpt method and cites passages from across the document. A download request against an encyclopedia result searches for downloadable PDFs by title and checks the document before selecting a copy. A supplied URL controls the exact copy. VoicePi verifies the saved bytes and offers an attachment. For HTML it can provide a labeled plain-text copy.

The GitHub study reviewer runs as an explicit source-and-artifact workflow. It resolves a named owner or direct repository, matches topics in the pinned catalog, and checks retrieved PDF and notebook bytes. The app renders worked explanations where the study topic is supported, adds slide reading cues and notebook identifiers from the observed files, and bundles the originals with the source manifest. The browser opens the generated HTML in a sandboxed frame when requested.

Study follow-ups retain the reviewer topic list and the verified source ZIP for the conversation. Diagram requests render the supported topics. The autoencoder route reads compatible model definitions from the verified notebook and mounts read-only, checked MNIST data into the CPU PyTorch sandbox. It returns measured MSE and original/reconstruction image pairs. arXiv requests query the public Atom feed directly and keep the cited results available for follow-ups. A selected paper is fetched through its official versioned PDF URL, checked against the source title when available, and summarized with page citations.

The separate loopback Gmail setup page binds the Google callback to its browser with a one-time state and PKCE. VoicePi verifies the Gmail profile before saving a read-only refresh token in its private data directory. Gmail access is scoped to explicit requests. For a preview, VoicePi can retrieve selected ZIP members by byte ranges. A request to download and extract streams the ZIP to disk, verifies the archive and extracts each bounded member to a private store. The archive receipt and downloads survive a synthesis timeout. For overview requests, the answer path can fall back to exact citations from the extracted documents. A later comparison can retrieve stored local documents and public web evidence in one answer. Explicit requests for local or extracted files scope retrieval to those references unless the user also asks for uploaded files.

In the verified 0.10.21 menu workflow, the microphone transcript triggered Gmail attachment retrieval, local worksheet parsing and a sandboxed HTML preview. The explicit GitHub clause used the checked HTML to create a private repository and commit `index.html`. VoicePi then fetched the file at the returned commit and checked its bytes. The reply carried both the local preview and the GitHub file link. [Live workflow receipt](verification/github-menu-workflow-01021.json)

For benchmark `gold` and `web` calls, the records come from the pages passed by the runner. These calls carry no interactive tool scope. The CRAG path reads the supplied local HTML files. The benchmark adapter skips microphone and audio work.

| Connection | Running transport |
| --- | --- |
| Browser to VoicePi | Pi localhost HTTP port 8797, with a WebSocket for microphone PCM |
| VoicePi to Hermes | Authenticated localhost HTTP port 8647. Runs API for reasoning and verification, multimodal chat interface for original images |
| Hermes to tools | Local stdio MCP process, with a turn-scoped callback to VoicePi |
| VoicePi to local embeddings | Ollama HTTP port 11437, with a separate on-device model store |
| Upstream benchmark to VoicePi | Local JSON HTTP port 8000 |
| Google audio and reasoning | Gemini Live streaming, Gemini native provider from Hermes, and Gemini TTS over HTTPS |
| VoicePi to Gmail and GitHub | Read-only Gmail API over HTTPS. Authenticated GitHub REST requests for explicit repository creation and publication |

See [agent.md](agent.md) for file-to-capability mapping and [engineering.md](engineering.md) for measured behavior.

## Selected uploaded ZIPs

Once a ZIP is selected, VoicePi can inspect its member directory, save verified loose files on the Pi, and provide
member download links. The archive digest binds actions to the uploaded copy. A named document or a role such as
“the final paper” resolves against the selected ZIP. A follow-up can use the members cited earlier in that same
collection. Read requests use original member text, and comparisons retrieve and verify evidence from each named file.
[Selected ZIP checks](verification/uploaded-zip-01025.json)

ZIPs above the small-file upload limit stream to the Pi's disk. The text index covers supported readable
members within the indexing budget, and the ZIP directory retains the names and sizes of larger datasets.
An explicit request to find a named ZIP in the Pi's folders imports it and selects it in the conversation.
When a version is requested, VoicePi checks that version against the available archive before listing files.

Once a member is resolved, the action determines the output. Presentations open a slide-text viewer with the
original deck available to download. CSV results can appear as a table with the original CSV. An index or a
bibliography is read from its own source, and a generated infographic cites the paper it used. An explicit
request to run a Python member uses the isolated runner with archive inputs mounted read-only.
[Archive action checks](verification/archive-actions-01026.json)

## Proposed shared source collection for research

The conversation should have an active collection that can contain one document, the members of a ZIP,
or selected sources from several places. Uploads, Gmail attachments, GitHub files, web documents,
and Pi directories should enter the same registration and retrieval path. A file already imported
into the collection should remain usable for follow-ups without another download or upload.

| Acquisition path | Identity to retain |
| --- | --- |
| Browser or terminal attachment | Original filename and content hash |
| Gmail | Message identifier, attachment name and content hash |
| GitHub | Repository, commit, file path and any release asset identity |
| Public web search or link | Resolved document URL, retrieval time and content hash |
| Pi file or folder | Authorized original path and content hash |
| ZIP contents from any path | Parent archive identity, member path, size and content hash |

```mermaid
flowchart LR
    Sources["Attachments, Gmail, GitHub, web and Pi folders"] --> Intake["Acquire originals and register source identity"]
    Intake --> Collection["Active conversation collection"]
    Collection --> Inventory["List, open and export members"]
    Collection --> Retrieve["Resolve file references and retrieve passages"]
    Retrieve --> Synthesize["Answer, summarize or compare"]
    Synthesize --> Cite["Check claims and cite original locations"]
```

Archive inspection, indexing, and saving loose files are separate operations. After import, VoicePi should be able
to list all members, report which ones have searchable content, and open a member by title or role.
An extraction request should use the selected archive's verified bytes and return the saved files or a download.
An index or README can help locate files, and the original paper or table supplies the evidence for the answer.

For ordinary questions, retrieve passages from the most relevant member. For summaries, read across the
document. For comparisons, collect evidence independently for each named source before synthesizing the
result. Follow-up references such as “the final paper”, “this ZIP”, or “compare it with the article you found”
should resolve against the active collection and the recent turn. Ask for clarification when multiple versions
or files are plausible. Cite pages, lines, slides, or worksheet cells as appropriate. Keep a large dataset
available as a file for metadata or scoped calculation, with the readable companion documents in the text index.

The first acceptance case is an uploaded ZIP with an unfamiliar paper, a second document, and a results table.
The agent should list and export members, answer from the original paper, compare the two documents, and retain
the selected sources on follow-up. Repeat the case through the existing Gmail, GitHub, web, and Pi-file acquisition
paths. A comparison with a public source should cite both the local material and the public document.

### Curriculum workflows

VoicePi identifies course records from PDF table structure and builds a catalog from the selected
collection. Complete listings and prerequisite traversals use those parsed rows with page-level
provenance. The curriculum overview includes the companion flowchart when present. Unresolved partial
course codes produce a choice of matching catalog entries.

The teaching workflow joins the course title, credit and prerequisite records with the documented
topics. When web access is enabled and requested for the task, a book catalog search can add
bibliographic records and available descriptions. The model supplies a proposed teaching plan.
VoicePi checks its structure, renders downloadable Markdown or an editable PowerPoint, and reopens
the PowerPoint to verify its slide count. The conversation keeps the course and lesson plan so a
format change can use the same material.

Independent curriculum questions in one turn share a parsed catalog and retain evidence for each
part. On an unverified factual answer from a selected collection, VoicePi can widen retrieval and
retry synthesis against additional indexed passages. This second synthesis uses the supplied passages
with no model tool grant.

The curriculum report assembles semester rows, credit totals, course descriptions, and graph
relationships directly from the selected catalog. Its narration field carries the short requested
summary to the speech endpoint. The complete answer, tables, and citations remain visible in the
conversation. For other long document questions, bounded passage searches for individual clauses
augment the initial retrieval from the same selected collection.

An organization-chart question can read labeled vector boxes and reconstruct visible connectors
within a selected PDF. The curriculum supplies course titles for topical matches. A title match
establishes an academic association. Reporting lines require visible chart connectors.

The overview checks term unit loads parsed from the flowchart against the curriculum. The browser
places the semester plan after the program totals and displays summary playback state. The speech
endpoint records when it serves a summary WAV. That receipt records delivery to the browser.

GitHub publication resolves previously generated artifacts in the active conversation and checks the
saved checksum before making a write. Explicit creation uses the connected account and private
visibility. The GitHub Contents client reads back the file at the returned commit. Conversation
receipts include the destination, commit verification, and source checksum.

A teaching request for arXiv references searches its public metadata feed using the selected
course title and catalog topics. The draft includes titles, submission dates, links, and reading
exercises. The PDF exporter keeps links and verifies the document before registering it. For a
combined syllabus and GitHub request, publication receives the new artifact directly. If the
requested preprints cannot be verified, VoicePi returns the draft and reports the incomplete step.
