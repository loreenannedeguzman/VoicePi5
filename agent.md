# VoicePi agent

## Purpose

VoicePi is a Raspberry Pi 5 voice and text agent for evidence-backed work. It accepts an unfamiliar archive or other authorized sources, discovers what it can use, composes tools, and delivers a cited answer or an artifact. See the [deployed architecture](architecture.md) and the [engineering and verification record](engineering.md).

Open the frozen VoicePi5 0.10.61 release at `http://127.0.0.1:8797/` on the Pi, or use the laptop browser link while the authenticated SSH tunnel is open. The browser shows the conversation and current page's request activity. Use **Sources** to add, select, or remove uploads. The microphone and request indicator displays **Connecting**, **Listening**, **Working**, or **Stopped**. [Open VoicePi5 on the laptop](http://127.0.0.1:18797/) · [Release manifest](verification/voicepi5-0.10.61-release.json)

Select **Start mic** and allow microphone access when prompted. Once connected, VoicePi displays and says “Hi, what’s on your mind today?” Say **“Goodbye”** on its own to stop the microphone and cancel the active request. The conversation page stays open for review. If the voice connection drops temporarily, the browser reconnects with the same conversation and selected source. Both cues use the configured Gemini voice, Aoede. VoicePi can use a second Gemini TTS model when the first is unavailable.

Use **Sources → Add ZIP or documents** or the [terminal client](voicepi/cli.py) to send a file and ask about it. Ask about the selected document in ordinary language. A page or section number can narrow the question. VoicePi cites PDF pages, Mermaid source lines, or observations from the original raster diagram. With a ZIP selected you can list and extract its members, open its presentation or results table, ask about a paper or its references, and compare members. You can also ask VoicePi to find a named ZIP in folders on the Pi or to run a specific Python member in isolation.

Ask how a selected organization chart compares with peer universities, or ask where else a subject is taught. VoicePi checks official university pages and uses the local curriculum to put the findings in context. Staffing conclusions require comparable headcounts, enrolment, workload, and budgets.

You can ask VoicePi to find a named folder or ZIP in the Pi’s Documents folder and work on the files in the same request. The reply identifies the local path. When a combined request names a missing ZIP and an unambiguous matching folder exists, VoicePi reports the missing archive and uses the folder for the analysis. A request to list the ZIP itself still reports that the archive is missing.

For a file-scoped BM25 test, ask VoicePi to find a named folder directly under the Pi’s home directory, request BM25, and put each question on its own line in `filename :: question` form. The test uses SQLite FTS5 ranking without a semantic search step and reports how many answers have verified evidence.

After listing a paper’s references, ask for an entry by number or ask to download it. VoicePi keeps the paper and the selected reference in the conversation. It checks the title of a downloaded PDF and labels a saved webpage as text. A paper infographic can be exported as PNG on request, with the same cited findings as the HTML version.

A selected ZIP can anchor a related-paper search. Ask to download a cited paper and compare it with a named archive member to get the public PDF and a comparison with evidence from both papers. “Read the infographic” reads the generated findings for the selected collection. Significance-table requests show the CSV data and preserve blank cells.

Search the web or arXiv for papers on the active ZIP paper’s topic. Use a citation number or title to carry the selected reference into a download. For GitHub publication, generate the infographic in the same conversation and explicitly name the repository. VoicePi publishes the generated HTML as `index.html` and checks the committed bytes.

Follow a paper comparison with a results question to keep working from the paper that reports the evaluation. You can request an infographic from a specific slide, then publish that exact HTML in the same request. If a repository refuses a PDF download, VoicePi can return the cataloged copy link with the download status.

After a related-paper search, you can download those papers or compare them with a local paper. The comparison can use source text or a verified abstract while leaving the PDFs unsaved. A named CSV infographic plots computed results. “Open the GitHub repository” returns the verified destination from the current conversation.

Ask which references are downloadable to check public copies. A repository PDF that the Pi cannot fetch stays linked for browser download and attachment. You can make an infographic of a local and public paper comparison or publish the latest infographic to an existing repository by name. VoicePi uses the connected account as owner and gives the new HTML its own filename.

You can ask about a local book or checklist or list music while an archive is selected. For an infographic, you can also ask VoicePi to choose a name, create a new private repository, and commit the saved HTML. A repeat request can use the same confirmed destination.

After choosing an arXiv result, say “that paper” to request its byline, summary, or infographic. Name the public and local papers to compare them. VoicePi keeps both sources available in the conversation. “Bye-bye” also ends listening.

“Create an infographic from that comparison” uses the completed comparison and its citations. If you ask to push that infographic, VoicePi holds the intended file while it asks for a GitHub destination. You can answer “The repository is named …” in the same conversation.

After a literature search, “Download that paper” uses the selected result to locate and verify the original PDF. The reply includes the saved file and links to the public source.

After a literature search, name a paper or give its result number in English or Spanish. If VoicePi has asked which result to use, the number resumes the question or download it was handling. A summary identifies when it is based on a public abstract.

Ask for similar papers to a named or active document to get a list of sources. To compare, ask for a related paper or name a public source by title or link. VoicePi cites the local and public evidence. After an arXiv search, a related follow-up can keep using arXiv.

For ZIP inventory, VoicePi accepts filename differences in case and separators, and can resolve a close spoken match to the selected upload. If it offers the selected ZIP after a mismatch, “Use that one” continues the pending request in the same conversation.

VoicePi owns session and job state, source access, tool grants, extraction, playback and evidence checks. Gemini Live transcribes speech. Hermes plans and verifies complex evidence-backed tasks through VoicePi's tools. VoicePi handles music and PDF controls directly.

## Standalone Pi deployment

The Raspberry Pi 5 hosts VoicePi, the Hermes gateway, the document store, the retrieval indexes, and the local embedding service. In the current test setup the laptop runs the browser and supplies its microphone and speaker. The SSH tunnel forwards the browser connection to the Pi.

For standalone operation, open VoicePi in a browser running on the Pi at `http://127.0.0.1:8797/` and use a microphone and speaker connected to the Pi. Local file extraction, retrieval, and calculations run on the Pi. Gemini Live, Gemini answer synthesis, and hosted speech require internet access, as do Gmail, GitHub, and public web research.

Standalone startup and audio readiness are pending a cold-boot test with the laptop disconnected. See the [engineering record](engineering.md) for the deployment acceptance check.

## Running components

| Role | Working source | Runtime or result |
| --- | --- | --- |
| Browser conversation and microphone | [App](voicepi/site/app.js), [microphone worklet](voicepi/site/mic.js) | Pi loopback port 8797, with optional SSH forwarding for laptop tests |
| Gemini audio | [Voice bridge and speech client](voicepi/voice.py) | Gemini Live captures spoken turns. Gemini TTS receives the checked answer as text and returns WAV for playback |
| Hermes harness | [Hermes client](voicepi/hermes.py), [Pi profile configuration](deploy/configure_pi.py) | Local gateway on port 8647. Gemini reasoning model configured through the native provider |
| Evidence and execution | [Answer checks](voicepi/answer.py), [turn state and receipts](voicepi/runtime.py), [MCP tools](voicepi/mcp_tools.py) | Quotes are checked against observed source text. A separate Hermes request checks support before release |
| Source processing | [Extractors](voicepi/extract.py), [SQLite index](voicepi/index.py), [semantic client](voicepi/semantic.py), [original image inspection](voicepi/visual.py) | Office, PDF, text, code, and tables. Tesseract and Poppler on the Pi. FTS5 with local Nomic embeddings when available |
| ME4 benchmark | [HTTP adapter](voicepi/app.py) | Port 8000. Uses the same answer and retrieval implementation as the conversation |

## How VoicePi handles a task

1. Bring a spoken or typed question into the same conversation. Keep the selected source and latest verified references available for follow-ups.
2. Discover the authorized tools and sources. Search local collections, inspect a passage or an original figure, or ask for a missing choice that affects the result.
3. Use the relevant capabilities. A methodology audit can combine a PDF report, workbook cells, source code, and an isolated calculation.
4. Verify the result against the claimed quotes, exact source locations, and execution receipts. The user can see document evidence, external evidence, calculations, and inferences in the conversation.
5. Deliver the result with inspectable citations and a downloadable artifact when requested. If a new request supersedes the current task, stop the old turn and suppress its stale output.

## Tools and connectors

| Capability | Enabled by | Scope |
| --- | --- | --- |
| Discover, search, and read uploaded files | Current conversation | Read selected or uploaded collections and cite original locations |
| Inspect an original image | Current conversation | Render a selected PDF page or inspect a supported image from the source |
| Arithmetic | Current conversation | Evaluate bounded arithmetic and return an execution receipt |
| Isolated Python | Available as needed for the task | Linux Bubblewrap namespace with networking disabled and the selected upload mounted read-only |
| Public web and GitHub | Available as needed for the task | Public HTTPS text, PDF, document archives, and repository files at a commit. Search uses Brave when configured and Wikipedia otherwise |
| GitHub study reviewers | Ask to make a reviewer from a public GitHub course repository or a named owner and list the topics | Checks public profiles for common spoken given-name variants and matches topics in the repository catalog. If asked for clarification, give the owner, repository name, or link in the same conversation. VoicePi keeps the requested topics and opens the guide when requested |
| Reviewer diagrams and experiment | After creating the reviewer in the same conversation, ask for diagrams or ask to run its autoencoder | Renders a diagram for each supported topic. The experiment runs compatible, verified notebook model definitions in a bounded CPU PyTorch run and shows measured errors and reconstructions |
| Recent arXiv papers | Ask for recent papers on a topic, then name a paper or refer to a numbered result | Queries the live arXiv feed and resolves distinctive title fragments in the results, including joined or split acronym letters. It can summarize the selected PDF with page citations and give you the original download in one request |
| Linked ZIP summaries | Ask to download and extract a linked ZIP, or ask for a preview | Downloads and extracts the complete ZIP when requested, preserves the receipt during a model timeout, and cites checked excerpts if synthesis is unavailable |
| Local music | Ask to list or play music | Read-only folder lookup in `~/Music` by default. Supports pause, resume, stop and spoken volume commands. Music is quieter while VoicePi speaks |
| Local PDF reading | Ask to open a PDF by name or name its page and sentence | PDFs in `~/Downloads`, `~/Documents`, or direct uploads. Page preview, browser PDF link, next/previous page and sentence readout |
| Local folder discovery | Ask what files are in Bookshelf, Downloads, Documents, or the workspace | Read-only inventory from those Pi folders. The app lists visible files and folders |
| Named local reading | Ask VoicePi to read a file by its spoken title or compare two named files | Resolves spoken variations for a numbered file series, reads extensionless text, and cites both sources in a comparison |
| Local PDF and presentation opening | Ask VoicePi to find a PDF in Downloads or open a deck by name | PDFs have page navigation and cited numbered paragraphs. A clear spoken variation can resolve a deck title. The browser shows slide text and provides the original file |
| Whole-PDF overview | Ask for a summary by title or summarize the open PDF | Reuses a verified summary for the same file digest. During a provider outage, an uncached PDF can return cited passages collected from across the file |
| Official-source follow-up | Say “Open the official declaration” after VoicePi offers one | Fetches the publisher’s page, verifies the document heading, and shows a link to the original |
| Local document follow-ups | Ask a question after reading a named file | Uses the original open document when its text matches the follow-up and cites the relevant passage |
| Saved archive follow-ups | Ask for the extracted file list, paper’s abstract or findings, or dataset size | Checks the archive manifest and local files. Keeps the archive available for follow-up questions |
| Study follow-ups | Ask to show the saved deck, name authors, summarize results, check significance, or chart the CSV | Uses the selected archive’s verified files. Returns page citations, checked spreadsheet calculations, or a downloadable HTML infographic |
| Related literature and research directions | Ask for other papers on the saved study or future research paths | Searches Crossref using the observed paper title. Returns linked bibliographic records and checks proposed experiments against local evidence. Available abstracts can support the answer |
| Local and web RAG | Ask to summarize the open PDF or compare sources | Whole-document overviews use page samples from the active PDF. VoicePi reopens saved archives by name and checks citations from the requested source types. Explicit web URLs control web retrieval |
| Public questions after local retrieval | Ask a self-contained question while the folder remains in the conversation | BM25 stays scoped to the turn that requested it. VoicePi can check the local clock, dated currency rates, the earthquake catalog, and relevant public pages or publisher files |
| Public-source follow-ups | Ask to open it, summarize that document, or open the second result | VoicePi remembers verified public results in the current conversation, asks which one when the reference is ambiguous, and fetches the selected source for fresh evidence. An explicit URL takes priority |
| Public-document summaries and downloads | Ask to summarize the open source, download it, or download an explicit public file link | Summaries use the document body and OCR where available. If the active result is a Wikipedia entry, a download searches for a title-matched PDF. Original file bytes or a labeled web-page text copy are offered through a browser attachment |
| Spanish | Speak or type in Spanish | Gemini Live preserves the language. Basic Spanish conversation has a direct reply and the checked response can be spoken in the configured voice |
| Local SQL | An approved SQLite file configured on the Pi | Read-only SELECT queries with output and time limits |
| Gmail | Google read-only consent through `/setup/gmail` and a request to use Gmail | Bounded subject lookup, selected message body, and named attachment extraction |
| Gmail PDF mock exam | Name the Gmail subject and ask to download the PDFs and show a mock exam with an answer key | Carries the selected email across a split request. Saves the original PDFs and displays questions and answers with source pages in the conversation |
| Mock exam PDF export | Ask for both PDFs with the original Gmail exam request or in the same conversation later | Exports the same numbered questions and answers in separate files with source citations in the key. A later request can return the existing download link |
| Gmail menu website | Name the Gmail subject containing the Excel menu workbook and ask for a website in the same request or a follow-up | Turns weekday columns and meal rows into a browsable menu with worksheet citations, a sandboxed preview, and downloadable HTML |
| Publish menu website to GitHub | Connect a token with **Contents** write access through `/setup/github`, then name an existing personal repository in the same conversation as the website | Commits `index.html`, verifies the remote file, and links the commit’s file. A different existing `index.html` requires an explicit replacement request |
| Create a private GitHub repository | Connect a token with **Repository creation** write access and explicitly name a repository to create | Creates and initializes the repository in the connected personal account. A single request can find the workbook, generate the site, create the repository, and commit the HTML |
| Gmail Excel attachments | Name the Gmail subject and ask to download the Excel attachments or rank donation recipients | Saves the original attachments for download in that conversation. For `.xlsx` donation tables, sums recorded numeric amounts by recipient and cites worksheet cells |
| Follow up on Gmail workbooks | After downloading them, ask for the overall assistance total, staff sheet contents, or a named staff entry | Reuses the verified local attachments in the conversation. Reconciles amounts against a stated total where available and cites the matching staff row |
| Artifact delivery | Current task | Create a bounded text, Markdown, CSV, TSV, JSON, or Python file and verify the saved bytes |
| Curriculum research | Select a collection with a curriculum PDF and any companion flowchart | Read semester tables and course descriptions to list courses, trace prerequisites, and cite program outcomes. A catalog can show intended coverage. Measured attainment requires assessment evidence |
| Multi-part document questions | Ask several related questions about the selected documents in one turn | Use source evidence for each part. A curriculum report can display a semester table, prerequisite pathways, credit shares, and a separate summary to read aloud |
| Organization chart and curriculum | Select an archive containing the vector PDF chart and curriculum | Read role and credential labels, follow visible connectors, and cite course titles for inferred academic associations |
| Spoken curriculum summary | Ask to read the student summary aloud | Read the short year-by-year synthesis and show its playback status in the browser |
| Teaching resources | Name a course from the selected catalog or refer to the active course | Draft a syllabus or teaching materials, retrieve recent arXiv preprints when requested, and export a PDF or sample PowerPoint. The syllabus links the preprints and uses them in reading exercises |
| Generate and publish a syllabus | Name the course and output format. Explicitly name the GitHub repository and ask for creation if needed | Prepares the syllabus, checks the PDF, and commits that file in the same turn. If requested research could not be verified, the downloadable draft identifies what is pending |
| Publish a generated file to GitHub | In the same conversation, request a commit of the generated file and name a destination. Include an explicit creation request for a new repository | Uses the saved file and its checksum. New repositories are private. After upload, VoicePi retrieves the committed version and checks the bytes |

The Pi holds the existing Gemini key and a private Google Desktop OAuth client. The owner authorized Gmail in the browser, and VoicePi verified the read-only connection. You can say “my Gmail” or ask it to find a message by subject in “my email.” The voice bridge submits only the microphone input transcript. A personal database requires separate configuration. Provider credentials and private input files are outside the submission package.

After a full PiVoxTEST download, reopen the archive in a new conversation by saying “List the extracted files from the PiVox test ZIP.” You can then compare the paper and CSV results. The [source workflow](TECHNICAL_GUIDE.md) records the extraction path and directory contents.

## Latest owner acceptance

On 3 December 2026, the owner used one spoken request to find the Gmail menu workbook, generate a browsable website with 12 source citations, and commit the HTML to a newly created private repository. The Pi receipt records the microphone input and the farewell. The GitHub readback matched the saved artifact’s SHA-256 at commit `ad456c7`. [Live pass](verification/github-menu-workflow-01021.json)
