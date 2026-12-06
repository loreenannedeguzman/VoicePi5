from __future__ import annotations

import io
import hashlib
import json
import os
import re
import secrets
import shutil
import sqlite3
import tempfile
import threading
import time
import zipfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, urlsplit
from xml.etree.ElementTree import ParseError
from pypdf.errors import PyPdfError

from .answer import Answers, Scope, VISION_POLICY, focused_text, public_evidence, supplied_record
from .archive import (MAX_FULL_ARCHIVE, MAX_FULL_EXPANDED, ZIP_MENTION, archive_version,
                      exact_zip_mention, full_zip, index_large_zip, is_zip_url, read_zip, requested_zip,
                      requires_full, save_uploaded_members, similar_zip_name)
from .archive_research import (ARCHIVE_CONTEXT, RELATED_PAPERS, RESEARCH_PATHS, RESULTS_REQUEST, CsvData, author_line,
                               final_paper, infographic, literature, match_member, number, verified_member)
from .arxiv import (ARXIV_SOURCE, PAPERS, SUMMARY_TAIL, arxiv_pdf_url, arxiv_request, find_paper_titles, latest_papers,
                    normalize_source as normalize_arxiv_source, paper_metadata, paper_reference, paper_title_request,
                    paper_title_terms, spoken_title_fragment, title_matches)
from .bibliography import (REFERENCE as BIBLIOGRAPHY_REQUEST, Bibliography, action_for_reference, citations,
                           list_size, named_citation, public_citation, public_paper, requested_number, requested_paper_title)
from .capabilities import (ARTIFACT_TYPES, FILE_NAME, MAX_HTTP, calculate, evidence_for_calculation,
                           evidence_for_public_page, evidence_for_python, github_source,
                           external_file, python_result, query_database, vatican_declaration, web_search)
from . import academic_web, curriculum, curriculum_analysis, local_source, organization, public_lookup, retail, retail_expansion, retail_operations, teaching
from .extract import MAX_FILE, MERMAID, SUPPORTED, InputError, archive_members, checked_read, extract, normalized, pdf_parts, sha, text
from .exam_pdf import CREATE_EXAM, PDF_NAMES, Exam, export_targets, render_exam
from .hermes import BackendError, Hermes, Interrupted, InvalidModelOutput, object_result
from .index import STOP, Library, bm25_identifier, collection_archive, tokens
from . import mail
from .gmail_oauth import GmailOAuth
from .github_account import (ARTIFACT_REFERENCE, CREATE_REPOSITORY, EXPLICIT_SITE, GITHUB_WRITE_NEGATION, PUBLISH_SITE, GitHubAccount,
                             artifact_publication, destination as github_destination, infographic_publication,
                             infographic_slug, repository_slug)
from .music import Music, command as music_command
from .mock_exam import EXAM_REQUEST, assemble_exam
from .menu_site import SITE_REQUEST, menu_sections, render_menu
from .pdf_reader import (NUMBER as SPOKEN_NUMBER, ORDINALS as SPOKEN_ORDINALS, SECTION_REFERENCE, LocalPDFs, PDFPage,
                         command as pdf_command, number as spoken_number, numbered_sections, printed_divisions, read_sentences)
from .references import (ACTIVE_DOCUMENT, ARCHIVE_SOURCE, DATASET_SIZE, SUMMARY, References, WEB,
                         dataset_members, document_titles, inventory, inventory_request, local_private_file, requests_local,
                         saved_archive)
from .reviewer import REPEAT_REQUEST, ReviewRequest, acquire as acquire_review_sources, bundle_sources, github_access_limited
from .reviewer import lookup as lookup_reviewer, refine_review_request, render_reviewer, reviewer_request, topic_names, verified_catalog
from .study_experiments import render_experiment, run_autoencoder
from .study_infographic import study_html, study_png
from .study_visuals import render_diagrams
from .visual import images, raster_labels, source_bytes
from .semantic import Embeddings
from .web_context import (NUMBERED, WebContext, WebSource, is_source_lookup, referenced_kind,
                          resolve_web_followup, source_choice, title_key, web_action)
from .web_documents import (PublicDocument, matches_document_title, overview_passages, overview_records,
                            paper_passages, paper_results_passages, related_documents)
from .workbook_analysis import (DONATION_CONTEXT, DONATION_RANKING, DONATION_TOTAL, EXCEL_REQUEST, NAMED_STAFF,
                                PURCHASE_ORDER, STAFF_CONTEXT,
                                decimal_amount, display_amount, donation_tables, excel_column, heading, highest_recipients,
                                purchase_order, staff_matches, staff_sheets, sum_amounts, workbook_donations)

PAPER_COMPARISON = re.compile(r"\b(?:compare|contrast|differences|similarities)\b", re.I)
PAPER_DOWNLOAD = re.compile(r"\b(?:download|save|retrieve)\b", re.I)
PUBLIC_PAPER_NAME = re.compile(r"\b(?:download|save|retrieve) (?:the )?"
                               r"(?:paper|article|preprint)\s+(.+?)"
                               r"(?=\.?\s+(?:published\b|and then\b|then compare\b|and compare\b)|[.!?]|$)", re.I)
CITED_PAPER_TARGET = re.compile(r"\b(?:download|save|retrieve)\s+(?:it|that (?:paper|one)|this paper)\b", re.I)
INFOGRAPHIC_REQUEST = re.compile(r"\b(?:generate|create|make|build|submit|produce|design)\b.*\binfographic\b", re.I)
INFOGRAPHIC_READ = re.compile(r"^(?:please )?(?:read|show|open|describe|explain)\s+(?:me )?(?:the|this|that)\s+infographic\b", re.I)
SIGNIFICANCE_VALUES = re.compile(r"\b(?:significant|significance|statistical)\s+tests?\b|\bp[ -]?values?\b", re.I)
SLIDE_SCOPE = re.compile(rf"\bslide\s+(?:number\s+)?({SPOKEN_NUMBER})\b|"
                         rf"\b({'|'.join(SPOKEN_ORDINALS)})\s+slide\b", re.I)
RESULTS_FOLLOWUP = re.compile(r"\b(?:those|these|its|the)\s+(?:results|findings)\b", re.I)
PUBLIC_PAPER_SET = re.compile(r"\b(?:those|these|all(?: (?:the|three|four|five))?)\s+(?:papers|articles|studies|results)\b|"
                              r"\b(?:papers|articles|studies)(?: that)? you found\b|\b(?:compare|contrast) them\b", re.I)
PUBLIC_COMPARISON = re.compile(r"\b(?:external|online|public|published|web)\s+(?:research\s+)?(?:papers?|studies|articles?)\b|"
                               r"\b(?:paper|article|study)\s+that\s+you\s+found\b", re.I)
COMPARISON_INFOGRAPHIC = re.compile(r"\binfographic\b.*\bcompar(?:e|es|ing|ison)\b|"
                                    r"\b(?:generate|create|make|build|design)\b.*\bcomparison\b.*\binfographic\b", re.I)
PRIOR_COMPARISON = re.compile(r"\b(?:that|this|(?:the|our) (?:previous|last|earlier)) comparison\b|"
                              r"\bthe comparison(?: (?:that )?you (?:just )?(?:made|did|gave|wrote))?(?=[.!?;,]|\s*$)", re.I)
BIBLIOGRAPHY_AVAILABILITY = re.compile(r"\b(?:references?|citations?)\b.*\b(?:download(?:ed|able)?|open access)\b", re.I)
RECENT_RESEARCH = re.compile(r"\b(?:recent(?:ly)?|latest|newly|most current|up.to.date)\b", re.I)
RESEARCH_LOOKUP = re.compile(r"\b(?:search|find|look|locate)\b", re.I)
COMPARE_DOCUMENTS = re.compile(r"\b(?:compare|comparisons?\s+between|contrast|differences?\s+between)\b", re.I)
PUBLIC_OTHER = re.compile(r"\b(?:with|against|versus|and)\s+(?:an?|one)\s+"
                          r"(?:(?:similar|related|recent|public|online)\s+)?(?:paper|study|report|article|document)"
                          r"\s+(?:on|from|in)\s+(?:the\s+)?(?:internet|web|online|arxiv)\b|"
                          r"\b(?:with|against|versus)\s+an?\s+(?:online|public)\s+(?:paper|study|report|article|document)\b",
                          re.I)
PUBLIC_TITLE = re.compile(r"\b(?:online|public|external)\s+(?:paper|study|report|article|document)\s+"
                          r"(?:titled|called|named)\s+(.+?)[.!?]*$", re.I)
RESEARCH_TEXT = {".pdf", ".txt", ".md", ".rst", ".docx", ".html", ".htm", ".odt"}
BOOKSHELF = re.compile(r"\bbook\s*shelf\b", re.I)
PUBLIC_BYLINE = re.compile(r"\b(?:authors?|byline|who (?:wrote|authored))\b", re.I)
SINGLE_PUBLIC_COMPARISON = re.compile(r"\b(?:compare|contrast)\s+(?:it|that (?:paper|one)|this (?:paper|one))\b", re.I)
NO_DOWNLOAD = re.compile(r"\b(?:no need to|do not|don['’]t|without)\s+(?:to\s+)?(?:download|save)\b", re.I)
GITHUB_OPEN = re.compile(r"^(?:please\s+)?(?:open|show|visit|go to)\s+(?:the\s+|my\s+|that\s+)?"
                         r"(?:github|git hub)(?:\s+(?:repository|repo))?[.?!]*(?:\s+open my (?:github|git hub)[.?!]*)?$", re.I)
GITHUB_RECENT = re.compile(r"^(?:please\s+)?(?:open|show|visit)\s+(?:the|that)\s+(?:github\s+)?"
                           r"(?:repository|repo)\s+you\s+(?:just\s+)?(?:created|made|used|published to)\b", re.I)


def string(value, label, size, *, empty=False):
    if not isinstance(value, str) or len(value.encode()) > size or (not empty and not value.strip()):
        raise InputError(f"Invalid {label}")
    return value.strip()


def identifier():
    return secrets.token_urlsafe(24)


def is_farewell(question: str) -> bool:
    text = normalized(question)
    courtesy = r"(?:have a (?:nice|good|great|wonderful) (?:day|evening|night)|take care|see you(?: later)?)"
    goodbye = r"(?:good ?bye|bye(?:[-–— ]bye)?)"
    return bool(re.fullmatch(rf"(?:(?:ok(?:ay)?|i (?:do not|don['’]t) know)[,.!?]? )?{goodbye}(?:[,.!?]*\s+{goodbye})*(?:,? voicepi)?"
                             rf"(?:[,.!?]*\s+{courtesy})?[.!?]*", text))


PLAYBACK_COMMAND = re.compile(r"^(?:please\s+)?(?:stop|pause)\s+(?:reading(?: aloud)?|speaking|playback)"
                              r"(?:[.!?,]+\s*|\s+(?:and then|and|then)\s+|$)", re.I)


def requests_gmail(question: str) -> bool:
    text = normalized(question).strip(" .!?")
    if text == "gmail" or re.search(r"\b(?:go (?:to|into)|search|check|open|read) (?:my )?gmail\b", text):
        return True
    place = r"\b(?:in|from|through|using|via) (?:my )?gmail\b|\bmy gmail inbox\b"
    action = r"\b(?:find|search|check|read|look|open|locate|get|retrieve|download)\b"
    connected_inbox = re.search(r"\b(?:go (?:to|into)|in|from|through|using|via|check|open|search|look in) "
                                r"my (?:e-?mail|inbox)\b", text)
    return bool(re.search(action, text) and (re.search(place, text) or (connected_inbox and gmail_subject(question))))


def gmail_subject(question):
    return re.search(r"\bsubject(?:\s+(?:title|line))?(?:\s+is)?\s*[:=]?\s*(?:[“\"‘']([^”\"’']{1,150})[”\"’']|"
                     r"(.{1,150}?)(?=[.!?,;]|\s+(?:and\s+)?(?:then\s+)?(?:follow|download|extract|open)\b"
                     r"|\s+(?:and\s+(?:then\s+)?|then\s+)(?:create|generate|build|make|publish|push)\b|$))",
                     question, re.I)


def mail_selection_subject(question):
    match = gmail_subject(question)
    if (requests_gmail(question) and match and not question[match.end():].strip(" .!?")
            and re.search(r"\b(?:find|search|locate|open|look\s+for)\b", question, re.I)
            and not requested_zip(question) and not EXCEL_REQUEST.search(question)):
        return (match[1] or match[2]).strip()
    return ""


def exam_mail_matches(mailbox, subject):
    matches = [item for item in mailbox.search_subject(subject) if normalized(item["subject"]) == normalized(subject)]
    if matches:
        return matches
    course_id = re.compile(r"\b([A-Za-z]{1,8})(\s*)(\d{2,5})\b")
    alternate = course_id.sub(lambda m: m[1] + ("" if m[2] else " ") + m[3], subject)
    if alternate == subject:
        return []
    requested = course_id.sub(r"\1\3", normalized(subject))
    return [item for item in mailbox.search_subject(alternate)
            if course_id.sub(r"\1\3", normalized(item["subject"])) == requested]


def response_error(exc):
    if isinstance(exc, (BackendError, InputError)):
        return str(exc)
    if isinstance(exc, sqlite3.Error):
        return "Database operation failed"
    if isinstance(exc, OSError):
        return f"Resource is unavailable ({type(exc).__name__})"
    return f"Operation failed ({type(exc).__name__})"


@dataclass
class Turn:
    question: str
    conversation: str
    scope: Scope
    origin: str = "typed"
    started: float = field(default_factory=time.monotonic)
    stage: str = "accepted"
    result: dict | None = None
    error: str = ""
    elapsed: float = 0
    speech: dict[str, tuple[bytes, str]] = field(default_factory=dict)
    music_path: Path | None = None
    pdf_page: PDFPage | None = None
    archive_assets: tuple = ()
    mail_assets: tuple = ()
    exam_mail_subject: str = ""
    exam_mail_selection: dict | None = None
    menu_mail_subject: str = ""
    mail_exam: Exam | None = None
    archive_focus: dict | None = None
    study_focus: dict | None = None
    pending_review: ReviewRequest | None = None
    offered_archive: bool = False
    confirmed_archive: bool = False
    pending_paper_comparison: bool = False
    pending_infographic_publication: bool = False
    pending_infographic_visual: dict | None = None
    pending_artifact_publication: dict | None = None
    teaching_source: dict | None = None
    pending_web_question: str = ""
    pending_exchange: str = ""
    research_provider: str = ""
    comparison: dict | None = None
    archive_read_members: tuple[str, ...] = ()
    named_source: tuple[Path, str] | None = None
    presentation_source: tuple[Path, str, tuple[Path, ...]] | None = None
    selected_source: dict | None = None
    program_evidence: tuple[str, tuple[dict, ...]] | None = None
    web_context: WebContext | None = None
    bibliography: Bibliography | None = None
    continued_question: str = ""
    progress: dict = field(default_factory=dict)

    def view(self):
        return {"stage": self.stage, "result": self.result, "error": self.error, "progress": self.progress,
                "elapsed_ms": round(1000 * (self.elapsed or (time.monotonic() - self.started)))}


class VoicePi:
    def __init__(self, data, hermes=None, *, semantic_verify=True, vision=False):
        self.data = Path(data).resolve()
        self.gmail = GmailOAuth(self.data / "gmail")
        self.github = GitHubAccount(self.data / "github")
        self.music = Music(os.getenv("VOICEPI_MUSIC_DIR", str(Path.home() / "Music")))
        embedding = Embeddings.from_env()
        self.library = Library(self.data / "library.sqlite3", embedding)
        self.benchmark_library = Library(self.data / "benchmark.sqlite3", embedding)
        self.hermes = hermes or Hermes()
        self.answers = Answers(self.library, self.hermes, semantic_verify=semantic_verify, vision=vision)
        self.benchmark_answers = Answers(self.benchmark_library, self.hermes,
                                         semantic_verify=semantic_verify, vision=vision)
        self.lock = threading.RLock()
        self.jobs: dict[str, Turn] = {}
        self.current: dict[str, str] = {}
        self.history: dict[str, list[dict]] = {}
        self.open_pdfs: dict[str, PDFPage] = {}
        self.open_archives: dict[str, dict] = {}
        self.open_studies: dict[str, dict] = {}
        self.open_mail_workbooks: dict[str, tuple] = {}
        self.open_mail_exams: dict[str, Exam] = {}
        self.open_documents: dict[str, tuple[Path, str]] = {}
        self.web_contexts: dict[str, WebContext] = {}
        self.bibliographies: dict[str, Bibliography] = {}
        self.overview_retry_at = 0.0
        self.current_music: dict[str, Path] = {}
        self.grants: dict[str, Turn] = {}
        self.uploads = self.data / "uploads"
        default_workspace = (self.data.parent if self.data.name == "data" else self.data) / "workspace"
        self.workspace = Path(os.getenv("VOICEPI_WORKSPACE_DIR", str(default_workspace))).expanduser().resolve()
        self.folders = {name: (Path.home() / name).resolve() for name in ("Downloads", "Documents")}
        self.folders["Workspace"] = self.workspace
        roots = os.getenv("VOICEPI_PDF_DIRS", os.pathsep.join(map(str, self.folders.values())))
        bookshelf = Path.home() / "Bookshelf"
        if not bookshelf.is_symlink():
            self.folders["Bookshelf"] = bookshelf
            if not os.getenv("VOICEPI_PDF_DIRS"):
                roots += os.pathsep + str(bookshelf)
        self.pdf = LocalPDFs([root for root in roots.split(os.pathsep) if root], self.uploads)
        reference_roots = os.getenv("VOICEPI_REFERENCE_DIRS", roots)
        self.references = References(Library(self.data / "references.sqlite3"), tuple(
            Path(root).expanduser().resolve() for root in reference_roots.split(os.pathsep) if root))
        self.folders["Home"] = Path.home().resolve()
        self.archives = self.data / "archives"
        self.artifacts = self.data / "artifacts"
        self.mail_files = self.data / "mail-files"
        self.uploads.mkdir(exist_ok=True)
        self.artifacts.mkdir(exist_ok=True)
        self.mail_files.mkdir(mode=0o700, exist_ok=True)
        self.receipts = self.data / "receipts.jsonl"
        self.tool_key = os.getenv("VOICEPI_MCP_KEY") or identifier()
        self.ocr_available = bool(shutil.which("tesseract"))

    def upload(self, name: str, raw: bytes):
        name = string(name, "filename", 250)
        if "/" in name or "\\" in name or name in {".", ".."} or any(ord(char) < 32 for char in name):
            raise InputError("Expected a portable filename")
        collection = "upload-" + identifier().replace("_", "0").replace("-", "1")
        passages, issues = collection_archive(name, raw)
        if not passages:
            hint = issues[0]["issue"] if issues else "No supported documents"
            raise InputError(f"No readable sources were found. {hint}.")
        directory = self.uploads / collection
        directory.mkdir(mode=0o700)
        try:
            (directory / "input").write_bytes(raw)
            (directory / "manifest.json").write_text(
                json.dumps({"name": name, "sha256": sha(raw)}, ensure_ascii=False), encoding="utf-8",
            )
            count = self.library.replace(collection, passages, scope="interactive", issues=issues)
        except BaseException:
            (directory / "input").unlink(missing_ok=True)
            (directory / "manifest.json").unlink(missing_ok=True)
            directory.rmdir()
            raise
        return {"id": collection, "name": name, "passages": count,
                "sources": len({passage.source for passage in passages}),
                "issues": self.library.require(collection, "interactive")}

    def collections(self):
        results = []
        for item in self.library.collections("interactive"):
            manifest = self.uploads / item["id"] / "manifest.json"
            try:
                item["name"] = json.loads(manifest.read_text(encoding="utf-8"))["name"]
            except (OSError, ValueError, KeyError):
                item["name"] = item["id"]
            results.append(item)
        return results

    def remove_upload(self, collection):
        if not re.fullmatch(r"upload-[A-Za-z0-9]{1,93}", collection):
            raise InputError("This source is not an upload")
        directory = self.uploads / collection
        staged = self.uploads / (".removing-" + collection)
        with self.lock:
            if any(not turn.elapsed and turn.scope.collection in {"", collection} for turn in self.jobs.values()):
                raise InputError("Wait for the current request to finish before removing this source")
            if directory.resolve() != directory or staged.resolve() != staged:
                raise InputError("This upload is not available for removal")
            if directory.is_dir() and not staged.exists():
                self.library.require(collection, "interactive")
                directory.rename(staged)
            elif directory.exists() or not staged.is_dir():
                raise InputError("This upload is not available for removal")
            try:
                files = tuple(staged.iterdir())
                if any(file.name not in {"input", "manifest.json"} or file.is_symlink() or not file.is_file()
                       for file in files):
                    raise InputError("This upload contains unexpected files")
                self.library.remove(collection, "interactive")
            except BaseException:
                staged.rename(directory)
                raise
            for file in files:
                file.unlink()
            staged.rmdir()

    def upload_large_zip(self, name, path):
        name = string(name, "filename", 250)
        if "/" in name or "\\" in name or not name.casefold().endswith(".zip") or any(ord(char) < 32 for char in name):
            raise InputError("Expected a portable ZIP filename")
        size = path.stat().st_size
        if not 0 < size <= MAX_FULL_ARCHIVE:
            raise InputError("ZIP exceeds the archive intake limit")
        try:
            passages, issues = index_large_zip(path, name)
        except zipfile.BadZipFile as exc:
            raise InputError("Upload is not a readable ZIP archive") from exc
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        collection = "upload-" + identifier().replace("_", "0").replace("-", "1")
        directory = self.uploads / collection
        directory.mkdir(mode=0o700)
        try:
            saved = directory / "input"
            path.rename(saved)
            (directory / "manifest.json").write_text(json.dumps({
                "name": name, "sha256": digest, "archive_bytes": size, "mtime_ns": saved.stat().st_mtime_ns,
            }), encoding="utf-8")
            count = self.library.replace(collection, passages, scope="interactive", issues=issues)
        except BaseException:
            shutil.rmtree(directory)
            raise
        return {"id": collection, "name": name, "passages": count,
                "sources": len({passage.source for passage in passages}),
                "issues": self.library.require(collection, "interactive")}

    def start(self, request: dict, *, origin="typed"):
        question = string(request.get("question"), "question", 4200)
        conversation = string(request.get("conversation"), "conversation", 100)
        collection = request.get("collection") or ""
        scope = Scope(collection, conversation, request.get("allow_web") is True,
                      allow_python=request.get("allow_python") is True,
                      allow_mail=(requests_gmail(question) if request.get("allow_mail") is None
                                  else request.get("allow_mail") is True))
        turn = Turn(question, conversation, scope, origin=origin)
        if control := PLAYBACK_COMMAND.match(question):
            turn.continued_question = question[control.end():].strip()
        identity = identifier()
        grant = identifier()
        with self.lock:
            if collection:
                self.library.require(collection, "interactive")
            retired = [key for key, job in self.jobs.items()
                       if job.elapsed and time.monotonic() - job.started > 3600]
            for key in retired:
                old = self.jobs.pop(key)
                if self.current.get(old.conversation) == key:
                    self.current.pop(old.conversation)
                    self.history.pop(old.conversation, None)
                    self.open_pdfs.pop(old.conversation, None)
                    self.open_archives.pop(old.conversation, None)
                    self.open_studies.pop(old.conversation, None)
                    self.open_mail_workbooks.pop(old.conversation, None)
                    self.open_mail_exams.pop(old.conversation, None)
                    self.open_documents.pop(old.conversation, None)
                    self.web_contexts.pop(old.conversation, None)
                    self.bibliographies.pop(old.conversation, None)
                    self.current_music.pop(old.conversation, None)
            if len(self.jobs) >= 250 or sum(not job.elapsed for job in self.jobs.values()) >= 8:
                raise InputError("VoicePi is busy")
            previous = self.jobs.get(self.current.get(conversation, ""))
            if (origin == "microphone_transcript" and previous and not previous.elapsed and previous.result is None
                    and not is_farewell(question) and re.fullmatch(r"[\w’'-]+[.!]?", question)
                    and normalized(question).strip(".!") not in {"stop", "pause", "cancel", "resume", "continue",
                                                                  "repeat", "no", "detente"}):
                return None
            if (previous and previous.scope.allow_mail and request.get("allow_mail") in (None, True)
                    and not requests_gmail(question) and time.monotonic() - previous.started < 300):
                if (EXAM_REQUEST.search(question) and (not export_targets(question) or
                        (CREATE_EXAM.search(question) and mail_selection_subject(previous.question)))):
                    turn.exam_mail_subject = previous.exam_mail_subject or mail_selection_subject(previous.question)
                    turn.exam_mail_selection = previous.exam_mail_selection
                    if turn.exam_mail_subject or turn.exam_mail_selection:
                        scope.allow_mail = True
                if SITE_REQUEST.search(question):
                    turn.menu_mail_subject = previous.menu_mail_subject or mail_selection_subject(previous.question)
                    if turn.menu_mail_subject:
                        scope.allow_mail = True
            if previous and previous.result and time.monotonic() - previous.started < 300:
                turn.pending_review = previous.pending_review
                if not collection and previous.result["status"] in {"local", "answered"}:
                    scope.local_source = previous.scope.local_source
                if previous.scope.collection == collection:
                    turn.pending_artifact_publication = previous.pending_artifact_publication
                    if previous.scope.local_source == scope.local_source:
                        turn.program_evidence = previous.program_evidence
                if (previous.scope.collection == collection and RELATED_PAPERS.search(question)
                        and RESEARCH_LOOKUP.search(question) and not WEB.search(question)
                        and (previous.research_provider == "arxiv" or
                             ARXIV_SOURCE.search(normalize_arxiv_source(previous.question)))):
                    turn.research_provider = "arxiv"
                if (previous.scope.collection == collection and previous.pending_web_question
                        and (source_choice(question) is not None or not web_action(question) and 1 <= len(tokens(question)) <= 12)):
                    turn.pending_web_question = previous.pending_web_question
                if previous.pending_exchange and re.fullmatch(r"[\w .'-]{2,45}\s+(?:and|to|versus|against|for)\s+[\w .'-]{2,45}",
                                                               question.strip(" .?!"), re.I):
                    turn.continued_question = "What is the exchange rate from " + question
                turn.pending_infographic_publication = (previous.pending_infographic_publication
                                                        and previous.scope.collection == collection)
                if turn.pending_infographic_publication:
                    turn.pending_infographic_visual = previous.pending_infographic_visual
                if (previous.offered_archive and previous.scope.collection == collection
                        and re.fullmatch(r"(?:yes[, ]+)?(?:please )?(?:use|choose|select) "
                                         r"(?:that(?: one| zip| archive)?|the selected (?:zip|archive)|it)[.?!]*"
                                         r"|(?:yes|that one)[.?!]*", question, re.I)):
                    turn.confirmed_archive = True
                    turn.continued_question = previous.continued_question or previous.question
                if (previous.pending_paper_comparison and previous.scope.collection == collection
                        and re.fullmatch(r"(?:with|against|versus) .{3,160}|the [\w -]{1,65} (?:paper|report|pdf)[.?!]*",
                                         question, re.I)):
                    turn.continued_question = (previous.continued_question or previous.question) + " " + question
            if (previous and time.monotonic() - previous.started < 45
                    and (not previous.result or previous.result.get("arxiv_paper"))
                    and re.fullmatch(r"(?:the )?(?:paper|preprint|article|pdf)[.!?]*", question, re.I)):
                prior_question = previous.continued_question or previous.question
                context = self.web_contexts.get(conversation, WebContext())
                if (web_action(prior_question) in {"summary", "download", "open"}
                        and any(arxiv_pdf_url(source.url) for source in context.sources)):
                    turn.continued_question = prior_question
            if previous and time.monotonic() - previous.started < 90 and re.fullmatch(r"(?:on|about|for) .{2,90}[.!?]?", question, re.I):
                if re.match(r"(?:what|which|how|tell|summari[sz]e|explain)\b", previous.question, re.I):
                    turn.continued_question = previous.question.rstrip(" .?!") + " " + question
            if (previous and time.monotonic() - previous.started < 45 and WEB.search(previous.question)
                    and re.search(r"\b(?:about|on|of|for|by|the|from)[.!?]*$", previous.question, re.I)
                    and re.match(r"(?:the|a|an|its|their|our|his|her)\b", question, re.I)
                    and len(tokens(question)) <= 20):
                turn.continued_question = previous.question.rstrip(" .?!") + " " + question
            if (previous and collection and previous.scope.collection == collection
                    and time.monotonic() - previous.started < 45 and len(tokens(question)) <= 18):
                prior = previous.continued_question or previous.question
                if (re.search(r"\b(?:the|a|an|of|for|from|to|with|about)[.!?]*$", prior, re.I)
                        and re.match(r"(?:the |a |an )?(?:content|structure|topics?|requirements?|objectives?)\b", question, re.I)
                        or curriculum.curriculum_intent(prior) == "slides"
                        and re.match(r"^(?:of|for|from|about)\b", question, re.I)):
                    turn.continued_question = prior.rstrip(" .?!") + " " + question
            if previous and not previous.elapsed:
                previous.scope.stop.set()
            self.jobs[identity] = turn
            self.current[conversation] = identity
            self.grants[grant] = turn
        thread = threading.Thread(target=self._work, args=(identity, grant, turn), daemon=True)
        thread.start()
        return identity

    def get_job(self, identity: str, conversation: str):
        with self.lock:
            turn = self.jobs.get(identity)
        if turn is None or not secrets.compare_digest(turn.conversation, conversation):
            raise InputError("Turn is unavailable")
        return turn

    def cancel(self, identity: str, conversation: str):
        turn = self.get_job(identity, conversation)
        turn.scope.stop.set()
        return turn.view()

    def _work(self, identity, grant, turn):
        def stage(value, **progress):
            with self.lock:
                if not turn.scope.stop.is_set():
                    turn.stage = value
                    turn.progress = progress

        try:
            with self.lock:
                history = list(self.history.get(turn.conversation, ())[-6:])
            targets = export_targets(turn.question)
            from_mail = turn.exam_mail_subject or (requests_gmail(turn.question) and gmail_subject(turn.question))
            settled = self._local_source_workflow(turn, stage, identity, history)
            if settled is None:
                settled = self._local_reply(turn)
            if settled is None:
                settled = self._local_bm25_reply(turn, stage)
            if settled is None and (action := music_command(turn.question)):
                settled = self._music_reply(turn, identity, *action)
            if settled is None:
                settled = self._reading_lab_followup(turn, history)
            if settled is None and (GITHUB_OPEN.fullmatch(turn.question) or GITHUB_RECENT.match(turn.question)):
                settled = self._open_github_repository(turn)
            if settled is None and normalized(turn.question).strip(" ¿?") == "qué" and history:
                previous = next((item for item in reversed(history) if item["sources"]), None)
                if previous:
                    settled = Answers._empty("local", previous["answer"])
                    settled["evidence"] = previous["sources"]
            if settled is None and targets and not (from_mail and CREATE_EXAM.search(turn.question)):
                settled = self._mail_exam_pdf_reply(turn, stage, identity, targets)
            if settled is None:
                mail_subject = gmail_subject(turn.question) if requests_gmail(turn.question) else None
                github_request = turn.question[mail_subject.end():] if mail_subject else turn.question
                infographic_push = infographic_publication(github_request, pending=turn.pending_infographic_publication)
                if not mail_subject and not infographic_push:
                    settled = self._publish_generated_artifact(turn, stage, github_request, history)
                turn.pending_infographic_publication = False
                if settled is None and infographic_push:
                    if infographic_push["ambiguous"]:
                        turn.pending_infographic_publication = True
                        turn.pending_infographic_visual = turn.pending_infographic_visual or self._latest_infographic(turn)
                        settled = Answers._empty("clarification", "Which GitHub repository should receive the infographic?")
                    elif infographic_push["generate"]:
                        settled = (self._comparison_graphic_followup(turn) or self._follow_web_source(turn, stage)
                                   or self._selected_archive_reply(turn, stage, identity, history))
                        if settled and settled.get("paper_infographic"):
                            publication = self._publish_website(turn, stage, github_request, infographic_push["creation"],
                                                                infographic=settled["paper_infographic"],
                                                                target=infographic_push["target"], same=infographic_push["same"])
                            settled["answer"] += " " + publication["answer"]
                            settled["status"] = publication["status"]
                            for key in ("links", "github_repository", "github_publication"):
                                if key in publication:
                                    settled[key] = publication[key]
                        elif settled is None:
                            settled = Answers._empty("clarification", "Select a source for the infographic, then I can publish it.")
                    else:
                        settled = self._publish_website(turn, stage, github_request, infographic_push["creation"],
                                                        infographic=True, target=infographic_push["target"],
                                                        same=infographic_push["same"])
            if settled is None:
                creation = CREATE_REPOSITORY.search(github_request)
                publish = not GITHUB_WRITE_NEGATION.search(github_request) and (
                    creation or (PUBLISH_SITE.search(github_request) and EXPLICIT_SITE.search(github_request))
                )
                settled = self._mail_menu_site(turn, stage, identity)
                if publish and settled is None:
                    settled = self._publish_website(turn, stage, github_request, creation)
                elif publish and settled.get("mail_menu_site"):
                    github = self._publish_website(turn, stage, github_request, creation, website=turn.mail_assets[0])
                    settled["answer"] += " " + github["answer"]
                    if github["status"] != "local":
                        settled["status"] = github["status"]
                    for key in ("links", "github_repository", "github_publication"):
                        if key in github:
                            settled[key] = github[key]
            if settled is None:
                settled = self._mail_workbook_reply(turn, stage, identity)
            if settled is None:
                settled = self._mail_exam_reply(turn, stage, identity, targets)
            if settled is None:
                settled = self._follow_mail_workbooks(turn, stage)
            if settled is None:
                settled = self._retail_workflow(turn, stage, history)
            if settled is None:
                settled = self._branch_location_reply(turn, stage)
            if settled is None:
                settled = self._store_sales_reply(turn, stage)
            if settled is None:
                settled = self._purchase_order_reply(turn, stage)
            if settled is None:
                settled = self._organization_reply(turn, stage)
            if settled is None:
                settled = self._academic_program_search(turn, stage)
            if settled is None:
                settled = self._curriculum_reply(turn, stage, history)
            if settled is None:
                settled = self._requested_reviewer(turn, stage)
            if settled is None:
                settled = self._study_followup(turn, stage)
            if settled is None:
                settled = self._comparison_graphic_followup(turn)
            if settled is None:
                settled = self._standalone_research_reply(turn, stage)
            if settled is None and (
                self._archive_literature_request(turn.continued_question or turn.question)
                or self._specified_public_comparison(turn.continued_question or turn.question)
                or BIBLIOGRAPHY_AVAILABILITY.search(turn.continued_question or turn.question)
            ):
                settled = self._selected_archive_reply(turn, stage, identity, history)
            if settled is None:
                settled = self._latest_arxiv(turn, stage)
            if settled is None:
                settled = self._archive_research_followup(turn, identity, stage)
            if settled is None:
                settled = self._follow_bibliography(turn, stage)
            if settled is None and self._scholarly_followup(turn) == "download":
                settled = self._download_scholarly_sources(turn, stage)
            if settled is None and turn.scope.collection and (
                self._is_public_paper_comparison(turn) or self._scholarly_followup(turn) == "compare"
            ):
                settled = self._selected_archive_reply(turn, stage, identity, history)
            if settled is None:
                settled = self._follow_web_source(turn, stage)
            if settled is None:
                settled = self._requested_scholarly_paper(turn, stage)
            if settled is None:
                settled = self._selected_fact_reply(turn, stage)
            question = turn.continued_question or turn.question
            archive_first = bool(turn.scope.collection and not WEB.search(question) and
                                 (public_lookup.PRIVATE.search(question) or not public_lookup.FRESH.search(question)))
            if settled is None and (lookup := public_lookup.requested(turn.continued_question or turn.question)):
                if not archive_first or lookup.kind == "clock":
                    settled = self._implicit_public_reply(turn, lookup, stage)
            if settled is None and INFOGRAPHIC_READ.search(turn.question):
                visuals = [item["infographic"] for item in reversed(history)
                           if item["collection"] == turn.scope.collection and item.get("infographic")]
                if visuals:
                    settled = self._read_paper_infographic(turn.scope, visuals)
            if settled is None and turn.scope.collection and re.search(r"\bmy\b", turn.question, re.I):
                settled = self._named_documents(turn, stage)
            if settled is None and BOOKSHELF.search(turn.question):
                settled = self._requested_overview(turn, stage)
            if settled is None:
                settled = self._selected_archive_reply(turn, stage, identity, history)
            if settled is None:
                settled = self._requested_pdf_section(turn, stage)
            if settled is None and (action := pdf_command(turn.question)):
                settled = self._pdf_reply(turn, identity, *action)
                if settled is None and action[0] == "maybe_open":
                    settled = self._open_presentation(turn, identity, action[1], stage)
            if settled is None:
                settled = self._inspect_saved_archive(turn, stage)
            if settled is None:
                settled = self._named_documents(turn, stage)
            if settled is None and turn.scope.local_source and not WEB.search(turn.question):
                settled = self._answer_local_contents(turn, stage)
            if settled is None:
                settled = self._uploaded_diagram(turn, stage)
            if settled is None:
                settled = self._selected_raster(turn, stage)
            if settled is None and (overview := self._requested_overview(turn, stage)) is not None:
                settled = overview
            if settled is None:
                settled = self._answer_recent_read(turn, stage)
            if settled is None and not archive_first and not WEB.search(question):
                settled = self._planned_public_reply(turn, stage)
            if settled is None:
                archive = self._requested_archive(turn, stage, identity)
                if isinstance(archive, dict):
                    settled = archive
                elif archive and not archive[0]:
                    settled = Answers._empty("local", "The ZIP is downloaded and its files are extracted on the Pi.")
                    settled["archive"] = archive[1]
                    settled["artifacts"] = archive[1].get("downloads", [])
                else:
                    mixed = False
                    required_urls = set()
                    web = None
                    if archive_first and not archive:
                        turn.scope.allow_web = False
                        stage("reading_document")
                    elif not archive:
                        mixed = self._reference_scope(turn)
                        web = self._requested_web(turn, mixed, stage)
                    if isinstance(web, dict):
                        settled = web
                    elif turn.scope.compare_archive_results and not web and not archive:
                        settled = self._compare_archive_results(turn, stage)
                    else:
                        selected = self._selected_pdf_pages(turn.scope) if (
                            not archive and not web and len(local_source.question_parts(question)) == 1
                        ) else []
                        question = turn.continued_question or turn.question
                        records = archive[0] if archive else ([] if web and not mixed else
                                                              selected or self.search(turn.scope, question, 7))
                        if not archive and not web and not selected:
                            records = self._compound_document_records(turn.scope, question, records)
                        if web:
                            external, required_urls, resolved_title, question = web
                            records.extend(external)
                        if not records and history and turn.scope.collection:
                            records = self.search(turn.scope, history[-1]["question"] + " " + turn.question, 7)
                        if not records and turn.scope.collection and not web and not archive and not turn.scope.reference_only:
                            records = [{**part, "collection": turn.scope.collection}
                                       for part in self.library.opening(turn.scope.collection, 7)]
                        settled = self._explicit_page_title(turn.scope, question, records, required_urls) if web and not mixed else None
                        if (settled is None and web and resolved_title and not mixed
                                and re.fullmatch(r"(?:please )?(?:search the web|look online) for (?:information (?:regarding|about|on) )?"
                                                 r"(?:the )?(?:document |paper |article |pdf )?" + re.escape(resolved_title) + r"[.!?]*", question, re.I)):
                            found_urls = {item["url"] for item in external if item.get("url")}
                            settled = self._explicit_page_title(turn.scope, "Tell me the title and topic.", external, found_urls)
                        if (settled is None and web and not mixed and not resolved_title and turn.web_context and turn.web_context.sources
                                and is_source_lookup(question)):
                            settled = self._found_web_sources(turn.scope, turn.web_context, external)
                        if settled is None:
                            try:
                                if selected and not re.search(
                                    r"\b(?:download|export|create|generate|render|run|execute|search|calculate|plot)\b",
                                    question, re.I,
                                ):
                                    settled = self._answer_pdf_content(question, turn.scope, selected, stage, history)
                                else:
                                    settled = self.answers.answer(question, turn.scope, records=records,
                                                                  grant="" if archive or web else grant,
                                                                  history=() if archive or web else history, on_event=stage,
                                                                  deadline_seconds=50 if archive else None)
                                if not selected and not archive and not web and settled["status"] == "unknown":
                                    if not settled["artifacts"]:
                                        focused_pdf = self._selected_pdf_heading(turn.scope, question)
                                        if focused_pdf:
                                            settled = self._answer_pdf_content(question, turn.scope, focused_pdf, stage)
                                        else:
                                            settled = self._retry_collection_question(turn, question, records, stage) or settled
                            except Interrupted:
                                raise
                            except BackendError as exc:
                                if archive:
                                    settled = Answers._empty("unknown", "")
                                elif web and not mixed and turn.web_context and turn.web_context.sources:
                                    settled = self._found_web_sources(turn.scope, turn.web_context, external, partial=True)
                                elif (isinstance(exc, InvalidModelOutput) and not selected and turn.scope.collection
                                      and records and all(item["source"].casefold().endswith(".pdf") for item in records)):
                                    focused_pdf = self._selected_pdf_heading(turn.scope, question)
                                    settled = self._answer_pdf_content(question, turn.scope, focused_pdf or records, stage)
                                else:
                                    raise
                        if web and resolved_title and not mixed and settled["status"] == "unknown":
                            settled = self.answers.answer(
                                question + " Use a short exact excerpt from the page opening to establish the title and topic.",
                                turn.scope, records=records, on_event=stage)
                        if web and settled["status"] == "answered" and resolved_title:
                            settled["answer"] = f"I used the open PDF’s title, {resolved_title}. " + settled["answer"]
                    if archive:
                        if not any(Path(item.get("archive_member", "")).stem.casefold() not in {"", "readme", "index"}
                                   for item in settled["evidence"]):
                            detail = ("The ZIP and its extracted files are saved on the Pi." if archive[1].get("downloads")
                                      else "I inspected readable members from the ZIP.")
                            settled = self._archive_summary_fallback(turn, archive[0])
                            if settled is None:
                                settled = Answers._empty("unknown", detail + " I couldn’t verify an answer from the extracted text.")
                            else:
                                settled["answer"] = detail + " " + settled["answer"]
                        settled["archive"] = archive[1]
                        settled["artifacts"].extend(archive[1].get("downloads", []))
                    elif (mixed or required_urls) and settled["status"] in {"answered", "unknown"}:
                        citations = settled["evidence"]
                        cited_web = {item["url"] for item in citations if item.get("url") and item.get("kind") == "external"}
                        if mixed and not (any(item.get("collection") for item in citations) and cited_web):
                            settled = Answers._empty("unknown", "I couldn’t verify both the local and web sides of the comparison.")
                        elif required_urls and not required_urls.issubset(cited_web):
                            settled = Answers._empty("unknown", "I opened the requested web source, but couldn’t verify the answer from it.")
                    if web and not isinstance(web, dict) and turn.web_context and turn.web_context.sources:
                        selected = {item.get("url") for item in settled["evidence"]}
                        matching = [item for item in turn.web_context.sources if item.url in selected]
                        if len(matching) == 1:
                            turn.web_context = WebContext(turn.web_context.sources, matching[0])
                        settled.setdefault("links", turn.web_context.links())
            if turn.web_context is None and not requests_gmail(turn.question) and settled["status"] == "answered" and settled["evidence"]:
                promoted = {}
                for citation in settled["evidence"]:
                    observed = turn.scope.evidence.get(citation.get("evidence_id"), {})
                    if not (observed.get("web_title") and observed.get("retrieved_at") and observed.get("url", "").startswith("https://")):
                        break
                    source = WebSource(observed["web_title"], observed["url"])
                    promoted[source.url] = source
                else:
                    turn.web_context = WebContext(tuple(promoted.values()))
                    settled.setdefault("links", turn.web_context.links())
            if (settled["status"] == "unknown" and settled["answer"] == "I don't know" and not turn.continued_question
                    and 2 <= len(tokens(turn.question)) <= 4 and not re.search(r"\?|\b(?:what|who|where|how|why|which|read|open|list|find|play|search)\b", turn.question, re.I)):
                settled = Answers._empty("clarification", "I didn’t catch what you wanted me to do. Could you rephrase the request?")
            with self.lock:
                if turn.scope.stop.is_set() or self.current.get(turn.conversation) != identity:
                    raise Interrupted("Request was stopped")
                if (settled["status"] in {"answered", "local"} and not settled.get("paper_infographic")
                        and re.search(r"\b(?:compare|contrast|comparison between|differences|similarities)\b",
                                      turn.continued_question or turn.question, re.I)):
                    evidence = [item for item in settled["evidence"] if item.get("source") and item.get("quotes")]
                    if len({item["source"] for item in evidence}) >= 2:
                        member = next((item["archive_member"] for item in evidence if item.get("archive_member")), "")
                        turn.comparison = {"status": "answered", "answer": settled["answer"], "evidence": evidence,
                                           "links": settled.get("links", []), "member": member}
                receipt = {"id": identity, "question": turn.question, "origin": turn.origin,
                           **{key: settled[key] for key in ("status", "answer", "claims", "evidence", "artifacts")}}
                if turn.scope.local_source:
                    receipt["local_source"] = str(turn.scope.local_source)
                if settled.get("steps"):
                    receipt["steps"] = settled["steps"]
                if settled.get("mail_menu_site"):
                    receipt["artifacts"] = [{key: value for key, value in item.items() if key != "preview_url"}
                                            for item in settled["artifacts"]]
                if settled.get("archive"):
                    receipt["archive"] = {name: item for name, item in settled["archive"].items() if name != "downloads"}
                    if not receipt["archive"].get("uploaded"):
                        self.open_archives[turn.conversation] = receipt["archive"]
                elif turn.archive_focus and settled["status"] in {"local", "answered"}:
                    self.open_archives[turn.conversation] = turn.archive_focus
                if turn.study_focus and settled["status"] == "answered":
                    self.open_studies[turn.conversation] = turn.study_focus
                if turn.mail_assets and settled.get("gmail_workbooks"):
                    self.open_mail_workbooks[turn.conversation] = turn.mail_assets
                if turn.mail_exam and (settled.get("mail_exam") or settled.get("mail_exam_export")):
                    self.open_mail_exams[turn.conversation] = turn.mail_exam
                if settled.get("music"):
                    receipt["music"] = {key: value for key, value in settled["music"].items() if key != "url"}
                    if turn.music_path:
                        self.current_music[turn.conversation] = turn.music_path
                    elif settled["music"]["action"] == "stop":
                        self.current_music.pop(turn.conversation, None)
                if settled["status"] == "farewell":
                    self.current_music.pop(turn.conversation, None)
                    self.web_contexts.pop(turn.conversation, None)
                    self.bibliographies.pop(turn.conversation, None)
                    self.open_studies.pop(turn.conversation, None)
                    self.open_mail_workbooks.pop(turn.conversation, None)
                    self.open_mail_exams.pop(turn.conversation, None)
                if turn.web_context is not None and turn.web_context.sources:
                    self.web_contexts[turn.conversation] = turn.web_context
                elif turn.web_context is not None or settled.get("document") or settled.get("presentation") or turn.named_source or settled.get("archive"):
                    self.web_contexts.pop(turn.conversation, None)
                if turn.bibliography:
                    self.bibliographies[turn.conversation] = turn.bibliography
                elif previous_bibliography := self.bibliographies.get(turn.conversation):
                    if turn.scope.collection != previous_bibliography.collection or (
                        not turn.scope.collection and
                        (settled.get("document") or settled.get("presentation") or turn.named_source or settled.get("archive"))
                    ):
                        self.bibliographies.pop(turn.conversation, None)
                    elif previous_bibliography.active:
                        self.bibliographies[turn.conversation] = replace(previous_bibliography, active=None)
                if "links" in settled:
                    receipt["links"] = settled["links"]
                if turn.named_source and settled["status"] in {"local", "answered", "invalid"}:
                    self.open_documents[turn.conversation] = turn.named_source
                elif settled["status"] == "farewell" or settled.get("document") or settled.get("archive") or settled.get("evidence"):
                    self.open_documents.pop(turn.conversation, None)
                for key in ("inventory", "retrieval", "coverage", "language", "read_full", "speech_text", "study_review", "study_diagrams", "study_experiment",
                            "arxiv_lookup", "arxiv_paper", "gmail_workbooks", "mail_workbook_query", "mail_exam",
                            "mail_exam_export", "exam_pdf_links", "mail_menu_site",
                            "github_repository", "github_publication", "retail_dashboard"):
                    if key in settled:
                        receipt[key] = settled[key]
                if (settled.get("arxiv_paper") or turn.confirmed_archive or settled.get("curriculum")) and turn.continued_question:
                    receipt["continued_question"] = turn.continued_question
                if settled.get("presentation"):
                    receipt["presentation"] = {key: val for key, val in settled["presentation"].items() if key != "slides"}
                if document := settled.get("document"):
                    receipt["document"] = {key: value for key, value in document.items() if not key.endswith("_url")}
                    if turn.pdf_page:
                        self.open_pdfs[turn.conversation] = turn.pdf_page
                    elif document.get("action") == "close":
                        self.open_pdfs.pop(turn.conversation, None)
                with self.receipts.open("a", encoding="utf-8") as log:
                    log.write(json.dumps(receipt, ensure_ascii=False) + "\n")
                history.append({"question": turn.question, "answer": settled["answer"],
                                "sources": settled["evidence"][:8], "collection": turn.scope.collection,
                                "archive_read_members": turn.archive_read_members,
                                "infographic": settled.get("paper_infographic"),
                                "retail_dashboard": settled.get("retail_dashboard"),
                                "course": settled.get("course"), "teaching_plan": settled.get("teaching_plan"),
                                "teaching_source": turn.teaching_source})
                self.history[turn.conversation] = history[-8:]
                if turn.selected_source and settled["status"] in {"local", "answered"}:
                    settled.setdefault("selected_source", turn.selected_source)
                turn.result, turn.stage = settled, "completed"
        except Exception as exc:
            with self.lock:
                turn.stage = "cancelled" if turn.scope.stop.is_set() else "failed"
                turn.error = response_error(exc)
        finally:
            with self.lock:
                self.grants.pop(grant, None)
                turn.elapsed = time.monotonic() - turn.started

    def _local_source_workflow(self, turn, stage, identity, history):
        request = local_source.requested(turn.question)
        if request is None:
            return None
        scope = turn.scope
        scope.collection = ""
        scope.local_source = None
        turn.program_evidence = None
        root = self.folders.get(request.root)
        if root is None or not root.is_dir() or root.is_symlink():
            return Answers._empty("blocked", f"The Pi’s {request.root} folder is unavailable.")
        stage("finding_local_source")
        relocated = False
        try:
            found = local_source.find(root, request.name, archive=request.archive, stop=scope.stop,
                                      recursive=request.root != "Home")
            alternative = []
            if not found and request.archive and request.steps:
                stem = re.sub(r"[ _-]+(?:documents|files|archive)$", "", Path(request.name).stem, flags=re.I)
                alternative = local_source.find(root, stem, archive=False, stop=scope.stop,
                                                recursive=request.root != "Home")
            found = found or list(alternative)
            if not found and not request.exact_location:
                for label, candidate in self.folders.items():
                    if label == request.root or not candidate.is_dir() or candidate.is_symlink():
                        continue
                    found.extend(local_source.find(candidate, request.name, archive=request.archive, stop=scope.stop,
                                                   recursive=label != "Home"))
                found = sorted(set(found))
                relocated = bool(found)
        except (InputError, OSError) as exc:
            return Answers._empty("blocked", response_error(exc))
        if len(found) > 1:
            location = Answers._empty("clarification", "I found more than one match. Which path should I use?\n"
                                      + "\n".join(map(str, found[:6])))
        elif found:
            path = found[0]
            try:
                location = self._describe_local_source(turn, stage, identity, path)
            except (InputError, OSError, zipfile.BadZipFile) as exc:
                location = Answers._empty("blocked", f"I found {path}, but couldn't read it. {response_error(exc)}")
            else:
                scope.local_source = path
                if alternative:
                    location["answer"] = (f"I couldn't find {request.name} in {request.root}. "
                                          + location["answer"])
                if relocated:
                    location["answer"] = f"I couldn't find {request.name} under {request.root}. " + location["answer"]
        else:
            location = Answers._empty("unknown", f"I couldn't find {request.name} in the requested Pi folders.")
        if re.search(r"\bBM25\b", turn.question, re.I) and scope.local_source:
            return self._answer_local_steps(turn, stage, history, location, (turn.question,))
        if scope.local_source and (dashboard := self._retail_workflow(turn, stage, history)):
            dashboard["answer"] = location["answer"] + "\n\n" + dashboard["answer"]
            for key in ("inventory", "archive"):
                if key in location:
                    dashboard[key] = location[key]
            return dashboard
        if (scope.local_source and re.search(r"\b(?:curriculum|syllabus|course)\b", turn.question, re.I)
                and not organization.requested(turn.question) and not academic_web.COMPARE.search(turn.question)
                and not academic_web.PROGRAM.search(turn.question)):
            reply = self._publish_generated_artifact(turn, stage, turn.question, history) if artifact_publication(turn.question) else None
            reply = reply or self._curriculum_reply(turn, stage, history)
            if reply:
                reply["answer"] = location["answer"] + "\n\n" + reply["answer"]
                reply.update({key: location[key] for key in ("inventory", "archive") if key in location})
                return reply
        if not request.steps:
            return location
        return self._answer_local_steps(turn, stage, history, location, request.steps)

    def _describe_local_source(self, turn, stage, identity, path):
        if path.is_dir():
            contents = inventory(path)
            location = Answers._empty("local", f"I found the local folder {path}. It contains "
                                      f"{contents['file_count']} files and {contents['folder_count']} subfolders.")
            location["inventory"] = {"folder": path.name, "path": str(path), **contents}
            return location
        stage("reading_archive")
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
            stream.seek(0)
            with zipfile.ZipFile(stream) as archive:
                members = archive_members(archive, max_member=MAX_FULL_ARCHIVE, max_expanded=MAX_FULL_EXPANDED)
        location = self._uploaded_archive_inventory(turn, stage, identity, path.name, digest, None, members, False)
        location["answer"] = f"I found {path} on the Pi. " + location["answer"]
        location["archive"].update(uploaded=False, local_path=str(path), download_mode="local_inventory")
        return location

    def _answer_local_steps(self, turn, stage, history, location, steps):
        replies = [location]
        scope = turn.scope
        for step in steps:
            if scope.stop.is_set():
                raise Interrupted("Request was stopped")
            task = replace(turn, question=step, continued_question="", web_context=None)
            try:
                reply = (self._local_bm25_reply(task, stage) or self._branch_location_reply(task, stage)
                         or self._store_sales_reply(task, stage)
                         or self._purchase_order_reply(task, stage)
                         or self._latest_arxiv(task, stage) or self._organization_reply(task, stage)
                         or self._academic_program_search(task, stage) or self._curriculum_reply(task, stage, history))
                if reply is None and scope.local_source:
                    reply = self._answer_local_contents(task, stage)
            except Interrupted:
                raise
            except (InputError, BackendError, InvalidModelOutput, OSError, PyPdfError, zipfile.BadZipFile) as exc:
                reply = Answers._empty("blocked", response_error(exc))
            if reply is None:
                reply = Answers._empty("unknown", "I couldn't verify this step from the available sources.")
            if reply["status"] not in {"local", "answered"}:
                reply["answer"] = step + "\n" + reply["answer"]
            replies.append(reply)
            turn.program_evidence = task.program_evidence
            if reply.get("retrieval"):
                location["retrieval"] = reply["retrieval"]
            if task.web_context and task.web_context.sources:
                previous = turn.web_context.sources if turn.web_context else ()
                turn.web_context = WebContext(tuple(dict.fromkeys((*previous, *task.web_context.sources))))
        answered = any(reply["status"] in {"local", "answered"} for reply in replies[1:])
        location["status"] = "answered" if answered else location["status"]
        location["answer"] = "\n\n".join(reply["answer"] for reply in replies)
        location["steps"] = [{"request": step, "status": reply["status"]} for step, reply in zip(steps, replies[1:])]
        evidence = {}
        for reply in replies:
            for item in reply["evidence"]:
                existing = evidence.get(item["evidence_id"])
                if existing:
                    existing["quotes"] = list(dict.fromkeys((*existing.get("quotes", []), *item.get("quotes", []))))
                else:
                    evidence[item["evidence_id"]] = {**item}
        location["evidence"] = list(evidence.values())
        for field, key in (("links", "url"), ("artifacts", "url")):
            values = {item[key]: item for reply in replies for item in reply.get(field, []) if item.get(key)}
            if values:
                location[field] = list(values.values())
        location["tables"] = [table for reply in replies for table in
                              (reply.get("tables") or ([reply["table"]] if reply.get("table") else []))]
        spoken = [reply["speech_text"] for reply in replies if reply.get("speech_text")]
        if spoken:
            location["speech_text"] = " ".join(spoken)
        return location

    def _local_reply(self, turn: Turn):
        if PLAYBACK_COMMAND.fullmatch(turn.question):
            return Answers._empty("local", "Playback stopped.")
        if is_farewell(turn.question):
            return Answers._empty("farewell", "Goodbye.")
        spoken = normalized(turn.question).strip(" ¿?¡!.")
        if spoken in {"thanks", "thank you", "thanks voicepi", "thank you voicepi", "okay", "ok", "all right", "got it",
                      "muy bien", "gracias", "muchas gracias"}:
            return Answers._empty("local", "")
        if re.fullmatch(r"(?:puedes hablar|hablas|habla|sabes hablar) (?:en )?(?:español|castellano)", spoken):
            try:
                reply = object_result(self.hermes.ask(
                    "You can converse in Spanish. Reply to this language preference in Spanish. "
                    "Return an object with a short 'message'. No tools are available.",
                    turn.question, timeout=6, stop=turn.scope.stop))
                message = reply.get("message")
                if isinstance(message, str) and message.strip():
                    return {**Answers._empty("conversation", message.strip()[:400]), "language": "es"}
            except (BackendError, InvalidModelOutput):
                if turn.scope.stop.is_set():
                    raise Interrupted("Request was stopped")
            return Answers._empty("unknown", "I couldn’t complete a conversational reply.")
        if re.fullmatch(
            r"(?:i(?: will|'ll|’ll) )?repeat (?:the |my )?question"
            r"|let['’]s (?:do|try) (?:it|that) again(?:[., ]+i(?: will|'ll|’ll) give(?: again)? (?:the |my )?instructions(?: again)?)?",
            spoken,
        ):
            return Answers._empty("local", "")
        if folder := inventory_request(turn.question):
            if turn.scope.collection:
                manifest = self.uploads / turn.scope.collection / "manifest.json"
                if manifest.is_file():
                    name = json.loads(manifest.read_text(encoding="utf-8")).get("name", "")
                    stem = " ".join(tokens(Path(name).stem))
                    if name.casefold().endswith(".zip") and stem and re.search(
                            r"\b" + re.escape(stem) + r"\b", " ".join(tokens(turn.question))):
                        return None
            path = self.folders.get(folder)
            if path is None or (folder == "Bookshelf" and path.is_symlink()):
                return Answers._empty("blocked", "I couldn’t access the Bookshelf folder on this Pi.")
            if folder == "Workspace" and not os.getenv("VOICEPI_WORKSPACE_DIR"):
                path.mkdir(mode=0o700, exist_ok=True)
            try:
                contents = inventory(path)
            except (InputError, OSError) as exc:
                return Answers._empty("blocked", f"I couldn’t list {folder}. {response_error(exc)}")
            qualifier = "at least " if contents["truncated"] else ""
            count = contents["file_count"]
            folders = contents["folder_count"]
            subfolders = "subfolder" if folders == 1 else "subfolders"
            answer = Answers._empty("local", f"The Pi’s {folder} folder has {qualifier}{count} files and {folders} {subfolders}.")
            if contents["files"]:
                answer["answer"] += " " + ", ".join(contents["files"][:6]) + "."
            if count > 6 or folders:
                answer["answer"] += " The listing is in the conversation."
            answer["inventory"] = {"folder": folder, "path": str(path), **contents}
            return answer
        if requests_gmail(turn.question):
            if not self.mail_configured():
                return Answers._empty(
                    "blocked",
                    "Gmail isn’t connected on this Pi. You can connect Gmail or upload the files in Sources.",
                )
            if not turn.scope.allow_mail:
                return Answers._empty("blocked", "Gmail reads are disabled for this request.")
        return None

    def _organization_reply(self, turn, stage):
        scope, question = turn.scope, turn.continued_question or turn.question
        if not (scope.collection or scope.local_source) or requests_gmail(question) or not organization.requested(question):
            return None
        pdfs = self._source_names(scope, suffix=".pdf")
        charts = [source for source in pdfs if re.search(r"org[ _-]*chart|organi[sz]at|hierarchy|organi[sz]ogram",
                                                        Path(source).stem, re.I)]
        if not charts and len(pdfs) > 6:
            return None
        stage("reading_document")

        def documents(sources):
            for source in sources:
                if scope.stop.is_set():
                    raise Interrupted("Request was stopped")
                try:
                    yield source, self._source_content(scope, source)
                except (InputError, OSError, zipfile.BadZipFile):
                    continue

        chart = None
        chart_source = ""
        for source, raw in documents((charts or pdfs)[:6]):
            try:
                chart = organization.read_chart(source, raw)
            except (PyPdfError, OSError, ValueError, TypeError):
                continue
            if chart:
                chart_source = source
                break
        if chart is None:
            return None
        unnamed_comparison = re.fullmatch(r"(?:please\s+)?compare\s+(?:the|this|our)\s+"
                                          r"org(?:ani[sz]ation(?:al)?)?\s+chart[.!?]*", question.strip(), re.I)
        external = bool(academic_web.COMPARE.search(question)
                        and (academic_web.INSTITUTION.search(question) or unnamed_comparison)
                        and not academic_web.LOCAL_ONLY.search(question))
        other_pdfs = [source for source in pdfs if source != chart_source]
        catalogs = [source for source in other_pdfs if re.search(
            r"curricul|catalog|programme?|flowchart|course[ _-]+(?:flow|plan|descript)", Path(source).stem, re.I)]
        catalog = self._academic_catalog(documents((catalogs or other_pdfs)[:6]), scope) if (
            external or organization.SUBJECT.search(question)) else None
        if external:
            pages = list(dict.fromkeys(node.page for node in chart.nodes))
            if catalog and catalog.overview_page:
                pages.append(catalog.overview_page)
            deans = [node.unit for node in chart.nodes if node.title.casefold() == "dean"]
            field = re.sub(r"^(?:School|College|Faculty) of\s+", "", deans[0], flags=re.I) if deans else "academic divisions"
            field = re.sub(r"\bAI\b", "artificial intelligence", field, flags=re.I).replace("&", "and")
            short_field = re.split(r"\s+and\s+", field, maxsplit=1, flags=re.I)[0]
            queries = [f'"College of {short_field}" departments {field}',
                       f'"School of {short_field}" department chairs leadership']
            return self._answer_with_university_sources(turn, stage, question, queries, pages, chart=chart)
        message, pages, tables = organization.report(chart, question, catalog)
        combined = curriculum_analysis.analyze(catalog, question) if catalog and curriculum_analysis.requested(question) else None
        if combined and combined.sections:
            message = "\n\n".join([*combined.sections, message])
            pages = [*combined.pages, *pages]
            tables = [*combined.tables, *tables]
        result = self._catalog_answer(scope, question, message, pages, tables[0] if len(tables) == 1 else None)
        if len(tables) > 1:
            result["tables"] = [{"columns": columns, "rows": rows, "total": len(rows)} for columns, rows in tables]
        if combined and combined.speech:
            result["speech_text"] = combined.speech + " The organization chart identifies the academic reporting lines. " \
                "The connections to individual courses are inferred from their subject matter."
        result["organization_chart"] = True
        return result

    def _academic_catalog(self, documents, scope):
        try:
            return curriculum.read_catalog(documents, scope.stop)
        except (InputError, PyPdfError, OSError, zipfile.BadZipFile):
            return None

    def _academic_program_search(self, turn, stage):
        question, scope = turn.continued_question or turn.question, turn.scope
        if (requests_gmail(question) or academic_web.LOCAL_ONLY.search(question)
                or not academic_web.PROGRAM.search(question)):
            return None
        sources = [source for source in self._source_names(scope, suffix=".pdf")
                   if re.search(r"curricul|catalog|course[ _-]+(?:plan|descript)", Path(source).stem, re.I)]
        catalog = self._academic_catalog(((source, self._source_content(scope, source)) for source in sources[:6]), scope) if sources else None
        if catalog and catalog.title:
            field = re.sub(r"^Bachelor of (?:Science|Arts|Engineering)(?: in| of)?\s+", "", catalog.title, flags=re.I)
            field = re.sub(r"\s*\([^()]*\)\s*$", "", field)
        elif match := re.search(r"\bwhere else (?:is|are) ([^?.!]{3,110}?) (?:being )?taught\b", question, re.I):
            field = match[1].strip()
        else:
            return None
        terms = re.sub(r"(?<!artificial )\bintelligence\b", "artificial intelligence", field, flags=re.I)
        queries = [f"{terms} bachelor university", f'"{field}" university undergraduate degree']
        return self._answer_with_university_sources(turn, stage, question, queries,
                                                    [catalog.overview_page] if catalog and catalog.overview_page else [],
                                                    program=field, sample_program=bool(catalog and catalog.sample))

    def _answer_with_university_sources(self, turn, stage, question, queries, pages, *, chart=None, program="", sample_program=False):
        scope = turn.scope
        staffing = chart is not None
        if not scope.allow_web:
            return Answers._empty("blocked", "This comparison needs public university evidence. Web access is disabled for this request.")
        stage("reading_web")
        focus = ("university academic organization departments dean chairs reporting structure faculty staffing "
                 "enrolment program objectives accreditation assessment student services" if staffing else
                 "university degree program Bachelor undergraduate official program title curriculum study qualification")
        previous = turn.program_evidence
        if program and previous and previous[0] == program and re.search(r"\b(?:found|compared|just mentioned)\b", question, re.I):
            external = list(previous[1])
        else:
            external = academic_web.read_sources(queries, focus + " " + question, scope.stop, staffing=staffing)
        if program and external:
            turn.program_evidence = (program, tuple(external))
        sources = tuple(dict.fromkeys(WebSource(record.get("web_title") or record["url"], record["url"]) for record in external))
        if not sources:
            result = self._catalog_answer(scope, question, "I couldn't verify official university pages for this comparison.", pages)
            result["status"] = "unknown"
            return result
        turn.web_context = WebContext(sources)
        guidance = (
            "Use one independently cited claim per university. Compare the responsibilities visible in the chart "
            "with those on the peer pages. Separate documented roles from inferred gaps. Make a staffing judgment "
            "only if the evidence supplies comparable staffing, workloads, and objectives."
            if staffing else
            "Use one independently cited claim per university. Name the official degree and distinguish exact title "
            "matches from comparable offerings. If the local curriculum is hypothetical, describe it as a sample plan. "
            "Related degree titles can show similarity, but a bounded search cannot prove uniqueness."
        )
        records = [page.record(scope.collection) for page in pages] + external
        result = Answers._empty("unknown", "")
        originality = bool(re.search(r"\b(?:original|unique|first of its kind)\b", question, re.I))
        try:
            result = self.answers.answer(question + "\n" + guidance + " Use short exact citations for the local and external findings.",
                                         scope, records=records, on_event=stage, deadline_seconds=52)
        except Interrupted:
            raise
        except (BackendError, InvalidModelOutput):
            pass
        cited = [item for item in result["evidence"] if item.get("kind") == "external"]
        peer_count = len({academic_web.institution_domain(item.get("url", "")) for item in cited} - {""})
        if result["status"] != "answered" or peer_count < (2 if staffing else 1):
            result = self._catalog_answer(scope, question, "I found official university sources, but couldn't verify the full comparison. "
                                          "The linked pages show the organizational or program information available from each institution.", pages)
            result["status"] = "unknown"
            programs = []
            peers = []
            for source in sources:
                source_records = [item for item in external if item["url"] == source.url]
                degree = academic_web.degree_title(source_records, queries) if not staffing else None
                roles = academic_web.leadership_roles(source_records) if staffing else []
                if degree:
                    record, title = degree
                    programs.append(f"{title} ({urlsplit(source.url).hostname})")
                    result["evidence"].append(self._web_citation(scope, record, title))
                elif roles:
                    peers.append([source.title, "; ".join(label for label, _, _ in roles)])
                    for _, record, quote in roles:
                        citation = self._web_citation(scope, record, quote)
                        existing = next((item for item in result["evidence"] if item["evidence_id"] == citation["evidence_id"]), None)
                        if existing:
                            existing["quotes"].append(quote)
                        else:
                            result["evidence"].append(citation)
                else:
                    excerpt = self._web_excerpt(source_records)
                    if excerpt:
                        record, quote = excerpt
                        result["evidence"].append(self._web_citation(scope, record, quote))
            if programs:
                result["status"] = "answered"
                result["answer"] = "I verified these comparable program titles on official university pages.\n" + "\n".join(programs)
                if originality:
                    result["answer"] += ("\nThe official titles show comparable degree offerings. Determining the provenance of the "
                                         "local curriculum would require dated drafts or documented sources for its design.")
                if sample_program:
                    result["answer"] = "The local curriculum is a hypothetical sample plan.\n\n" + result["answer"]
            if staffing and len(peers) >= 2:
                schools = {node for node in chart.nodes if node.title.casefold() == "dean" and node.unit}
                result["answer"] = (f"The {'sample ' if chart.fictional else ''}university chart shows {len(schools)} schools "
                                    f"and {len(chart.school)} department-chair roles.\n\n"
                                    + "\n".join(f"{name} lists {roles}." for name, roles in peers))
                result["table"] = {"columns": ["Official university page", "Examples of published roles"],
                                   "rows": peers, "total": len(peers)}
        if staffing:
            result["organization_chart"] = True
            if not re.search(r"\b(?:headcount|workload)\b", result["answer"], re.I):
                result["answer"] += ("\n\nA staffing verdict needs comparable headcount, enrolment, workload and budget figures. "
                                     "The organization chart alone cannot establish those figures.")
        result["links"] = turn.web_context.links()
        return result

    def _curriculum_reply(self, turn, stage, history, *, require_pdf=False):
        scope, question = turn.scope, turn.continued_question or turn.question
        requests = curriculum.curriculum_requests(question)
        convert_pdf = bool(teaching.PDF_CONVERSION.search(question) and not teaching.CREATE_TEACHING.search(question))
        previous = history[-1] if history else {}
        if convert_pdf and previous.get("teaching_source") and previous["collection"] == scope.collection:
            requests = [(question, "syllabus")]
        detailed = curriculum_analysis.requested(question)
        if (not (scope.collection or scope.local_source) or not (detailed or requests[0][1]) or requests_gmail(question)
                or organization.requested(question)):
            return None
        candidates = self._source_names(scope, suffix=".pdf")
        likely = [source for source in candidates if re.search(
            r"curricul|catalog|flowchart|programme?|course[ _-]+(?:plan|descript)", Path(source).stem, re.I)]
        if not likely and len(candidates) > 6:
            return None

        def documents():
            for source in (likely or candidates)[:8]:
                try:
                    yield source, self._source_content(scope, source)
                except (InputError, OSError, zipfile.BadZipFile):
                    continue

        stage("reading_document")
        try:
            catalog = curriculum.read_catalog(documents(), scope.stop)
        except (InputError, PyPdfError, OSError):
            return None
        if catalog is None:
            return None
        if detailed:
            report = curriculum_analysis.analyze(catalog, question)
            if report.sections or report.tables:
                result = self._catalog_answer(scope, question, "\n\n".join(report.sections) or
                                              "The curriculum lists these course requirements.", report.pages)
                tables = [{"columns": columns, "rows": rows, "total": len(rows)} for columns, rows in report.tables]
                if len(tables) == 1:
                    result["table"] = tables[0]
                    if report.table_after_intro:
                        result["table_after_intro"] = True
                elif tables:
                    result["tables"] = tables
                if report.speech:
                    result["speech_text"] = report.speech
                return result
        replies = [self._answer_catalog(turn, stage, history, catalog, part, intent, require_pdf=require_pdf)
                   for part, intent in requests]
        if len(replies) == 1:
            return replies[0]
        usable = [(part, reply) for (part, _), reply in zip(requests, replies) if reply]
        if not usable:
            return None
        combined = Answers._empty("answered" if any(reply["status"] == "answered" for _, reply in usable)
                                  else usable[0][1]["status"], "\n\n".join(
            reply["answer"] if reply else f"I couldn’t verify this part from the curriculum. {part}"
            for (part, _), reply in zip(requests, replies)))
        evidence = {item["evidence_id"]: item for _, reply in usable for item in reply["evidence"]}
        combined.update(curriculum=True, evidence=list(evidence.values()), cited=list(evidence))
        tables = [reply["table"] for _, reply in usable if reply.get("table")]
        if len(tables) == 1:
            combined["table"] = tables[0]
        elif tables:
            combined["tables"] = tables
        return combined

    def _catalog_answer(self, scope, question, message, pages=(), table=None):
        result = Answers._empty("answered", message)
        result["curriculum"] = True
        if curriculum_analysis.SPOKEN.search(question):
            result["speech_text"] = message
        unique = list(dict.fromkeys(page for page in pages if page))
        evidence = scope.add([page.record(scope.collection) for page in unique])
        identifiers = set(curriculum.codes(question))
        words = set(tokens(question)) - STOP
        def relevance(line):
            return (bool(identifiers.intersection(curriculum.codes(line))), len(words.intersection(tokens(line))))
        for item, page in zip(evidence, unique):
            lines = [" ".join(line.split()) for line in page.body.splitlines() if line.strip()]
            item["quotes"] = [line for line in sorted(lines[1:], key=relevance, reverse=True)[:3] if len(line) <= 320]
        result["evidence"] = evidence
        result["cited"] = [item["evidence_id"] for item in result["evidence"]]
        if table:
            columns, rows = table
            result["table"] = {"columns": columns, "rows": rows, "total": len(rows)}
        return result

    def _answer_catalog(self, turn, stage, history, catalog, question, intent, *, require_pdf=False):
        scope = turn.scope
        previous = next((item for item in reversed(history)
                         if item["collection"] == scope.collection and item.get("course")), {})
        program = catalog.title or "the program"
        sample = " The documents describe a hypothetical sample curriculum." if catalog.sample else ""

        def answer(message, pages=(), table=None):
            return self._catalog_answer(scope, question, message, pages, table)

        if intent == "units" and catalog.units is not None:
            count = f" and has {len(catalog.courses)} courses" if re.search(r"\bcourses\b", question, re.I) else ""
            return answer(f"{program} requires {catalog.units} units{count} across {len(catalog.terms)} semesters."
                          + sample, [catalog.overview_page, *catalog.flow[:1]])
        if intent == "categories" and catalog.categories:
            values = [[name, code, count, units] for code, (name, count, units) in catalog.categories.items()]
            return answer("The curriculum lists " + ", ".join(item[0] for item in values) + ".",
                          [catalog.overview_page], (["Category", "Prefix", "Courses", "Units"], values))
        if intent in {"subjects", "term"}:
            prefix = curriculum.category_prefix(catalog, question)
            term = curriculum.term_selection(question) if intent == "term" else None
            selected = [course for course in catalog.courses.values()
                        if (not prefix or course.code.startswith(prefix + " ")) and (term is None or course.term == term)]
            if not selected:
                return Answers._empty("clarification", "Which year and semester should I list?")
            label = catalog.terms[term][0] if term in catalog.terms else (
                catalog.categories[prefix][0] if prefix else program)
            listing = "; ".join(course.label for course in selected) if prefix or len(selected) <= 10 else ""
            summary = f"{label} has {len(selected)} listed courses totaling {sum(item.units for item in selected)} units."
            mismatches = curriculum.category_counts(catalog, prefix) if term is None else []
            for name, stated, parsed in mismatches:
                summary += f" The summary lists {stated} {name} courses, and the semester tables show {parsed}."
            if listing:
                summary += " " + listing + "."
            return answer(summary, [catalog.overview_page, *curriculum.group_pages(selected)],
                          (["Code", "Course", "Units", "Prerequisites"], curriculum.rows(selected)))
        if intent == "policy" and catalog.policies:
            lines = " ".join(catalog.policies[0].body.splitlines()[1:-1])
            matches = re.findall(r"(?:Admission|Retention|Graduation):.+?(?=\b(?:Retention|Graduation):|$)", lines, re.I)
            if matches:
                return answer(" ".join(" ".join(item.split()) for item in matches) + sample, catalog.policies)
        if intent == "capstone":
            capstones = [course for course in catalog.courses.values() if "capstone" in course.title.casefold()]
            if capstones:
                description = " ".join(
                    f"{course.label} covers {course.description[0].lower() + course.description[1:].rstrip('.')}."
                    if course.description else f"{course.label} is {course.units} units."
                    for course in capstones
                )
                return answer(description + sample, [page for course in capstones for page in course.pages()])
        if intent in {"overview", "objectives", "alignment"}:
            if intent == "objectives" and catalog.objectives:
                return answer("The stated program outcomes are to " + "; ".join(catalog.objectives) + ".",
                              [catalog.overview_page], (["Outcome"], [[item[0].upper() + item[1:]] for item in catalog.objectives]))
            if intent == "alignment" and catalog.objectives:
                mappings = []
                cited = [catalog.overview_page]
                assess_gaps = bool(re.search(r"\b(?:limited|gaps?|weak|insufficient|missing)\b", question, re.I))
                for objective in catalog.objectives:
                    target = curriculum.concept_terms(objective)
                    def relevance(course):
                        title = curriculum.concept_terms(course.title)
                        description = curriculum.concept_terms(course.description)
                        return 2 * len(title & target) + len(description & target)
                    ranked = sorted(catalog.courses.values(), key=relevance, reverse=True)
                    matches = [course for course in ranked[:4] if relevance(course) > 0]
                    row = [objective[0].upper() + objective[1:], "; ".join(course.label for course in matches)
                           or "No explicit match in the course descriptions"]
                    if assess_gaps:
                        descriptions = [f"{course.code}: {course.description}" for course in matches if course.description]
                        row.extend(["\n".join(descriptions) or "No directly related catalogue description found.",
                                    "The catalogue shows intended topics. It leaves assessed performance unverified."
                                    if descriptions else "Limited evidence in the available course descriptions."])
                    mappings.append(row)
                    cited.extend(page for course in matches for page in course.pages())
                columns = ["Stated outcome", "Courses with related content"]
                if assess_gaps:
                    columns.extend(["Topics stated in the catalogue", "Limits of the available evidence"])
                return answer("The course descriptions provide evidence of intended coverage. The mapping below is an "
                              "inference from the sample curriculum. Actual attainment would require assessment rubrics, "
                              "student work, and performance results for each outcome.", cited,
                              (columns, mappings))
            if intent == "overview" and catalog.overview:
                terms = [[name, units, "; ".join(course.label for course in catalog.courses.values() if course.term == term)]
                         for term, (name, units) in catalog.terms.items()]
                overview = catalog.overview + f" The plan lists {len(catalog.courses)} courses"
                overview += f" totaling {catalog.units} units." if catalog.units is not None else "."
                return answer(overview + sample, [catalog.overview_page, *catalog.flow[:2],
                                                 *curriculum.group_pages(catalog.courses.values())],
                              (["Semester", "Units", "Courses"], terms))
        if intent not in {"dependency", "books", "slides", "syllabus", "materials"}:
            return None
        choices = curriculum.course_selection(catalog, question, previous.get("course", ""))
        reverse = bool(curriculum_analysis.REVERSE.search(question) or re.search(r"\b(?:depends?|dependent)\b", question, re.I))
        if intent == "dependency" and len(choices) > 1 and set(curriculum.codes(question)) == set(choices):
            selected = [catalog.courses[code] for code in choices]
            descriptions = []
            cited = selected.copy()
            for course in selected:
                if reverse:
                    children = catalog.dependencies(course.code, reverse=True)[course.code]
                    cited.extend(catalog.courses[code] for code in children)
                    value = ", ".join(f"{code} ({catalog.courses[code].title})" for code in children) or "None listed"
                else:
                    value = course.requires
                descriptions.append([course.code, course.title, value])
            label = "Direct dependents" if reverse else "Direct prerequisites"
            return answer(" ".join(f"{label} for {code}: {value}." for code, _, value in descriptions),
                          curriculum.group_pages(cited), (["Code", "Course", label], descriptions))
        if len(choices) != 1:
            detail = f" I found {', '.join(choices[:8])}." if choices else ""
            return Answers._empty("clarification", "Which course code should I use?" + detail)
        code = choices[0]
        course = catalog.courses[code]
        if intent == "dependency":
            recursive = bool(re.search(r"\b(?:entire|trace|chain|sequence|transitive|indirect)\b", question, re.I))
            graph = catalog.dependencies(code, reverse=reverse, recursive=recursive)
            if reverse:
                selected = list(dict.fromkeys(item for values in graph.values() for item in values))
                text = ", ".join(catalog.courses[item].label for item in selected)
                message = f"Courses {'directly or indirectly' if recursive else 'directly'} dependent on {code}: {text}." if text else (
                    f"The semester tables list no courses directly dependent on {code}.")
                result = answer(message, curriculum.group_pages([course, *(catalog.courses[item] for item in selected)]))
            else:
                requirements = [catalog.courses[item] for item in graph]
                message = (f"{course.label} lists prerequisites of {course.requires}."
                           if course.requires.casefold() != "none" else f"{course.label} has no listed prerequisites.")
                if recursive:
                    message = " ".join(f"{item.code} requires {item.requires}." for item in requirements
                                       if item.requires.casefold() != "none") or message
                result = answer(message, curriculum.group_pages(requirements))
            result["course"] = code
            return result
        lesson_source = next((item["teaching_plan"] for item in reversed(history)
                              if item["collection"] == scope.collection and item.get("course") == code
                              and item.get("teaching_plan")), None)
        prior_draft = next((item["teaching_source"] for item in reversed(history)
                            if item["collection"] == scope.collection and item.get("course") == code
                            and item.get("teaching_source")), None)
        return self._curriculum_teaching(turn, stage, question, intent, course, lesson_source, answer, prior_draft,
                                         require_pdf=require_pdf)

    def _curriculum_teaching(self, turn, stage, question, intent, course, lesson_source, answer, prior_draft=None,
                             *, require_pdf=False):
        scope = turn.scope
        books = []
        arxiv_required = intent in {"syllabus", "materials"} and bool(ARXIV_SOURCE.search(normalize_arxiv_source(question)))
        pdf = intent in {"syllabus", "materials"} and (require_pdf or bool(
            teaching.PDF_OUTPUT.search(question) or teaching.PDF_CONVERSION.search(question)))
        converting = bool(pdf and prior_draft and teaching.PDF_CONVERSION.search(question)
                          and not teaching.CREATE_TEACHING.search(question))
        requested_readings = intent == "books" or bool(WEB.search(question)
                                                        or re.search(r"\bpublic (?:sources|references|materials)\b", question, re.I))
        if converting:
            books = prior_draft["readings"]
            arxiv_required = prior_draft["arxiv_required"]
        elif arxiv_required and scope.allow_web:
            stage("searching_arxiv")
            try:
                books = teaching.lookup_arxiv(course, scope.stop)
            except (InputError, OSError, ValueError):
                books = []
        elif requested_readings and scope.allow_web and not arxiv_required:
            stage("searching_web")
            books = teaching.lookup_books(course, scope.stop, descriptions=intent != "books")
        if intent == "books":
            message = f"I couldn’t verify prescribed books for {course.code} in the supplied curriculum."
            if books:
                message += " These library catalog matches are suggested references: " + "; ".join(
                    f"{book['title']} by {book['authors']}" for book in books) + "."
            elif scope.allow_web:
                message += " The public book catalog did not return a verified match."
            else:
                message += " Web access is off for this turn."
            result = answer(message, course.pages())
            if not books:
                result["status"] = "unknown"
        else:
            lessons = lesson_source if intent == "slides" or converting else None
            if not lessons and not converting:
                stage("drafting")
                prompt = json.dumps({"question": question, "course": course.label, "units": course.units,
                                     "prerequisites": course.requires, "topics": teaching.course_topics(course),
                                     "supplementary_readings": books}, ensure_ascii=False)
                try:
                    timeout = 12 if pdf and arxiv_required and books else 28 if pdf else 48
                    proposed = object_result(self.hermes.ask(teaching.PLAN_POLICY, prompt, timeout=timeout, stop=scope.stop))
                    lessons = teaching.checked_lessons(proposed, source_figures_only=arxiv_required)
                    if arxiv_required and lessons:
                        books = teaching.with_reading_labs(books, proposed)
                except (BackendError, InvalidModelOutput):
                    if scope.stop.is_set():
                        raise Interrupted("Request was stopped")
                    lessons = []
            if not lessons and intent == "slides":
                result = answer(f"The catalog identifies {course.label}, {course.units} units, with prerequisites of "
                                f"{course.requires}. I couldn’t complete a checked teaching draft on this turn.", course.pages())
                result.update(status="unknown", course=course.code)
                return result
            if converting:
                text = prior_draft["text"]
                label = prior_draft["label"]
                result = answer(f"I exported the previous {label} for {course.label} as a PDF.", course.pages())
            elif not lessons:
                text = teaching.catalog_outline(course, books, as_syllabus=pdf and intent == "syllabus")
                label = "draft syllabus" if pdf and intent == "syllabus" else "course outline"
                result = answer(f"I created a {'PDF ' if pdf else ''}outline for {course.label} from the catalog. "
                                "The lesson plan, exercises, and assessments are pending.", course.pages())
            elif intent == "slides":
                requested = (set(tokens(question)) - STOP - set(tokens(course.label))
                             - {"teaching", "materials", "sample", "lesson", "subject", "topic", "powerpoint",
                                "create", "make", "generate", "slides", "produced", "based"})
                lesson = max(lessons, key=lambda item: len(set(tokens(item["title"])) & requested))
                try:
                    deck = teaching.powerpoint(course, lesson)
                except ImportError:
                    return Answers._empty("blocked", "The PowerPoint exporter is unavailable on this Pi.")
                artifact = self._store_artifact(scope, f"{course.code} sample lesson.pptx", deck, generated=True)
                result = answer(f"I created a five-slide PowerPoint lesson for {course.code} on {lesson['title']}. "
                                "It includes a worked example, a practice activity, and a check for understanding.", course.pages())
            else:
                label = "teaching materials" if intent == "materials" else "draft syllabus"
                text = teaching.document(course, lessons, books, materials=intent == "materials")
                result = answer(f"I prepared {'a ' if intent != 'materials' else ''}{label.lower()} for {course.label}. The draft covers "
                                + "; ".join(lesson["title"] for lesson in lessons)
                                + ". It includes learning outcomes, lesson examples, exercises, and a proposed assessment plan."
                                + (" Public readings are linked below." if books else
                                   " I couldn’t verify supplementary web readings." if requested_readings and not arxiv_required else ""), course.pages())
                if pdf:
                    result["answer"] += " The PDF is ready to download."
            if intent != "slides":
                if scope.stop.is_set():
                    raise Interrupted("Request was stopped")
                title = f"{course.code} {label}"
                try:
                    raw = teaching.render_pdf(text, title) if pdf else text.encode("utf-8")
                except (ImportError, InputError, ValueError, PyPdfError):
                    return Answers._empty("blocked", "I couldn’t generate a verified PDF syllabus on this Pi.")
                artifact = self._store_artifact(scope, title + (".pdf" if pdf else ".md"), raw, generated=True)
                turn.teaching_source = {"label": label, "text": text, "readings": books, "arxiv_required": arxiv_required,
                                        "artifact": artifact}
            if arxiv_required:
                lab_count = sum(bool(book.get("lab_task")) for book in books)
                enough_readings = len(books) >= 2 and lab_count == len(books)
                result["reference_requirement_met"] = enough_readings
                if enough_readings and not converting:
                    result["answer"] += f" I assigned {lab_count} recent arXiv preprints to reading exercises."
                elif not enough_readings:
                    result["status"] = "blocked"
                    if not scope.allow_web:
                        result["answer"] += " Web access is off, so arXiv references are still pending."
                    elif len(books) >= 2:
                        result["answer"] += (f" I found {len(books)} recent arXiv preprints and drafted "
                                             f"{lab_count} source-linked assignments. The remaining assignments are pending.")
                    elif books:
                        result["answer"] += " I could verify only one recent arXiv preprint for this draft."
                    else:
                        result["answer"] += " I couldn’t verify recent arXiv readings for this draft."
            result["artifacts"] = [artifact]
            # Keep the source lesson plan in conversation history for a downstream format change.
            result["teaching_plan"] = lessons
        result["course"] = course.code
        if books:
            result["links"] = [{"title": f"{book['title']} ({book['date']})" if book.get("date")
                                else f"{book['title']} — {book['authors']}", "url": book["url"]} for book in books]
            evidence = [supplied_record("", book.get("provider", "Open Library"), f"{book['title']} — {book['authors']}\n"
                                        + book.get("description", ""),
                                       kind="external", url=book["url"]) for book in books]
            for record, book in zip(evidence, books):
                if book.get("retrieved_at"):
                    record.update(locator="arXiv metadata and abstract", retrieved_at=book["retrieved_at"])
            result["evidence"].extend(scope.add(evidence))
            result["cited"] = [item["evidence_id"] for item in result["evidence"]]
        return result

    def _named_documents(self, turn, stage):
        question, scope = turn.question, turn.scope
        if (scope.collection and not re.search(r"\bmy\b", question, re.I) or WEB.search(question)
                or requests_gmail(question) or ARCHIVE_SOURCE.search(question)):
            return None
        action, titles = document_titles(question)
        if not action:
            return None
        matches = [self.references.named(title) for title in titles]
        if not any(matches):
            return None
        for title, found in zip(titles, matches):
            if len(found) != 1:
                detail = "I found several matches" if found else "I couldn’t find a matching local file"
                return Answers._empty("clarification", f"{detail} for {title!r}. What is the full filename?")
        paths = [item[0] for item in matches]
        if action == "compare" and paths[0] == paths[1]:
            return Answers._empty("clarification", "Both titles matched the same file. Which second file should I compare?")
        stage("reading_document")
        try:
            parts = [[part for part in self.references.read_file(path) if part.kind != "visual"] for path in paths]
        except (InputError, OSError, ValueError, RuntimeError) as exc:
            return Answers._empty("blocked", f"I found the file but couldn’t read it. {response_error(exc)}")
        if any(not found for found in parts):
            return Answers._empty("unknown", "I found the files but could not extract readable text from all of them.")
        if action == "read":
            kept, size = [], 0
            for part in parts[0]:
                remaining = 12_000 - size
                if remaining <= 0:
                    break
                fragment = part.text[:remaining]
                kept.append((part, fragment))
                size += len(fragment) + 2
            message = "\n\n".join(fragment for _, fragment in kept)
            if len(kept) < len(parts[0]) or len(kept[-1][1]) < len(kept[-1][0].text):
                message += "\n\nThis is the beginning of the file. Ask for a specific section to continue."
            result = Answers._empty("local", message)
            result["read_full"] = True
            turn.named_source = (paths[0], kept[0][0].digest)
            result["evidence"] = [self._observed_citation(scope, part.source, part.locator, fragment, part.digest)
                                  for part, fragment in kept[:16]]
            return result
        records = []
        openings = []
        for found in parts:
            kept = found if len(found) <= 5 else found[:2] + found[len(found)//2:len(found)//2 + 1] + found[-2:]
            for part in kept:
                record = supplied_record("", part.source, part.text[:3300])
                records.append({**record, "locator": part.locator, "digest": part.digest})
            for part in found[:2]:
                record = supplied_record("", part.source, part.text[:1500])
                openings.append({**record, "locator": part.locator, "digest": part.digest})
        comparison = f"Compare the content of {paths[0].name} and {paths[1].name}. Explain the main differences, with a separate exact short citation from each file."
        retry = (f"Give one concise observation about the contents of {paths[0].name} and one about {paths[1].name}. "
                 "Write a separate claim for each file and cite a short, verbatim excerpt that supports it. "
                 "Explain the difference only where the excerpts establish it.")
        for query, evidence in ((comparison, records), (retry, openings)):
            try:
                result = self.answers.answer(query, scope, records=evidence, on_event=stage, deadline_seconds=50)
            except Interrupted:
                raise
            except InvalidModelOutput:
                continue
            except BackendError:
                break
            if {record["source"] for record in result["evidence"]} >= {path.name for path in paths}:
                return result
        return self._comparison_excerpts(scope, parts)

    def _comparison_excerpts(self, scope, parts):
        excerpts = []
        citations = []
        for found, other in ((parts[0], parts[1]), (parts[1], parts[0])):
            other_lines = {normalized(line) for part in other[:5] for line in part.text.splitlines()}
            selected = next(((part, line) for part in found[:5] for line in part.text.splitlines()
                             if len(tokens(line)) >= 5 and normalized(line) not in other_lines), None)
            if not selected:
                return Answers._empty("unknown", "I read both files, but couldn’t verify a difference in their contents.")
            part, line = selected
            if len(line) > 215:
                line = line[:215].rsplit(" ", 1)[0]
            excerpts.append(f"{part.source} includes this passage. “{line}”")
            citations.append(self._observed_citation(scope, part.source, part.locator, line, part.digest))
        answer = Answers._empty("local", "I verified these excerpts for a side-by-side comparison. " + " ".join(excerpts))
        answer["evidence"] = citations
        answer["comparison_fallback"] = True
        return answer

    def _answer_recent_read(self, turn, stage):
        question, scope = turn.question, turn.scope
        if (scope.collection or WEB.search(turn.continued_question or question) or requests_gmail(question) or ARCHIVE_SOURCE.search(question)
                or not re.match(r"(?:what|which|who|when|where|why|how|is|are|can|could|should|do|does|did)\b", question, re.I)):
            return None
        with self.lock:
            current = self.open_documents.get(turn.conversation)
        if not current:
            return None
        path, digest = current
        wanted = set(tokens(question)) - STOP - {"according", "can", "could", "file", "document", "list"}
        if len(wanted) < 2:
            return None
        try:
            parts = self.references.read_file(path)
        except (InputError, OSError, ValueError, RuntimeError):
            return None
        if match := re.fullmatch(r"should (?:i|we)\s+(.+?)[.?!]*", question, re.I):
            asked = " ".join(tokens(match[1]))
            for part in parts:
                if part.digest != digest or part.kind == "visual":
                    continue
                for raw in part.text.splitlines():
                    line = re.sub(r"^\s*(?:[-*]\s+)?(?:\[\s*\]\s*)?", "", raw)
                    directive = re.fullmatch(r"do not\s+(.+?)[.?!]*", line, re.I)
                    if directive and asked == " ".join(tokens(directive[1])):
                        result = Answers._empty("answered", "No. The file says, “" + line + "”")
                        result["evidence"] = [self._observed_citation(scope, part.source, part.locator, line, part.digest)]
                        turn.named_source = current
                        return result
        matches = []
        for part in parts:
            if part.digest != digest or part.kind == "visual":
                continue
            hits = wanted.intersection(tokens(part.text))
            if len(hits) >= max(2, (len(wanted) + 1) // 2):
                matches.append((len(hits), part))
        if not matches:
            return None
        stage("reading_document")
        records = []
        for _, part in sorted(matches, key=lambda item: -item[0])[:4]:
            record = supplied_record("", part.source, focused_text(part.text, question, 6400))
            records.append({**record, "locator": part.locator, "digest": part.digest})
        query = question + f"\nAnswer using the supplied excerpt from {path.name}. For a yes-or-no question, lead with the answer and cite the relevant sentence."
        result = self.answers.answer(query, scope, records=records, on_event=stage)
        if result["status"] in {"answered", "invalid"} and result["evidence"]:
            turn.named_source = current
        elif result["status"] == "unknown":
            result["answer"] = f"I couldn’t verify the answer from {path.name}."
        return result

    @staticmethod
    def _observed_citation(scope, source, locator, body, digest, *, member="", url=""):
        record = supplied_record("", source, body, url=url)
        record.update(locator=locator, digest=digest, archive_member=member)
        evidence = public_evidence(scope.add([record])[0]["evidence_id"], record)
        return {**evidence, "quotes": [body[:220]]}

    def _is_public_paper_comparison(self, turn):
        question = turn.continued_question or turn.question
        if not PAPER_DOWNLOAD.search(question) or not PAPER_COMPARISON.search(question):
            return False
        links = mail.HTTPS_LINK.findall(question)
        if any(is_zip_url(link.rstrip(".,;)]}")) for link in links):
            return False
        if links or WEB.search(question) or PUBLIC_PAPER_NAME.search(question):
            return True
        with self.lock:
            context = self.bibliographies.get(turn.conversation)
        return bool(context and context.collection == turn.scope.collection and
                    (named_citation(question, context) or context.active and CITED_PAPER_TARGET.search(question)))

    @staticmethod
    def _archive_literature_request(question):
        question = normalize_arxiv_source(question)
        if BIBLIOGRAPHY_AVAILABILITY.search(question) or RESEARCH_PATHS.search(question):
            return False
        if COMPARE_DOCUMENTS.search(question) and PUBLIC_OTHER.search(question):
            return True
        if PAPER_COMPARISON.search(question) and RECENT_RESEARCH.search(question) and (
            RELATED_PAPERS.search(question) or re.search(r"\b(?:research|literature)\b", question, re.I)
        ):
            return True
        if re.search(r"\b(?:in (?:this|the) zip|archive documents|local (?:files|documents))\b", question, re.I) and not WEB.search(question):
            return False
        if RESEARCH_LOOKUP.search(question) and RELATED_PAPERS.search(question):
            return True
        if ARXIV_SOURCE.search(question):
            return bool(ARCHIVE_CONTEXT.search(question) and re.search(r"\b(?:similar|related|same topic)\b", question, re.I))
        return bool(WEB.search(question) and (RELATED_PAPERS.search(question) or re.fullmatch(
            r"(?:please )?(?:search|look|find)\s+(?:the\s+)?(?:web|internet|online)\s+for\s+(?:academic\s+)?"
            r"(?:papers|studies|articles|preprints)[.?!]*", question, re.I)))

    def _selected_archive_reply(self, turn, stage, identity, history):
        scope, question = turn.scope, turn.continued_question or turn.question
        if self._archive_literature_request(turn.question) and not COMPARE_DOCUMENTS.search(turn.question):
            question = turn.question
        mixed_paper = self._is_public_paper_comparison(turn)
        related = self._archive_literature_request(question)
        scholarly_comparison = bool(COMPARE_DOCUMENTS.search(question) and self._scholarly_followup(turn) == "compare")
        specified_public = self._specified_public_comparison(question)
        references_online = bool(BIBLIOGRAPHY_AVAILABILITY.search(question))
        visual_comparison = bool(COMPARISON_INFOGRAPHIC.search(question) and
                                 (PUBLIC_COMPARISON.search(question) or scholarly_comparison))
        if requests_gmail(question) or (WEB.search(question) or mail.HTTPS_LINK.search(question)) and not (
            mixed_paper or related or scholarly_comparison or references_online or visual_comparison or specified_public
        ):
            return None
        local_zip = re.search(r"^(?:please )?(?:find|open|use|select|load)\s+(?:the\s+)?(.+?\.zip)"
                              r"(?:[.?!]*$|\s+(?:in|from)\s+(?:my|the)\s+.+$)", question, re.I)
        if not local_zip:
            local_zip = re.search(r"^(?:please )?(?:search|look|check)\b[^.!?\n]*?\bfor\s+(?:the\s+)?"
                                  r"[\"']?([^\"'\n?!]{1,180}?\.zip)\b", question, re.I)
        if local_zip and re.search(r"\b(?:local|folders?|downloads|documents|workspace)\b", question, re.I):
            paths = self.references.named(local_zip[1].strip(" '\""), extensions={".zip"})
            if re.search(r"\bdocuments (?:folder|directory)\b", question, re.I):
                root = (Path.home() / "Documents").resolve()
                paths = [path for path in paths if path.is_relative_to(root)]
            if not paths:
                return Answers._empty("unknown", f"I couldn't find {local_zip[1]} in the requested Pi folders.")
            if len(paths) != 1:
                return Answers._empty("clarification", "Which ZIP in the Pi’s folders should I use? Give me its filename.")
            path = paths[0]
            size = path.stat().st_size
            if re.search(r"\b(?:list|show|what are)\b.*?\b(?:files|members|contents)\b", question, re.I):
                stage("reading_archive")
                try:
                    with path.open("rb") as stream:
                        digest = hashlib.file_digest(stream, "sha256").hexdigest()
                        stream.seek(0)
                        with zipfile.ZipFile(stream) as archive:
                            members = archive_members(archive, max_member=MAX_FULL_ARCHIVE, max_expanded=MAX_FULL_EXPANDED)
                    result = self._uploaded_archive_inventory(turn, stage, identity, path.name, digest, None, members, False)
                except (InputError, OSError, zipfile.BadZipFile) as exc:
                    return Answers._empty("blocked", f"I couldn't read the local ZIP. {response_error(exc)}")
                result["answer"] = f"I found {path} on the Pi. " + result["answer"]
                result["archive"].update(uploaded=False, local_path=str(path), download_mode="local_inventory")
                return result
            if path.resolve() != path or size > min(MAX_FULL_ARCHIVE, shutil.disk_usage(self.uploads).free - 64 * 1024**2):
                return Answers._empty("blocked", "The local ZIP exceeds the intake limit or available space on the Pi.")
            stage("reading_archive")
            with tempfile.TemporaryDirectory(prefix=".local-zip-", dir=self.uploads) as temporary:
                copy = Path(temporary) / "input.zip"
                shutil.copyfile(path, copy)
                selected_source = self.upload_large_zip(path.name, copy)
            result = Answers._empty("local", f"I found {path.name} and selected it for follow-up questions.")
            result["selected_source"] = selected_source
            return result
        listing = re.search(r"\b(?:list|show(?: me)?|what (?:are|is)|which)\b\s+(?:all (?:of )?)?(?:the )?"
                            r"(?:extracted |indexed |readable )?(?:files|members|contents)\b"
                            r"(?:[.?]*$|[.?]*\s+(?:inside|in|of|from|are inside|are in)\b)"
                            r"|^(?:what(?:['’]s| is)|show me what(?:['’]s| is)) inside\b", question, re.I)
        specified = ZIP_MENTION.findall(question)
        version = archive_version(question) if re.search(r"\b(?:zip|archive)\b", question, re.I) else ""
        folder = self.uploads / scope.collection if scope.collection else None
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8")) if folder else {}
        name = manifest.get("name", "")
        unpack = re.search(r"^(?:please\s+|(?:can|could|would) you\s+)?(?:unzip|unpack|extract\s+"
                           r"(?:(?:all|the|this|these)\s+)*(?:files|members|contents|everything|zip|archive))\b",
                           question, re.I) or (specified and re.match(r"^extract\b", question, re.I))
        archive_action = bool(listing or unpack or re.match(r"^(?:open|use|select)\b", question, re.I))
        needs_match = (version and archive_version(name) != version
                       or specified and not exact_zip_mention(question, name) and (archive_action or not folder))
        if needs_match and not turn.confirmed_archive:
            uploads = [item for item in self.collections() if item["name"].casefold().endswith(".zip")]
            candidates = [item for item in uploads if (not version or archive_version(item["name"]) == version)
                          and (not specified or exact_zip_mention(question, item["name"]))]
            if not candidates and listing and not unpack and len(specified) == 1:
                matches = [item for item in uploads if similar_zip_name(specified[0], item["name"])]
                if len(matches) == 1 and matches[0]["id"] == scope.collection:
                    candidates = matches
            if len(candidates) == 1:
                choice = candidates[0]
                if choice["id"] != scope.collection:
                    scope.collection = choice["id"]
                    turn.selected_source = choice
                folder = self.uploads / scope.collection
                manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
                name = manifest["name"]
            elif archive_action and name.casefold().endswith(".zip") and specified:
                turn.offered_archive = True
                return Answers._empty("clarification",
                                      f"I couldn’t match the requested name. Use the selected ZIP, {name}, or give me another filename?")
            elif archive_action:
                detail = f"version {version}" if version else "with that filename"
                return Answers._empty("clarification", f"Which ZIP {detail} should I use? Select the matching upload or share its link.")
        if not name.casefold().endswith(".zip") and not scope.collection:
            if not (related or specified_public or re.search(
                    r"\b(?:bibliography|references|infographic|index|table of all results|execute|run)\b", question, re.I)):
                return None
            with self.lock:
                saved = self.open_archives.get(turn.conversation, {})
            candidate = self.archives / saved.get("sha256", "") / "source.zip"
            if saved.get("filename", "").casefold().endswith(".zip") and candidate.is_file():
                name = saved["filename"]
                folder = candidate.parent
                manifest = {"sha256": saved["sha256"], "archive_bytes": saved["archive_bytes"],
                            "stored_file": "source.zip"}
        if not name.casefold().endswith(".zip"):
            return None
        compare = COMPARE_DOCUMENTS.search(question)
        abstract = re.search(r"\babstract\b", question, re.I) and not re.search(r"\bgraphical abstract\b", question, re.I)
        open_deck = re.search(r"^(?:please )?(?:open|show|view)\b.+\b(?:powerpoint|presentation|slides|slide deck|pptx)\b", question, re.I)
        all_rows = re.search(r"\b(?:show|open|display|give)\b.*\b(?:table|csv)\b.*\b(?:results|rows)\b", question, re.I)
        dataset_size = DATASET_SIZE.search(question)
        references = BIBLIOGRAPHY_REQUEST.search(question)
        infographic_request = INFOGRAPHIC_REQUEST.search(question)
        infographic_read = INFOGRAPHIC_READ.search(question)
        significance = SIGNIFICANCE_VALUES.search(question)
        summary_max = re.search(r"\b(?:biggest|highest|largest|max(?:imum)?)\b.*\b(?:mean|standard deviation|std)\b", question, re.I)
        python_request = re.search(r"^(?:please )?(?:run|execute)\b.*(?:\.py\b|\b(?:python|script|code)\b)", question, re.I)
        schema_request = re.search(r"\b(?:readme|columns?|schema)\b", question, re.I)
        if not (listing or unpack or abstract or compare or open_deck or all_rows or dataset_size
                or references or infographic_request or infographic_read or related or significance or summary_max
                or python_request or schema_request or re.search(
            r"\b(?:summari[sz]e|summary|explain|describe|findings|results|conclusions?|authors?|what|how|why|who|read)\b",
            question, re.I,
        )):
            return None
        try:
            stored = folder / manifest.get("stored_file", "input")
            digest = manifest["sha256"]
            large = "archive_bytes" in manifest
            if large:
                info = stored.stat()
                if stored.is_symlink() or info.st_size != manifest["archive_bytes"] or info.st_mtime_ns != manifest.get("mtime_ns", info.st_mtime_ns):
                    raise InputError("The selected ZIP changed")
                source = stored
            else:
                raw = checked_read(stored)
                if sha(raw) != digest:
                    raise InputError("The selected ZIP changed")
                source = io.BytesIO(raw)
            with zipfile.ZipFile(source) as archive:
                members = (archive_members(archive, max_member=MAX_FULL_ARCHIVE, max_expanded=MAX_FULL_EXPANDED)
                           if large else archive_members(archive))
                entries = [{"name": member.filename, "bytes": member.file_size} for member in members]
                selected = self._research_archive_members(entries, question, bool(abstract))
                with self.lock:
                    bibliography = self.bibliographies.get(turn.conversation)
                cited_download = (mixed_paper and bibliography and bibliography.collection == scope.collection
                                  and bibliography.active and CITED_PAPER_TARGET.search(question))
                if (related or scholarly_comparison or visual_comparison or specified_public) and not cited_download and (
                    related or not mixed_paper
                ):
                    document = self._archive_research_document(entries, selected, history, scope.collection, question)
                    if not document:
                        verb = "compare against a public source" if compare or visual_comparison else "use as the search topic"
                        return Answers._empty("clarification", f"Which document in the ZIP should I {verb}? Give its title or filename.")
                    member = document["name"]
                    if document["bytes"] > MAX_FILE:
                        return Answers._empty("blocked", "The local document exceeds the reading limit.")
                    return self._research_document_action(
                        turn, stage, name, member, archive.read(member), question,
                        related=related, compare=bool(compare or visual_comparison),
                        specified=specified_public, visual=visual_comparison)
                if mixed_paper:
                    return self._compare_public_paper(turn, stage, name, archive, selected)
                if significance and not compare and not references:
                    tests = [entry for entry in entries if Path(entry["name"]).suffix.casefold() == ".csv"
                             and SIGNIFICANCE_VALUES.search(" ".join(tokens(Path(entry["name"]).stem)))]
                    if len(tests) == 1 and tests[0]["bytes"] <= MAX_FILE:
                        member = tests[0]["name"]
                        return self._uploaded_results_table(scope, name, member, archive.read(member), significance=True)
                    if len(tests) > 1:
                        return Answers._empty("clarification", "Which significance-test CSV should I use?")
                if summary_max:
                    summaries = [entry for entry in entries if Path(entry["name"]).suffix.casefold() == ".csv"
                                 and {"mean", "std"} <= set(tokens(Path(entry["name"]).stem))]
                    summary = selected[0] if len(selected) == 1 and selected[0] in summaries else (
                        summaries[0] if not selected and "summary" in tokens(question) and len(summaries) == 1 else None)
                    if summary and summary["bytes"] <= MAX_FILE:
                        member = summary["name"]
                        return self._uploaded_summary_maxima(scope, name, member, archive.read(member), question)
                visuals = [previous["infographic"] for previous in reversed(history)
                           if previous["collection"] == scope.collection and previous.get("infographic")]
                if infographic_read:
                    return self._read_paper_infographic(scope, visuals)
                if not selected and infographic_request and visuals:
                    if not (RESULTS_FOLLOWUP.search(question) or SLIDE_SCOPE.search(question)):
                        selected = [entry for entry in entries if entry["name"] == visuals[0]["member"]]
                if not selected and RESULTS_FOLLOWUP.search(question):
                    for previous in reversed(history):
                        if previous["collection"] != scope.collection:
                            continue
                        observed_members = {item.get("archive_member") for item in previous["sources"]}
                        observed_members.update(previous.get("archive_read_members", ()))
                        observed_members.update(item["source"].removeprefix(name + "/") for item in previous["sources"]
                                                if item.get("source", "").startswith(name + "/"))
                        papers = [entry for entry in entries if entry["name"] in observed_members
                                  and Path(entry["name"]).suffix.casefold() == ".pdf"]
                        if papers:
                            paper = final_paper(papers)
                            selected = [paper] if paper else papers
                            break
                if not selected and infographic_request and SLIDE_SCOPE.search(question):
                    selected = [entry for entry in entries if Path(entry["name"]).suffix.casefold() in {".pptx", ".ppt", ".odp"}]
                if not selected and (related or references_online) and not ARCHIVE_CONTEXT.search(question):
                    for previous in reversed(history):
                        if previous["collection"] != scope.collection:
                            continue
                        cited = {item.get("archive_member") for item in previous["sources"]}
                        papers = [entry for entry in entries if entry["name"] in cited
                                  and Path(entry["name"]).suffix.casefold() == ".pdf"]
                        if len(papers) == 1:
                            selected = papers
                            break
                        if papers:
                            break
                if not selected and (infographic_request or related or references_online):
                    paper = final_paper(entries)
                    if paper:
                        selected = [paper]
                if unpack or listing and (not selected or specified and (exact_zip_mention(question, name) or turn.confirmed_archive
                                                                         or similar_zip_name(specified[0], name))):
                    return self._uploaded_archive_inventory(turn, stage, identity, name, digest, archive, members, bool(unpack))
                if dataset_size:
                    return self._uploaded_dataset_size(scope, name, digest, entries, question)
                if (len(local_source.question_parts(question)) > 1 and not any(
                    (compare, abstract, open_deck, all_rows, references, infographic_request, python_request)
                )):
                    return None
                if open_deck and not selected:
                    selected = [item for item in entries if Path(item["name"]).suffix.casefold() in {".pptx", ".ppt", ".odp"}]
                if all_rows and not selected:
                    tables = [item for item in entries if Path(item["name"]).suffix.casefold() == ".csv"]
                    full = [item for item in tables if {"all", "results"} <= set(tokens(Path(item["name"]).stem))]
                    selected = full or tables
                if python_request and not selected:
                    selected = [item for item in entries if Path(item["name"]).suffix.casefold() == ".py"]
                if (not selected or compare and len(selected) == 1) and re.search(
                    r"\b(?:it|its|them|these files|this paper|that document|the same file)\b", question, re.I
                ):
                    for previous in reversed(history):
                        if previous.get("collection") != scope.collection:
                            continue
                        earlier = {item.get("archive_member") for item in previous["sources"]}
                        prior_members = [entry for entry in entries if entry["name"] in earlier and entry not in selected]
                        if prior_members:
                            selected.extend(prior_members)
                            break
                if not selected:
                    if related:
                        return Answers._empty("clarification", "Which paper in the ZIP should I use as the research topic?")
                    if not (abstract or compare):
                        return None
                    turn.pending_paper_comparison = bool(compare)
                    return Answers._empty("clarification", "Which file or files in the selected ZIP should I use?")
                if compare and len(selected) < 2:
                    turn.pending_paper_comparison = True
                    return Answers._empty("clarification", "Which other file in the selected ZIP should I compare it with?")
                if not compare and len(selected) > 1:
                    if abstract or open_deck or references or infographic_request or python_request:
                        return Answers._empty("clarification", "Which of those files in the selected ZIP should I read?")
                    return None
                if any(entry["bytes"] > MAX_FILE for entry in selected):
                    return Answers._empty("blocked", "That member is too large for direct text inspection. I can report its archive size or extract it as a file.")
                stage("reading_document")
                if compare and len(selected) == 2 and all(Path(item["name"]).suffix.casefold() == ".txt" for item in selected):
                    comparison = self._compare_numeric_labels(scope, name, archive, selected)
                    if comparison:
                        return comparison
                if not compare:
                    member = selected[0]["name"]
                    ext = Path(member).suffix.casefold()
                    if related and ext == ".pdf":
                        result = self._related_uploaded_papers(turn, stage, name, member, archive.read(member))
                        if turn.web_context and PAPER_DOWNLOAD.search(question) and not NO_DOWNLOAD.search(question):
                            return self._download_scholarly_sources(turn, stage)
                        return result
                    if open_deck and ext in {".pptx", ".ppt", ".odp"}:
                        return self._uploaded_presentation(turn, name, member, archive.read(member))
                    if all_rows and ext == ".csv":
                        return self._uploaded_results_table(scope, name, member, archive.read(member))
                    if infographic_request and ext == ".csv":
                        return self._uploaded_csv_infographic(scope, name, member, archive.read(member), question)
                    if python_request and ext == ".py":
                        return self._run_uploaded_member(turn, name, digest, archive, members, member)
                    if references or infographic_request or listing:
                        return self._uploaded_document_action(turn, stage, name, member, archive.read(member),
                                                              bool(references), bool(infographic_request))
                broader_search = (
                    scope.collection and len(selected) < len(entries)
                    and not (compare or abstract or open_deck or all_rows or references or related
                             or infographic_request or python_request or schema_request)
                    and not any(normalized(Path(item["name"]).name) in normalized(question) for item in selected)
                )
                if broader_search and re.search(r"\b(?:across|combined|together|both|overall)\b", question, re.I):
                    return None
                previous_requirement, previous_members = scope.archive_required, turn.archive_read_members
                answer = self._answer_uploaded_members(turn, stage, name, archive, selected[:4],
                                                       bool(abstract), bool(compare))
                if broader_search and answer["status"] == "unknown":
                    # An inferred file match can find one input without finding the rest of the answer.
                    # Continue with retrieval across the full collection when the user did not name that file.
                    scope.archive_required, turn.archive_read_members = previous_requirement, previous_members
                    return None
                return answer
        except Interrupted:
            raise
        except (InputError, OSError, zipfile.BadZipFile, PyPdfError, ParseError) as exc:
            return Answers._empty("blocked", f"I couldn’t use the selected ZIP. {response_error(exc)}")

    def _uploaded_archive_inventory(self, turn, stage, identity, name, digest, archive, members, unpack):
        names = [member.filename for member in members]
        result = Answers._empty("local", f"{name} contains {len(names)} files.")
        receipt = {"filename": name, "sha256": digest, "uploaded": True, "inventory": True,
                   "extracted_members": names, "member_count": len(names), "issues": []}
        if unpack:
            stage("extracting_archive")
            destination = self.archives / "uploads" / turn.scope.collection / digest
            entries = save_uploaded_members(archive, members, destination, turn.scope.stop)
            assets = [(destination / "files" / entry["name"], entry) for entry in entries]
            turn.archive_assets = tuple(assets)
            result["artifacts"] = [dict(entry, url=f"/api/archive/{identity}/{index}")
                                   for index, (_, entry) in enumerate(assets)]
            result["answer"] = f"I extracted {len(entries)} files from {name} and saved them on the Pi."
            receipt.update(download_mode="uploaded_extraction", extracted_files=entries)
        else:
            receipt["download_mode"] = "uploaded_inventory"
        result["archive"] = receipt
        result["evidence"] = [self._observed_citation(turn.scope, name, "ZIP member directory",
                              "\n".join(names) or "The ZIP has no file entries.", digest)]
        return result

    @staticmethod
    def _research_archive_members(entries, question, abstract):
        def words(value):
            return re.findall(r"[^\W\d_]+|\d+", normalized(value))

        spoken = words(question)
        wording = f" {' '.join(spoken)} "
        hits = []
        for entry in entries:
            path = Path(entry["name"])
            parts = words(path.stem)
            stem = " ".join(parts)
            if stem and f" {stem} " in wording:
                hits.append((wording.index(f" {stem} "), entry))
            elif spoken_title_fragment(parts, spoken):
                hits.append(("".join(spoken).index("".join(parts)), entry))
        selected = [entry for _, entry in sorted(hits, key=lambda item: item[0])]
        # An exact numeric file identifier can survive a misheard filename prefix.
        for label in re.findall(r"\b[a-z]{2,8} \d{3,}\b", wording):
            suffix = [entry for entry in entries if words(Path(entry["name"]).stem)[-2:] == label.split()]
            if len(suffix) == 1 and suffix[0] not in selected:
                selected.append(suffix[0])
        if not selected:
            requested = set(tokens(question)) - STOP
            nearby = []
            for entry in entries:
                filename = set(tokens(Path(entry["name"]).stem)) - STOP
                common = filename & requested
                if len(common) >= 2 and len(common) / len(filename) >= .66:
                    nearby.append((len(common), entry))
            if nearby:
                best = max(score for score, _ in nearby)
                selected = [entry for score, entry in nearby if score == best]
        if re.search(r"\b(?:the|our|this) proposal\b", question, re.I):
            proposals = [entry for entry in entries if "proposal" in tokens(Path(entry["name"]).stem)]
            if len(proposals) == 1 and proposals[0] not in selected:
                selected.insert(0, proposals[0])
        if (not selected and (abstract or re.search(r"\b(?:results|findings|conclusions?)\b.*\b(?:study|paper)\b"
                                                   r"|\b(?:study|paper)\b.*\b(?:results|findings|conclusions?)\b", question, re.I)
                             and not re.search(r"\b(?:table|csv|spreadsheet)\b", question, re.I))
                or re.search(r"\bfinal\s+(?:paper|report)\b", question, re.I)):
            paper = final_paper(entries)
            if paper and paper not in selected and (not selected or PAPER_COMPARISON.search(question)):
                selected.append(paper)
        return selected

    @staticmethod
    def _archive_research_document(entries, selected, history, collection, question):
        readable = [item for item in entries if Path(item["name"]).suffix.casefold() in RESEARCH_TEXT]
        named = [item for item in selected if item in readable]
        if named:
            return named[0] if len(named) == 1 else None
        plain = mail.HTTPS_LINK.sub("", question)
        if (re.search(r"\b[\w-]+\.(?:pdf|txt|md|docx|odt|rst)\b", plain, re.I)
                or re.search(r"\b(?:the )?(?:topic|subject) of\s+(?!the\s+(?:selected|open|current)\b|"
                             r"(?:this|that|the)\s+(?:paper|document|file|report)\b)\S", plain, re.I)):
            return None
        for previous in reversed(history):
            if previous["collection"] != collection:
                continue
            members = set(previous.get("archive_read_members", ()))
            members.update(item.get("archive_member") for item in previous["sources"])
            observed = [item for item in readable if item["name"] in members]
            if observed:
                return observed[0] if len(observed) == 1 else final_paper(observed)
        return final_paper(readable) or (readable[0] if len(readable) == 1 else None)

    @staticmethod
    def _specified_public_comparison(question):
        if not COMPARE_DOCUMENTS.search(question):
            return None
        urls = {link.rstrip(".,;)]}") for link in mail.HTTPS_LINK.findall(question)}
        if len(urls) == 1:
            url = next(iter(urls))
            if not is_zip_url(url) and re.search(
                r"\b(?:compare|contrast|with|against|versus|and)\s+(?:the (?:paper|document) at\s+)?"
                + re.escape(url), question, re.I
            ):
                return WebSource("", url, scholarly=True)
        if match := PUBLIC_TITLE.search(question):
            return WebSource(match[1].strip(" \"“”"), "", scholarly=True)
        return None

    def _research_document_action(self, turn, stage, name, member, raw, question, *, related,
                                  compare, specified=None, visual=False):
        if specified:
            turn.web_context = WebContext((specified,), specified)
        elif related:
            search = self._related_uploaded_papers(turn, stage, name, member, raw)
            if not turn.web_context:
                return search
            if not compare:
                if PAPER_DOWNLOAD.search(question) and not NO_DOWNLOAD.search(question):
                    return self._download_scholarly_sources(turn, stage)
                return search
        result = self._compare_scholarly_sources(turn, stage, name, member, raw)
        return self._comparison_infographic(turn.scope, member, result, question) if visual else result

    def _standalone_research_reply(self, turn, stage):
        question, scope = turn.continued_question or turn.question, turn.scope
        if requests_gmail(question):
            return None
        related = self._archive_literature_request(question)
        specified = self._specified_public_comparison(question)
        compare = bool(COMPARE_DOCUMENTS.search(question))
        if not (related or specified or compare and self._scholarly_followup(turn) == "compare"):
            return None
        try:
            if scope.collection:
                upload = next((item for item in self.collections() if item["id"] == scope.collection), None)
                if not upload or Path(upload["name"]).suffix.casefold() not in RESEARCH_TEXT:
                    return None
                filename = upload["name"]
                raw = self._selected_source_bytes(scope.collection, filename)
            else:
                with self.lock:
                    page = self.open_pdfs.get(turn.conversation)
                    named = self.open_documents.get(turn.conversation)
                candidates = [{"name": str(path), "label": title} for path, title in self.pdf.files()]
                chosen = self._research_archive_members(candidates, question, False)
                if len(chosen) == 1:
                    candidate = chosen[0]
                    path = Path(candidate["name"])
                    page = self.pdf.page(path, candidate["label"], 1)
                if page:
                    filename, raw = page.title + ".pdf", self.pdf.file(page)
                elif named:
                    path, digest = named
                    if path.suffix.casefold() not in RESEARCH_TEXT:
                        return None
                    self.references.read_file(path)  # Enforce the local reference root and file checks.
                    filename, raw = path.name, checked_read(path)
                    if sha(raw) != digest:
                        raise InputError("The local document has changed. Read it again to refresh the source.")
                else:
                    return None
            return self._research_document_action(turn, stage, "", filename, raw, question,
                                                  related=related, compare=compare, specified=specified)
        except (InputError, OSError, ValueError, PyPdfError, ParseError) as exc:
            return Answers._empty("blocked", f"I couldn’t read the local document. {response_error(exc)}")

    def _uploaded_presentation(self, turn, name, member, raw):
        filename = Path(member).name
        parts = extract(f"{name}/{member}", raw, pdf_layout=False)
        title = Path(member).stem
        result = Answers._empty("local", f"I opened {title}. Browse the slide text or download the original presentation.")
        result["presentation"] = {"title": title, "text_slides": len(parts),
                                  "slides": [{"label": part.locator, "text": part.text[:3500]} for part in parts[:50]]}
        artifact = self._store_artifact(turn.scope, filename if FILE_NAME.fullmatch(filename) else "Presentation" + Path(member).suffix, raw)
        result["artifacts"] = [artifact]
        if parts:
            result["evidence"] = [self._observed_citation(turn.scope, parts[0].source, parts[0].locator,
                                                         parts[0].text, sha(raw), member=member)]
        return result

    def _uploaded_results_table(self, scope, name, member, raw, *, significance=False):
        table = CsvData.read(raw)
        filename = Path(member).name
        result = Answers._empty("local", f"{filename} contains {len(table.rows)} results rows.")
        result["table"] = {"columns": list(table.fields), "rows": [[row[column][:400] for column in table.fields]
                           for _, row in table.rows[:150]], "total": len(table.rows)}
        result["artifacts"] = [self._store_artifact(scope, filename if FILE_NAME.fullmatch(filename) else "Results.csv", raw)]
        if table.rows:
            line, row = table.rows[0]
            result["evidence"] = [self._observed_citation(scope, f"{name}/{member}", f"CSV row {line}",
                                  " | ".join(f"{field}={value}" for field, value in row.items()), sha(raw), member=member)]
        if significance:
            p_column = next((field for field in table.fields if tokens(field) in (["p", "value"], ["pvalue"])), "")
            if p_column:
                numeric = sum(number(row[p_column]) is not None for _, row in table.rows)
                blank = sum(not row[p_column] for _, row in table.rows)
                result["answer"] = (f"The significance CSV lists {len(table.rows)} comparisons. "
                                    f"It has {numeric} numeric p-values and {blank} blank p-values.")
                if not numeric:
                    result["answer"] += " The file cannot establish statistical significance."
            result["evidence"] = [self._observed_citation(scope, f"{name}/{member}", f"CSV row {line}",
                                  " | ".join(f"{field}={value}" for field, value in row.items()), sha(raw), member=member)
                                  for line, row in table.rows[:8]]
        return result

    def _uploaded_csv_infographic(self, scope, name, member, raw, question):
        table = CsvData.read(raw)
        groups = table.groups("RMSE")
        if not groups:
            return Answers._empty("clarification", "This CSV needs a numeric RMSE column and a Model or Condition column for this chart.")
        label, best, count = groups[0]
        digest = sha(raw)
        source = f"{name}/{member}"
        title = "Leave-one-engine-out results" if "Heldout_Unit" in table.fields else "Results by model"
        description = (f"The CSV contains {len(table.rows)} rows across {len(groups)} model-condition groups. "
                       f"{' · '.join(label)} has the lowest mean RMSE, {best:.2f}, over {count} rows.")
        result = Answers._empty("local", "I created the results infographic. " + description)
        chart = self._store_artifact(scope, "Results infographic.html", infographic(title, table, source, digest).encode(), generated=True)
        chart["preview_url"] = chart["url"] + "?preview=1"
        result["artifacts"] = [chart]
        locator = f"RMSE grouped by model and condition across {len(table.rows)} CSV rows"
        if re.search(r"\bpng\b", question, re.I):
            result["artifacts"].append(self._store_artifact(scope, "Results infographic.png", study_png(
                Path(member).name, [(f"{n}. {' · '.join(group)}", f"Mean RMSE {average:.2f} over {rows} rows.")
                                    for n, (group, average, rows) in enumerate(groups[:8], 1)])))
        record = {**supplied_record("", source, description, kind="computed"),
                  "locator": locator, "digest": digest, "archive_member": member}
        result["evidence"] = [self._web_citation(scope, record, description)]
        result["paper_infographic"] = {"member": member, "artifacts": result["artifacts"],
                                       "rows": [{"source": source, "locator": locator, "quote": description,
                                                 "digest": digest, "kind": "computed"}]}
        return result

    def _uploaded_dataset_size(self, scope, name, digest, entries, question):
        data, subject = dataset_members(question, entries)
        if not data:
            detail = f" matching {subject!r}" if subject else ""
            result = Answers._empty("unknown", f"I couldn’t identify a dataset file{detail} in {name}.")
            result["evidence"] = [self._observed_citation(scope, name, "ZIP member directory",
                                  "\n".join(entry["name"] for entry in entries), digest)]
            return result
        if len(data) != 1:
            return Answers._empty("clarification", "Which dataset file in the selected ZIP should I measure?")
        entry = data[0]
        count = entry["bytes"]
        result = Answers._empty("local", f"{Path(entry['name']).name} is {count:,} bytes uncompressed ({count / 10**9:.2f} GB).")
        result["evidence"] = [self._observed_citation(scope, name, "ZIP member directory",
                              f"{entry['name']} · {count} uncompressed bytes", digest, member=entry["name"])]
        return result

    def _compare_numeric_labels(self, scope, name, archive, selected):
        summaries, evidence = [], []
        for entry in selected:
            member = entry["name"]
            raw = archive.read(member)
            lines = [line.strip() for line in text(raw).splitlines() if line.strip()]
            if not lines or any(not re.fullmatch(r"[+-]?\d{1,12}", line) for line in lines):
                return None
            values = [int(line) for line in lines]
            summary = (f"{Path(member).name} contains {len(values):,} numeric labels, "
                       f"with values from {min(values):,} to {max(values):,} and a mean of {sum(values) / len(values):.2f}.")
            summaries.append(summary)
            record = supplied_record("", f"{name}/{member}", summary, kind="computed")
            record.update(locator=f"count, range and mean over {len(values):,} labels", digest=sha(raw),
                          archive_member=member)
            evidence.append(self._web_citation(scope, record, summary))
        result = Answers._empty("local", " ".join(summaries))
        result["evidence"] = evidence
        return result

    def _uploaded_summary_maxima(self, scope, name, member, raw, question):
        table = CsvData.read(raw)
        columns = [field for field in table.fields if tokens(field)[-1:] in (["mean"], ["std"])]
        query = set(tokens(question))
        requested = [field for field in columns if set(tokens(field)[:-1]) <= query]
        rows, cited = [], {}
        for field in requested or columns:
            values = [(number(row[field]), line, row) for line, row in table.rows]
            numbers = [value for value, _, _ in values if value is not None]
            if not numbers:
                continue
            best = max(numbers)
            for value, line, row in values:
                if value == best:
                    label = " · ".join(filter(None, (row.get("Model"), row.get("Condition")))) or f"Row {line}"
                    rows.append([field, label, row[field]])
                    cited[line] = row
        if not rows:
            return Answers._empty("unknown", "The summary CSV has no numeric means or standard deviations to compare.")
        highlights = rows if requested else [row for row in rows if row[0] in {"MAE_mean", "MAE_std", "RMSE_mean", "RMSE_std"}]
        spoken = " ".join(f"{field.replace('_', ' ')} peaks at {float(value):.4g} for {label.replace(' · ', ', ')}."
                          for field, label, value in highlights[:4])
        result = Answers._empty("local", (spoken + " " if spoken else "")
                                + "The table shows each column maximum with its model and condition, including ties.")
        result["table"] = {"columns": ["Statistic", "Model and condition", "Maximum"], "rows": rows, "total": len(rows)}
        result["evidence"] = [self._observed_citation(scope, f"{name}/{member}", f"CSV row {line}",
                                " | ".join(f"{key}={value}" for key, value in row.items()), sha(raw), member=member)
                                for line, row in cited.items()]
        return result

    def _run_uploaded_member(self, turn, name, digest, archive, members, member):
        scope = turn.scope
        if not scope.allow_python:
            return Answers._empty("blocked", "Isolated Python execution is unavailable for this request.")
        raw = archive.read(member)
        destination = self.archives / "uploads" / scope.collection / digest
        save_uploaded_members(archive, members, destination, scope.stop)
        execution = python_result(raw.decode("utf-8-sig"), destination / "files")
        body = (f"{member} · exit status {execution['exit_code']}\n"
                + (execution.get("output") or execution.get("stderr") or "The program produced no console output."))
        result = Answers._empty("local", body[:5500])
        receipt = self._observed_citation(scope, f"{name}/{member}", "Isolated Python execution", body, sha(raw), member=member)
        result["evidence"] = [{**receipt, "kind": "computed"}]
        return result

    def _follow_bibliography(self, turn, stage):
        question = turn.continued_question or turn.question
        action = action_for_reference(question)
        if requests_gmail(question) or mail.HTTPS_LINK.search(question) or PAPER_COMPARISON.search(question):
            return None
        with self.lock:
            context = self.bibliographies.get(turn.conversation)
            public = self.web_contexts.get(turn.conversation, WebContext())
        if not context or context.collection != turn.scope.collection:
            return None
        if not BIBLIOGRAPHY_REQUEST.search(question) and (resolved := resolve_web_followup(question, public)):
            _, focus = resolved
            if focus and arxiv_pdf_url(focus.url):
                return None
        if action in {"find", "open", "download"} and (named := named_citation(question, context)):
            return self._bibliography_item(turn, stage, context, named.number, action)
        number = requested_number(question)
        if number is not None:
            if re.search(r"\b(?:references?|citations?)\b.{0,35}\b(?:used in|from|of)\b", question, re.I):
                return None  # Resolve the explicitly named parent document first.
            if action != "cite" or BIBLIOGRAPHY_REQUEST.search(question):
                return self._bibliography_item(turn, stage, context, number, action)
        if context.active and action in {"find", "download"} and re.search(
            r"\b(?:search|look up|look for|find)\b.*?\b(?:that|this|the cited)\s+(?:paper|article|reference|preprint)\b",
            question, re.I,
        ):
            return self._bibliography_item(turn, stage, context, context.active.number, action)
        if not WEB.search(question) and context.active and action in {"open", "download"} and re.match(
            r"^(?:(?:please|can you|could you|would you|try to)\s+)*(?:download|save|open|view|show|visit)\s+"
            r"(?:it|(?:that|this|the) (?:repository )?(?:reference|citation|paper|one|pdf)|that)"
            r"(?:\s+(?:if|for)\b.*|[ .?!]*$)", question, re.I,
        ):
            if re.search(r"\brepository PDF\b", question, re.I):
                with self.lock:
                    public = self.web_contexts.get(turn.conversation, WebContext()).active
                if public and public.scholarly and urlsplit(public.url).path.casefold().endswith(".pdf"):
                    return self._bibliography_item(turn, stage, context, context.active.number, action, source=public)
            return self._bibliography_item(turn, stage, context, context.active.number, action)
        return None

    def _bibliography_evidence(self, scope, context, item):
        part = item.part
        return self._observed_citation(scope, part.source, part.locator, item.text,
                                       part.digest, member=context.member)

    def _bibliography_availability(self, turn, stage, context, entries):
        scope = turn.scope
        if not scope.allow_web:
            return Answers._empty("blocked", "Public web access is disabled for this bibliography check.")
        stage("locating_reference")
        deadline = time.monotonic() + 42
        entries = entries[:8]

        def check(entry):
            title, doc, url = public_citation(entry, download=True, stop=scope.stop, deadline=deadline)
            status = ("PDF verified" if doc and doc.suffix == ".pdf" else
                      "Public link found, PDF unverified" if url else "No public PDF verified")
            return entry, title or entry.title or entry.text, url, status

        with ThreadPoolExecutor(max_workers=min(4, len(entries))) as worker:
            findings = list(worker.map(check, entries))
        if scope.stop.is_set():
            raise Interrupted("Request was stopped")
        verified = sum(status == "PDF verified" for _, _, _, status in findings)
        files = "PDF" if verified == 1 else "PDFs"
        result = Answers._empty("local", f"I checked {len(findings)} of the {len(context.entries)} references "
                                f"and verified {verified} public {files}.\n\n" + "\n".join(
                                    f"{entry.number}. {title} — {status}." for entry, title, _, status in findings))
        result["evidence"] = [self._bibliography_evidence(scope, context, entry) for entry in entries]
        result["links"] = [{"title": f"Reference {entry.number} · {status}", "url": url}
                           for entry, _, url, status in findings if url]
        return result

    def _bibliography_item(self, turn, stage, context, number, action, *, source=None):
        item = context.entries[-1] if number == -1 else next(
            (entry for entry in context.entries if entry.number == number), None)
        turn.bibliography = replace(context, active=item)
        if not item:
            return Answers._empty("clarification", f"I couldn’t find reference {number} in {Path(context.member).name}.")
        result = Answers._empty("local", item.text)
        result["evidence"] = [self._bibliography_evidence(turn.scope, context, item)]
        if action == "cite":
            return result
        if not turn.scope.allow_web:
            result["answer"] += " Public web access is disabled for this request."
            if action == "download":
                result["status"] = "blocked"
            return result
        stage("locating_reference")
        options = {"download": action == "download", "stop": turn.scope.stop, "deadline": time.monotonic() + 35}
        if source:
            title, document, url = public_paper(item.title, item.text, source.url, **options)
            url = document.url if document and document.suffix == ".pdf" else source.url
        else:
            title, document, url = public_citation(item, **options)
        if turn.scope.stop.is_set():
            raise Interrupted("Request was stopped")
        if url:
            result["links"] = [{"title": "Open public source · " + (title or f"Reference {item.number}"), "url": url}]
        if action == "download" and document and document.suffix == ".pdf":
            name, raw = document.attachment(title)
            artifact = self._store_artifact(turn.scope, name, raw)
            result["answer"] = f"I downloaded and verified the PDF for reference {item.number}, {title}."
            result["artifacts"] = [artifact]
            record = supplied_record("", title, f"Verified the title in the saved PDF ({len(raw):,} bytes).",
                                     kind="external", url=document.url)
            record.update(locator="PDF download receipt", digest=artifact["sha256"])
            result["evidence"].append(self._web_citation(turn.scope, record, record["text"]))
        elif (action == "download" and document and document.markup and len(document.prose.strip()) >= 65
              and not re.search(r"\bpdf\b", turn.question, re.I)):
            name, raw = document.attachment(title or f"Reference {item.number}")
            artifact = self._store_artifact(turn.scope, name, raw)
            result["answer"] = f"I saved the cited webpage for reference {item.number} as a text file."
            result["artifacts"] = [artifact]
            record = supplied_record("", title, f"Saved a text copy of the public page ({len(raw):,} bytes).",
                                     kind="external", url=document.url)
            record.update(locator="webpage download receipt", digest=artifact["sha256"])
            result["evidence"].append(self._web_citation(turn.scope, record, record["text"]))
        elif action == "download":
            result["status"] = "unknown"
            if urlsplit(url).path.casefold().endswith(".pdf"):
                result["answer"] += " I found a repository PDF link. The Pi couldn’t save a verified copy."
                result["answer"] += " You can open it in your browser, download it there, and attach it here for analysis."
                result["links"] = [{"title": "Open the repository PDF in your browser", "url": url}]
            else:
                result["answer"] += (" I found its public page, but couldn’t verify a PDF to download." if url
                                     else " I couldn’t verify a publicly downloadable PDF for this citation.")
        elif url:
            result["answer"] += " I found a public link for this citation."
        if url:
            source = WebSource(title or item.title, url, scholarly=True)
            turn.web_context = WebContext((source,), source)
        if action == "download" and SUMMARY.search(turn.continued_question or turn.question) and document:
            records, sections = overview_records(document, title, pdf_page_limit=30)
            summary = self._summarize_public_document(turn, stage, title, records, sections)
            result["answer"] += " " + summary["answer"]
            result["evidence"].extend(summary["evidence"])
        return result

    def _scholarly_followup(self, turn):
        question = turn.continued_question or turn.question
        with self.lock:
            context = self.web_contexts.get(turn.conversation, WebContext())
        if not any(source.scholarly for source in context.sources):
            return ""
        if self._named_public_comparison(question, context):
            return "compare"
        if PAPER_COMPARISON.search(question) and (PUBLIC_PAPER_SET.search(question) or SINGLE_PUBLIC_COMPARISON.search(question)
                                                  or PUBLIC_COMPARISON.search(question)):
            return "compare"
        if web_action(question) == "download" and PUBLIC_PAPER_SET.search(question) and not NO_DOWNLOAD.search(question):
            return "download"
        return ""

    @staticmethod
    def _named_public_comparison(question, context):
        match = re.search(r"\b(?:compare|contrast|difference(?:s)? between)\s+(.+?)\s+"
                          r"(?:with|against|versus|and)\s+(.+?)(?:[.!?]|$)", question, re.I)
        if not match:
            return None
        candidates = [source for source in context.sources if source.scholarly]
        arxiv = [source for source in candidates if arxiv_pdf_url(source.url)]
        matches = {source for label in match.groups() for source in
                   (title_matches(paper_title_request(label), candidates) or paper_reference(label, arxiv, context.active))}
        return next(iter(matches)) if len(matches) == 1 else None

    def _fetch_scholarly_sources(self, turn, stage, sources, *, save, prefer_original=False):
        scope = turn.scope
        stage("locating_reference")
        deadline = time.monotonic() + 42

        def acquire(source):
            abstract_only = source.passages and all("abstract" in part["locator"].casefold() for part in source.passages)
            if source.passages and not save and not (prefer_original and abstract_only):
                return source, None
            if arxiv_pdf_url(source.url):
                title, url = source.title, source.url
                try:
                    document = self._verified_arxiv_document(scope, source, deadline)
                except (InputError, OSError, ValueError, PyPdfError):
                    document = None
            else:
                document = self._saved_public_pdf(source)
                title, url = source.title, source.url
                if document is None:
                    title, document, url = public_paper(source.title, source=source.url, download=True,
                                                        stop=scope.stop, deadline=deadline)
            if scope.stop.is_set():
                raise Interrupted("Request was stopped")
            passages = source.passages
            if document:
                if (abstract := document.markup.abstract() if document.markup else ""):
                    breakdown = supplied_record("", title, abstract, kind="external", url=document.url)
                    records = [{**breakdown, "locator": "Public abstract"}]
                else:
                    records, _ = overview_records(document, title, pdf_page_limit=18)
                excerpts = paper_passages(records) or overview_passages(records)
                result_pages = [part for part, _ in paper_results_passages(records)]
                candidates = {record["locator"]: record for record in
                              [*records[:1], *result_pages, *(part for part, _ in excerpts)]}
                passages = tuple(candidates.values()) or passages
            source = replace(source, title=title or source.title, url=url or source.url, passages=passages)
            return source, document

        with ThreadPoolExecutor(max_workers=min(4, len(sources))) as worker:
            fetched = list(worker.map(acquire, sources))
        if scope.stop.is_set():
            raise Interrupted("Request was stopped")
        artifacts, saved = [], {}
        resolved = []
        if save:
            stage("saving_web_document")
        for source, document in fetched:
            if save and document and document.suffix == ".pdf":
                filename, raw = document.attachment(source.title)
                artifact = self._store_artifact(scope, filename, raw)
                artifacts.append(artifact)
                saved[source.title] = artifact
                source = replace(source, pdf_artifact=(artifact["id"], filename, artifact["sha256"]))
            resolved.append(source)
        return resolved, artifacts, saved

    def _download_scholarly_sources(self, turn, stage, *, selected=None, context=None):
        if not turn.scope.allow_web:
            return Answers._empty("blocked", "Public web access is disabled for this request.")
        if context is None:
            with self.lock:
                context = turn.web_context or self.web_contexts.get(turn.conversation, WebContext())
        sources = [selected] if selected else [source for source in context.sources if source.scholarly]
        if not sources:
            return Answers._empty("clarification", "Which public papers should I download?")
        fetched, artifacts, saved = self._fetch_scholarly_sources(turn, stage, sources, save=True)
        updates = {source.url: updated for source, updated in zip(sources, fetched)}
        retained = tuple(updates.get(source.url, source) for source in context.sources)
        if selected:
            active = fetched[0]
            answer = (f"I downloaded and verified the PDF for {active.title}."
                      if artifacts else f"I couldn’t verify a downloadable PDF for {active.title}.")
        else:
            active = fetched[0] if len(fetched) == 1 else updates.get(context.active.url) if context.active else None
            answer = f"I saved and verified {len(artifacts)} of {len(fetched)} requested PDFs."
        turn.web_context = WebContext(retained, active)
        result = Answers._empty("local" if artifacts else "unknown", answer)
        result["artifacts"] = artifacts
        if selected:
            result["links"] = [{"title": "Open the public record", "url": selected.url}]
            if active.url != selected.url:
                result["links"].append({"title": "Open the verified publisher PDF" if artifacts else "Open the public source",
                                        "url": active.url})
            if not artifacts:
                result["answer"] += " The public record is linked for a browser download."
        else:
            result["links"] = WebContext(tuple(fetched)).links()
        for source in fetched:
            artifact = saved.get(source.title)
            if artifact:
                record = {**supplied_record("", source.title, f"Saved {artifact['bytes']:,} verified PDF bytes.",
                                             kind="external", url=source.url),
                          "locator": "PDF download receipt", "digest": artifact["sha256"]}
                result["evidence"].append(self._web_citation(turn.scope, record, record["text"]))
            elif not selected:
                result["answer"] += f" I couldn’t verify a downloadable PDF for {source.title}. Its source link is included."
            if SUMMARY.search(turn.continued_question or turn.question) and source.passages:
                excerpts = paper_passages(source.passages) or overview_passages(source.passages)
                if excerpts:
                    supporting, sentence = excerpts[0]
                    result["answer"] += f" {source.title}. {sentence}"
                    result["evidence"].append(self._web_citation(turn.scope, supporting, sentence))
        return result

    def _compare_scholarly_sources(self, turn, stage, name, member, raw):
        scope, question = turn.scope, turn.continued_question or turn.question
        if not scope.allow_web:
            return Answers._empty("blocked", "Public web access is disabled for this comparison.")
        with self.lock:
            context = turn.web_context or self.web_contexts.get(turn.conversation, WebContext())
        sources = [source for source in context.sources if source.scholarly]
        if not sources:
            return Answers._empty("clarification", "Which public paper should I compare with the local paper?")
        named_source = self._named_public_comparison(question, context)
        if named_source:
            sources = [named_source]
        elif (SINGLE_PUBLIC_COMPARISON.search(question) or PUBLIC_COMPARISON.search(question)) and not PUBLIC_PAPER_SET.search(question):
            if context.active in sources:
                sources = [context.active]
            elif len(sources) > 1:
                result = Answers._empty("clarification", "Which public paper should I compare? You can name one or ask me to compare all of them.")
                result["links"] = context.links()
                return result
        save = bool(PAPER_DOWNLOAD.search(question) and not NO_DOWNLOAD.search(question))
        selected, artifacts, _ = self._fetch_scholarly_sources(turn, stage, sources, save=save,
                                                               prefer_original=len(sources) == 1)
        updates = {source.url: observation for source, observation in zip(sources, selected)}
        retained = tuple(updates.get(source.url, source) for source in context.sources)
        active = context.active
        if len(selected) == 1:
            active = selected[0]
        elif active:
            active = updates.get(active.url, active)
        turn.web_context = WebContext(retained, active)
        local_name = f"{name}/{member}" if name else member
        local = [{**supplied_record("", part.source, part.text), "locator": part.locator,
                  "digest": part.digest, "collection": scope.collection, "archive_member": member if name else ""}
                 for part in extract(local_name, raw, pdf_layout=False) if part.kind != "visual"]
        external = [source for source in selected if source.passages]
        if not local or not external:
            result = Answers._empty("unknown", "I found the sources, but couldn’t verify readable evidence from both sides.")
        else:
            excerpts = paper_passages(local)
            compare_results = bool(re.search(r"\b(?:results?|performance|benchmarks?)\b", question, re.I))
            numeric = paper_results_passages(local) if compare_results else []
            records = list({record["locator"]: record for record in
                            [*local[:2], *(item for item, _ in [*numeric, *excerpts])]}.values())
            records.extend(part for source in external for part in source.passages[:4])
            names = ", ".join(source.title for source in external)
            request = (f"{question}\nCompare the local paper {Path(member).name} with the verified public source(s) {names}. "
                       "Explain similarities and differences in datasets, methods or evaluation where supported. "
                       "Do not rank performance directly across different datasets or evaluation setups. "
                       "Use metadata or an abstract only for claims supported by that material. Cite the local paper and every public paper you discuss.")
            try:
                result = self.answers.answer(request, scope, records=records, on_event=stage, deadline_seconds=32)
            except Interrupted:
                raise
            except BackendError:
                result = Answers._empty("unknown", "")
            urls = {evidence.get("url") for evidence in result["evidence"]}
            covered = all(any(part["url"] in urls for part in source.passages) for source in external)
            if result["status"] != "answered" or not covered or not any(
                    e.get("source") == local_name and e.get("kind") != "external" for e in result["evidence"]):
                result = self._scholarly_comparison_excerpts(scope, member, excerpts, external, numeric=numeric)
            if name:
                turn.archive_read_members = (member,)
        skipped = [source.title for source in selected if source not in external]
        if skipped:
            result["answer"] += " I could only verify the catalog entries for " + ", ".join(skipped) + "."
        abstract_only = [source.title for source in external if all("abstract" in part["locator"].casefold()
                                                                   for part in source.passages)]
        if abstract_only:
            result["answer"] += " For " + ", ".join(abstract_only) + ", the comparison uses the available abstract."
        result["artifacts"] = artifacts
        if save:
            result["answer"] = f"I verified {len(artifacts)} of {len(selected)} requested PDF downloads. " + result["answer"]
        result["links"] = WebContext((active,), active).links() if named_source else turn.web_context.links()
        return result

    def _comparison_infographic(self, scope, member, comparison, question):
        if comparison["status"] != "answered":
            return comparison
        evidence = comparison["evidence"]
        cards = [(f"{item['source']} · {item['locator']}", item["quotes"][0])
                 for item in evidence if item["quotes"]]
        if not cards:
            return Answers._empty("unknown", "I couldn’t verify findings for the comparison infographic.")
        artifact = self._store_artifact(scope, "Study comparison.html", study_html(
            Path(member).name or "Sources in the comparison", cards,
            title="Study comparison", introduction=comparison["answer"]))
        artifact["preview_url"] = artifact["url"] + "?preview=1"
        artifacts = [artifact]
        if re.search(r"\bpng\b", question, re.I):
            artifacts.append(self._store_artifact(scope, "Study comparison.png",
                                                  study_png("Study comparison", [("Comparison", comparison["answer"]), *cards])))
        result = Answers._empty("local", "I created an infographic from the verified comparison, with citations to its sources.")
        result.update(evidence=evidence, links=comparison["links"], artifacts=artifacts,
                      paper_infographic={"member": member, "artifacts": artifacts, "summary": comparison["answer"],
                                         "rows": [{"source": item["source"], "locator": item["locator"],
                                                   "quote": item["quotes"][0], "digest": item["digest"],
                                                   "url": item.get("url"), "kind": item.get("kind", "document"),
                                                   "archive_member": item.get("archive_member")}
                                                  for item in evidence if item["quotes"]]})
        return result

    def _comparison_graphic_followup(self, turn):
        question = turn.continued_question or turn.question
        if not INFOGRAPHIC_REQUEST.search(question) or not PRIOR_COMPARISON.search(question):
            return None
        with self.lock:
            comparison = next((previous.comparison for previous in reversed(self.jobs.values())
                               if previous.conversation == turn.conversation and previous.stage == "completed"
                               and previous.scope.collection == turn.scope.collection and previous.comparison), None)
        if not comparison:
            return Answers._empty("clarification", "Which comparison should I use? Compare the sources in this conversation first.")
        citations = []
        for item in comparison["evidence"]:
            record = {**item, "text": "\n".join(item["quotes"])}
            observed = turn.scope.add([record])[0]
            citations.append({**item, "evidence_id": observed["evidence_id"]})
        return self._comparison_infographic(turn.scope, comparison["member"],
                                           {**comparison, "evidence": citations}, question)

    def _scholarly_comparison_excerpts(self, scope, member, local, external, *, numeric=()):
        pairs = [(source, paper_passages(source.passages) or overview_passages(source.passages)) for source in external]
        if not local or not any(readings for _, readings in pairs):
            return Answers._empty("unknown", "I couldn’t verify a comparison from the readable passages.")
        if numeric:
            record, quote = numeric[0]
            messages = [f"{Path(member).name} reports: {quote}"]
            evidence = [self._web_citation(scope, record, quote)]
            for source, readings in pairs:
                metrics = paper_results_passages(source.passages)
                if metrics or readings:
                    record, quote = (metrics or readings)[0]
                    note = "" if metrics else " I could verify its study description."
                    messages.append(f"{source.title}.{note} {quote}")
                    evidence.append(self._web_citation(scope, record, quote))
            result = Answers._empty("answered", "\n\n".join(messages) +
                                    "\n\nThese figures come from each paper’s own evaluation setup.")
            result["evidence"] = evidence
            return result
        messages, evidence = [], []
        for source, readings in pairs:
            if not readings:
                messages.append(f"I couldn’t verify a comparable passage from {source.title}.")
                continue
            answer = self._paper_comparison_excerpts(scope, member, source.title, [local, readings])
            messages.append(answer["answer"])
            evidence.extend(answer["evidence"])
        result = Answers._empty("answered", "\n\n".join(messages))
        result["evidence"] = list({item["evidence_id"]: item for item in evidence}.values())
        return result

    def _compare_public_paper(self, turn, stage, name, archive, selected):
        scope, question = turn.scope, turn.continued_question or turn.question
        local = [entry for entry in selected if Path(entry["name"]).suffix.casefold() == ".pdf"]
        if len(local) != 1:
            turn.pending_paper_comparison = True
            return Answers._empty("clarification", "Which paper in the selected ZIP should I compare with the public paper?")
        if not scope.allow_web:
            return Answers._empty("blocked", "Public web access is required to download the comparison paper.")
        member = local[0]["name"]
        if local[0]["bytes"] > MAX_FILE:
            return Answers._empty("blocked", "The selected local PDF exceeds the reading limit.")
        parts = [part for part in extract(f"{name}/{member}", archive.read(member), pdf_layout=False)
                 if part.kind != "visual"]
        if not parts:
            return Answers._empty("unknown", "I couldn’t extract readable text from the local paper.")
        with self.lock:
            context = self.bibliographies.get(turn.conversation)
        if not context or context.collection != scope.collection:
            context = Bibliography(scope.collection, member, citations(parts))
        citation = named_citation(question, context)
        if not citation and CITED_PAPER_TARGET.search(question):
            citation = context.active
        url = next(iter(mail.HTTPS_LINK.findall(question)), "").rstrip(".,;)]}")
        title_match = PUBLIC_PAPER_NAME.search(question)
        if not (citation or url or title_match):
            return Answers._empty("clarification", "Which public paper should I download? Give me its title or link.")
        deadline = time.monotonic() + 35
        stage("locating_reference")
        if citation:
            turn.bibliography = replace(context, active=citation)
            title, document, url = public_citation(citation, download=True, stop=scope.stop, deadline=deadline)
        else:
            title, document, url = public_paper(title_match[1].strip(" “\"”") if title_match else "",
                                                source=url, download=True, stop=scope.stop, deadline=deadline)
        if scope.stop.is_set():
            raise Interrupted("Request was stopped")
        if not document or document.suffix != ".pdf":
            result = Answers._empty("unknown", "I found the local paper, but couldn’t verify a public PDF for comparison.")
            if url:
                result["links"] = [{"title": title or "Public record", "url": url}]
            return result
        title = title or "Public paper"
        filename, downloaded = document.attachment(title)
        artifact = self._store_artifact(scope, filename, downloaded)
        external, _ = overview_records(document, title, pdf_page_limit=35)
        archive_records = [{**supplied_record("", part.source, part.text), "locator": part.locator,
                            "digest": part.digest, "collection": scope.collection, "archive_member": member}
                           for part in parts]
        excerpts = [paper_passages(records) for records in (archive_records, external)]
        records = []
        for candidates, observed in zip((archive_records, external), excerpts):
            unique = {record["locator"]: record for record in [*candidates[:3], *(record for record, _ in observed)]}
            records.extend(unique.values())
        request = (f"Compare {Path(member).name} with {title} using the supplied papers. State the shared research "
                   "question and differences in data, training or evaluation only where supported. Distinguish reported "
                   "results from comparable metrics. Cite short exact quotes from both papers.")
        try:
            result = self.answers.answer(request, scope, records=records, on_event=stage, deadline_seconds=35)
        except Interrupted:
            raise
        except BackendError:
            result = Answers._empty("unknown", "")
        if (result["status"] != "answered" or not any(item.get("archive_member") == member for item in result["evidence"])
                or not any(item.get("url") == document.url for item in result["evidence"])):
            result = self._paper_comparison_excerpts(scope, member, title, excerpts)
        result["answer"] = "I downloaded the public PDF. " + result["answer"]
        result["artifacts"] = [artifact]
        result["links"] = [{"title": "Open public PDF · " + title, "url": document.url}]
        return result

    def _paper_comparison_excerpts(self, scope, member, title, excerpts):
        if not all(excerpts):
            return Answers._empty("unknown", "The extracted text didn’t support a two-paper comparison.")
        methods = re.compile(r"\b(?:train\w*|evaluat\w*|model|method|dataset|algorithm)\b", re.I)
        chosen = [sorted(items, key=lambda pair: bool(methods.search(pair[1])), reverse=True)[:2] for items in excerpts]
        phrases = []
        local_text = " " + " ".join(tokens(" ".join(record["text"] for record, _ in excerpts[0]))) + " "
        external_words = tokens(title)
        for size in (5, 4, 3):
            phrases.extend(" ".join(external_words[index:index + size])
                           for index in range(len(external_words) - size + 1)
                           if external_words[index] not in STOP and external_words[index + size - 1] not in STOP)
        shared = next((phrase for phrase in phrases if f" {phrase} " in local_text), "")
        body = [f"From {label}. " + " ".join(quote for _, quote in found)
                for label, found in zip((Path(member).name, title), chosen)]
        opening = f"Both papers discuss {shared}. " if shared else ""
        result = Answers._empty("answered", opening + "Here is how each paper describes its study. " + "\n\n".join(body))
        result["evidence"] = [self._web_citation(scope, record, quote) for group in chosen for record, quote in group]
        return result

    def _related_uploaded_papers(self, turn, stage, name, member, raw):
        if not turn.scope.allow_web:
            return Answers._empty("blocked", "Public web access is disabled for this research request.")
        source = f"{name}/{member}" if name else member
        first = next((part for part in extract(source, raw, pdf_layout=False) if part.kind != "visual"), None)
        if not first:
            return Answers._empty("unknown", "I couldn’t read the selected paper to identify its research topic.")
        if turn.research_provider == "arxiv" or ARXIV_SOURCE.search(
            normalize_arxiv_source(turn.continued_question or turn.question)
        ):
            turn.research_provider = "arxiv"
            title = self._paper_title(first, author_line(first.text))
            headline = next((line.strip() for line in first.text.splitlines() if len(tokens(line)) >= 4), "")
            topic = (headline or title).split(":", 1)[0] or Path(member).stem.replace("_", " ")
            topic = re.sub(r"^\s*(?:for|on|about)\s+|\s*\([A-Z0-9-]{2,10}\)\s*$", "", topic, flags=0).strip(" .")
            words = topic.split()
            fallback = (" ".join(words[:3]),) if len(words) > 3 else ()
            result = self._arxiv_papers_reply(turn, stage, topic, fallback_topics=fallback)
            result["evidence"].insert(0, self._observed_citation(turn.scope, first.source, first.locator,
                                                               title, first.digest, member=member if name else ""))
            return result
        stage("reading_web")
        recent = bool(RECENT_RESEARCH.search(turn.continued_question or turn.question))
        try:
            title, records = self._paper_literature_records(first, author_line(first.text), recent=recent)
        except (InputError, OSError, ValueError) as exc:
            return Answers._empty("blocked", f"The literature lookup did not complete. {response_error(exc)}")
        if not records:
            return Answers._empty("unknown", f"The literature index returned no verifiable matches for {title}.")
        if recent:
            cutoff = time.gmtime().tm_year - 3
            records = [record for record in records if (match := re.search(r"\((\d{4})\)$", record["text"].splitlines()[0]))
                       and int(match[1]) >= cutoff]
            records.sort(key=lambda item: item.get("publication_date") or
                         (int(item["text"].splitlines()[0][-5:-1]),), reverse=True)
            if not records:
                return Answers._empty("unknown", f"I found no dated matches for {title} within the past three years.")
        if re.search(r"\b(?:(?:a|one)\s+(?:(?:similar|related|recently published|recent)\s+)?|recently published\s+)paper\b",
                     turn.question, re.I):
            records = records[:1]
        result = self._related_paper_reply(turn.scope, records)
        result["evidence"].insert(0, self._observed_citation(turn.scope, first.source, first.locator,
                                                           title, first.digest, member=member if name else ""))
        turn.web_context = self._literature_context(records)
        return result

    @staticmethod
    def _literature_context(records):
        sources = []
        for record in records:
            abstract = record["text"].partition("\n")[2].strip()
            passages = ({**record, "text": abstract, "locator": "Crossref abstract"},) if len(abstract) >= 65 else ()
            sources.append(WebSource(record["source"], record["url"], scholarly=True, passages=passages,
                                     authors=tuple(record.get("authors", ()))))
        return WebContext(tuple(sources), sources[0] if len(sources) == 1 else None)

    def _requested_scholarly_paper(self, turn, stage):
        question = turn.continued_question or turn.question
        action = action_for_reference(question)
        if (action not in {"find", "download"} or PAPER_COMPARISON.search(question) or requests_gmail(question)
                or (action == "find" and not WEB.search(question)) or mail.HTTPS_LINK.search(question)):
            return None
        title = requested_paper_title(question)
        if not title:
            return None
        if not turn.scope.allow_web:
            return Answers._empty("blocked", "Public web access is disabled for this request.")
        stage("locating_reference")
        title, document, url = public_paper(title, download=action == "download", stop=turn.scope.stop,
                                            deadline=time.monotonic() + 35)
        if turn.scope.stop.is_set():
            raise Interrupted("Request was stopped")
        if not url:
            return Answers._empty("clarification", "I couldn’t verify a close match for that paper. Can you give me its DOI or public link?")
        source = WebSource(title, url, scholarly=True)
        result = Answers._empty("answered", f"I found {title}.")
        result["links"] = [{"title": title, "url": url}]
        if action == "download":
            if document and document.suffix == ".pdf":
                filename, raw = document.attachment(title)
                artifact = self._store_artifact(turn.scope, filename, raw)
                result["artifacts"] = [artifact]
                source = replace(source, pdf_artifact=(artifact["id"], filename, artifact["sha256"]))
                result["answer"] += " I verified the title in the downloaded PDF."
            else:
                result["status"] = "unknown"
                result["answer"] += " I couldn’t verify a downloadable public PDF."
        record = supplied_record("", title, title, kind="external", url=url)
        record["locator"] = "verified public PDF title" if document and document.suffix == ".pdf" else "public scholarly record"
        result["evidence"] = [self._web_citation(turn.scope, record, title)]
        turn.web_context = WebContext((source,), source)
        return result

    def _read_paper_infographic(self, scope, visuals):
        if not visuals:
            return Answers._empty("clarification", "Create an infographic from the selected paper first, then I can read it aloud.")
        visual = visuals[0]
        result = Answers._empty("local", visual.get("summary") or "Here are the findings on the infographic. "
                                + " ".join(row["quote"] for row in visual["rows"]))
        result["read_full"] = True
        result["paper_infographic"] = visual
        result["artifacts"] = visual["artifacts"]
        for row in visual["rows"]:
            record = {**supplied_record("", row["source"], row["quote"], kind=row.get("kind", "document"),
                                       url=row.get("url")),
                      "locator": row["locator"], "digest": row["digest"]}
            if record["kind"] != "external":
                record["archive_member"] = row.get("archive_member", visual["member"])
            result["evidence"].append(self._web_citation(scope, record, row["quote"]))
        return result

    def _uploaded_document_action(self, turn, stage, name, member, raw, references, infographic_request):
        scope, question = turn.scope, turn.continued_question or turn.question
        parts = [part for part in extract(f"{name}/{member}", raw, pdf_layout=False) if part.kind != "visual"]
        if not parts:
            return Answers._empty("unknown", f"I couldn’t read {member}.")
        if references:
            found = citations(parts)
            if not found:
                return Answers._empty("unknown", f"I couldn’t verify individual bibliography entries in {member}.")
            context = Bibliography(scope.collection, member, found)
            turn.bibliography = context
            if BIBLIOGRAPHY_AVAILABILITY.search(question):
                return self._bibliography_availability(turn, stage, context, found[:list_size(question, default=8)])
            if (number := requested_number(question)) is not None:
                return self._bibliography_item(turn, stage, context, number, action_for_reference(question))
            items = found[:list_size(question)]
            result = Answers._empty("local", "\n\n".join(item.text for item in items))
            result["evidence"] = [self._bibliography_evidence(scope, context, item) for item in items]
            return result
        if infographic_request:
            selected_slide = SLIDE_SCOPE.search(question)
            if selected_slide:
                slide = (spoken_number(selected_slide[1].lower()) if selected_slide[1]
                         else SPOKEN_ORDINALS[selected_slide[2].lower()])
                label = f"slide {slide}"
                parts = [part for part in parts if part.locator.casefold() == label]
                if not parts:
                    return Answers._empty("clarification", f"I couldn’t find readable content on {label} of {Path(member).name}.")
            rows = []
            for part in parts:
                for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z])", " ".join(part.text.split())):
                    if 48 <= len(sentence) <= 270 and len(rows) < 3 and (selected_slide or re.search(
                        r"\b(?:findings?|results?|demonstrat\w*|achiev\w*|this (?:paper|study))\b", sentence, re.I
                    )):
                        rows.append((part, sentence))
            if selected_slide and not rows:
                rows = [(parts[0], line.strip()) for line in parts[0].text.splitlines() if 8 <= len(line.strip()) <= 270][:3]
            if not rows:
                return Answers._empty("unknown", f"I couldn’t find enough complete findings in {member} to make an infographic.")
            filename = Path(member).name
            findings = [(part.locator, snippet) for part, snippet in rows]
            source_label = f"{label} of {filename}" if selected_slide else filename
            result = Answers._empty("local", f"I created an infographic with cited findings from {source_label}.")
            result["artifacts"] = [self._store_artifact(scope, "Study findings.html", study_html(filename, findings))]
            result["artifacts"][0]["preview_url"] = result["artifacts"][0]["url"] + "?preview=1"
            if re.search(r"\bpng\b", question, re.I):
                result["artifacts"].append(self._store_artifact(scope, "Study findings.png", study_png(filename, findings)))
                result["answer"] += " Both HTML and PNG are available."
            result["evidence"] = [self._observed_citation(scope, part.source, part.locator, snippet,
                                  part.digest, member=member) for part, snippet in rows]
            result["paper_infographic"] = {"member": member, "artifacts": result["artifacts"],
                                           "rows": [{"source": part.source, "locator": part.locator,
                                                     "quote": snippet, "digest": part.digest} for part, snippet in rows]}
            return result
        excerpt = "\n\n".join(part.text for part in parts)[:11000]
        result = Answers._empty("local", excerpt)
        result["read_full"] = True
        result["evidence"] = [self._observed_citation(scope, part.source, part.locator, part.text,
                              part.digest, member=member) for part in parts[:5]]
        return result

    def _answer_uploaded_members(self, turn, stage, name, archive, selected, abstract, compare):
        scope, question = turn.scope, turn.continued_question or turn.question
        records = []
        all_files = set()
        for entry in selected:
            if scope.stop.is_set():
                raise Interrupted("Request was stopped")
            member = entry["name"]
            source = f"{name}/{member}"
            parts = [part for part in extract(source, archive.read(member), pdf_layout=False) if part.kind != "visual"]
            if not parts:
                return Answers._empty("unknown", f"I couldn’t extract readable evidence from {member}.")
            turn.archive_read_members += (member,)
            all_files.add(source)
            if not compare and re.search(r"\b(?:readme|columns?|layout|schema)\b", question, re.I) and re.search(
                r"\b(?:contents?|summari[sz]e|summary|columns?|layout|schema|describe|explain)\b", question, re.I
            ):
                result = self._document_column_schema(scope, member, parts)
                if result is not None:
                    return result
            if abstract and not compare and Path(member).suffix.casefold() == ".pdf":
                for part in parts[:2]:
                    start = re.search(r"(?im)^[ \t]*abstract\b[\s:–—-]*", part.text)
                    if not start:
                        continue
                    body = re.split(r"(?im)^[ \t]*(?:index\s*terms|key\s*words|(?:[IVX]+\.?\s+)?introduction)\b",
                                    part.text[start.end():], maxsplit=1)[0]
                    body = " ".join(body.split())[:3600]
                    if not body:
                        continue
                    if re.search(r"\b(?:read|quote|recite)\b", question, re.I):
                        result = Answers._empty("answered", body)
                        result.update(read_full=True, evidence=[self._observed_citation(
                            scope, part.source, part.locator, body, part.digest, member=member)])
                        return result
                    parts = [replace(part, text=body)]
                    break
            count = min(8, len(parts))
            sample = parts if len(parts) <= count else [parts[i * (len(parts) - 1) // (count - 1)] for i in range(count)]
            records.extend({**supplied_record("", part.source, focused_text(part.text, question, 4600)),
                            "locator": part.locator, "archive_member": member, "digest": part.digest,
                            "collection": scope.collection} for part in sample)
        scope.archive_required = True
        paper_results = len(selected) == 1 and not compare and Path(selected[0]["name"]).suffix.casefold() == ".pdf" and (
            RESULTS_FOLLOWUP.search(question) or RESULTS_REQUEST.search(question))
        if paper_results:
            question += f"\nUse {Path(selected[0]['name']).name} to identify the evaluation setup and the reported test results."
        if compare:
            question += ("\nGive a concise, distinct finding for each requested file before you compare them. "
                         "Use each original file's evidence. Give each supporting quote its own entry and keep "
                         "quotes short. Keep training data and held-out evaluation data distinct. "
                         "State the comparison only where the evidence supports it.")
        question += ("\nPreserve source quantities, their units, and what they count. Distinguish a total from its "
                     "components and report conflicting source labels explicitly.")
        result = self._answer_pdf_content(question, scope, records, stage)
        if paper_results and result["status"] == "unknown":
            findings = []
            for record in records:
                body = re.split(r"(?im)^\s*(?:references|bibliography)\s*$", record["text"], maxsplit=1)[0]
                for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z])", " ".join(body.split())):
                    if 45 <= len(sentence) <= 270 and re.search(
                        r"\b(?:results show|achieves?|measured|outperform\w*|achieved)\b", sentence, re.I
                    ):
                        findings.append((record, sentence))
            if findings:
                result = Answers._empty("answered", "Here are the reported findings. " + " ".join(
                    sentence for _, sentence in findings[:4]))
                result["evidence"] = [self._web_citation(scope, record, sentence) for record, sentence in findings[:4]]
        if compare and result["status"] == "answered" and not all_files <= {item["source"] for item in result["evidence"]}:
            return Answers._empty("unknown", "I couldn’t verify the comparison from every requested ZIP member.")
        return result

    def _document_column_schema(self, scope, member, parts):
        declarations = []
        for part in parts:
            for clause in re.finditer(r"\b(\d{1,4})\s+columns?(?:\s+of\s+\w+)?\b", part.text, re.I):
                declarations.append((part, clause))
        if len({clause[1] for _, clause in declarations}) != 1:
            return None
        part, clause = declarations[0]
        columns = int(clause[1])
        entries = []
        for schema in parts[parts.index(part):]:
            for entry in re.finditer(r"(?m)^[ \t]*(\d{1,4})[.)][ \t]+([^\n]+)$", schema.text):
                if int(entry[1]) == len(entries) + 1 <= columns:
                    entries.append((schema, entry))
        if len(entries) < min(4, columns) or not entries:
            return None
        answer = f"{Path(member).name} describes {columns} columns total."
        end = min(len(entries), 8)
        for index in range(end - 1):
            repeated = re.fullmatch(r"(.+?)\s+1", entries[index][1][2].strip())
            if repeated and normalized(entries[index + 1][1][2]) == normalized(repeated[1] + " 2"):
                answer += f" The {repeated[1].lower()} fields start at column {index + 1}."
        answer += " The listed fields begin with " + "; ".join(entry[2].strip() for _, entry in entries[:end]) + "."
        result = Answers._empty("local", answer)
        result["evidence"] = [
            self._observed_citation(scope, part.source, part.locator, clause[0], part.digest, member=member),
            *[self._observed_citation(scope, schema.source, schema.locator, entry[0].strip(),
                                      schema.digest, member=member) for schema, entry in entries[:end]],
        ]
        return result

    def _inspect_saved_archive(self, turn, stage):
        if turn.scope.collection or WEB.search(turn.question) or requested_zip(turn.question) or requests_gmail(turn.question):
            return None
        question = turn.continued_question or turn.question
        size = DATASET_SIZE.search(question)
        abstract = re.search(r"\babstract\b", question, re.I)
        findings = re.search(r"\b(?:findings|conclusions?)\b", question, re.I)
        listing = (re.search(r"\b(?:list|show|which|what)\b.+\b(?:files|members|contents)\b", question, re.I)
                   and re.search(r"\b(?:extracted|zip|archive)\b", question, re.I))
        if not any((size, abstract, findings, listing)) or re.search(r"\b(?:compare|contrast|against)\b", question, re.I):
            return None
        explicit = ARCHIVE_SOURCE.search(question)
        with self.lock:
            current = self.open_archives.get(turn.conversation)
        followup = (size and current
                    or (abstract or findings) and re.search(r"\b(?:the|our|this|that) (?:final |project )?paper\b", question, re.I))
        if not explicit and not followup and not listing:
            return None
        saved = saved_archive(self.archives, question) if explicit else None
        receipt = saved or current
        if not receipt or not receipt.get("extracted_files"):
            if listing:
                return Answers._empty("clarification", "Which saved ZIP should I check? Give me the archive name or link.")
            return None
        turn.archive_focus = receipt
        members = receipt["extracted_files"]
        directory = self.archives / receipt["sha256"] / "files"
        if listing and not any((size, abstract, findings)):
            return self._list_saved_members(turn, receipt, directory)
        if size:
            candidates, subject = dataset_members(question, members)
            if not candidates:
                if not explicit and subject:
                    return None
                detail = f" matching {subject!r}" if subject else ""
                return Answers._empty("unknown", f"I couldn’t identify a dataset file{detail} in {receipt['filename']}.")
        else:
            candidates = [entry for entry in members if Path(entry["name"]).suffix.lower() == ".pdf"]
            final = [entry for entry in candidates if re.search(r"\bfinal\b", Path(entry["name"]).stem.replace("_", " "), re.I)]
            candidates = final or candidates
        if len(candidates) != 1:
            return Answers._empty("clarification", "Which file in the saved archive should I use?")
        entry = candidates[0]
        path = directory / entry["name"]
        if path.resolve() != path or not path.is_relative_to(directory) or not path.is_file() or path.stat().st_size != entry["bytes"]:
            return Answers._empty("blocked", "The extracted file is missing or its size has changed on the Pi.")
        stage("reading_saved_archive")
        if size:
            count = entry["bytes"]
            result = Answers._empty("answered", f"The extracted {path.name} is {count / 10**9:.2f} GB ({count / 1024**3:.2f} GiB), or {count:,} bytes on disk.")
            result["evidence"] = [self._observed_citation(
                turn.scope, receipt["filename"], "extraction manifest and local file size",
                f"{entry['name']} · {count} bytes", receipt["sha256"], member=entry["name"], url=receipt["url"])]
            return result
        if entry["bytes"] > 12 * 1024 * 1024:
            return Answers._empty("blocked", "The extracted paper exceeds the local reading limit.")
        passages = extract(entry["name"], path.read_bytes(), pdf_layout=False)
        if abstract:
            for part in passages[:2]:
                segment = re.search(r"\babstract\b[\s:\-–—]*(.{100,3700}?)(?=\b(?:index\s*terms|key\s*words|introduction)\b|\Z)",
                                    part.text, re.I | re.S)
                if segment:
                    body = " ".join(segment[1].split()).strip(" -–—:")
                    result = Answers._empty("answered", body)
                    result["evidence"] = [self._observed_citation(turn.scope, part.source, part.locator, body,
                                          part.digest, member=entry["name"], url=receipt["url"])]
                    if re.search(r"\b(?:extracted files|zip)\b", question, re.I):
                        result["archive"] = receipt
                    return result
        query = (f"What does the abstract of {path.name} report?" if abstract else
                 f"What are the main findings from the evaluation and conclusion in {path.name}? State concrete observed outcomes.")
        turn.scope.archive_required = True
        records = []
        for part in (passages[:2] if abstract else passages[:12]):
            if part.kind == "visual":
                continue
            record = supplied_record("", part.source, focused_text(part.text, query, 6000), url=receipt["url"])
            records.append({**record, "locator": part.locator, "archive_member": entry["name"], "digest": part.digest})
        result = self.answers.answer(query, turn.scope, records=records, on_event=stage)
        if abstract and result["status"] == "answered" and re.search(r"\b(?:extracted files|zip)\b", question, re.I):
            result["archive"] = receipt
        if result["status"] == "unknown":
            result["answer"] = "I found the final paper but couldn’t verify the requested passage from its text."
        return result

    def _list_saved_members(self, turn, receipt, directory):
        present, missing = [], []
        for entry in receipt["extracted_files"]:
            path = directory / entry["name"]
            try:
                valid = path.is_relative_to(directory) and path.resolve() == path and path.is_file() and path.stat().st_size == entry["bytes"]
            except OSError:
                valid = False
            (present if valid else missing).append(entry["name"])
        filename = receipt["filename"]
        result = Answers._empty("local", f"I found {len(present)} extracted files from {filename} on the Pi.")
        if missing:
            result["answer"] += f" {len(missing)} manifest entries are missing or have changed."
        result["archive"] = {**receipt, "extracted_members": present, "inventory": True,
                             "issues": [{"member": name, "reason": "Missing or changed on the Pi"} for name in missing]}
        result["evidence"] = [self._observed_citation(turn.scope, filename, "extraction manifest and local file sizes",
                              "\n".join(present) or "No extracted members verified on disk.", receipt["sha256"], url=receipt["url"])]
        return result

    def _archive_research_followup(self, turn, identity, stage):
        question = turn.continued_question or turn.question
        if turn.scope.collection or requested_zip(question) or requests_gmail(question):
            return None
        with self.lock:
            receipt = self.open_archives.get(turn.conversation)
        if receipt is None and ARCHIVE_SOURCE.search(question):
            receipt = saved_archive(self.archives, question)
        if not receipt:
            return None
        members = receipt["extracted_files"]
        directory = self.archives / receipt["sha256"] / "files"
        if self._scholarly_followup(turn) == "compare" and (entry := final_paper(members)):
            try:
                _, raw = verified_member(directory, entry)
            except (InputError, OSError) as exc:
                return Answers._empty("blocked", f"I couldn’t read the saved paper. {response_error(exc)}")
            turn.archive_focus = receipt
            return self._compare_scholarly_sources(turn, stage, receipt["filename"], entry["name"], raw)
        deck = re.fullmatch(r"(?:show(?: me)?|open|view)\s+(?:the )?(.+?)\s+(?:powerpoint|presentation|slide deck|pptx)[.?!]*", question, re.I)
        chart = re.search(r"\b(?:make|create|generate|build)\b.*\b(?:infographic|chart|plot)\b.*?\b(?:from|on|using|based on)\s+(?:the )?(.+?)\s*\bcsv\b", question, re.I)
        authors = re.search(r"\b(?:who (?:wrote|authored)|authors? (?:of|on))\b.*\b(?:paper|study)\b", question, re.I)
        relevance = re.search(r"\b(?:significan\w*|importance|impact)\b.*\b(?:study|research|results|findings|statistic\w*)\b", question, re.I)
        directions = RESEARCH_PATHS.search(question)
        related = RELATED_PAPERS.search(question)
        results = RESULTS_REQUEST.search(question) and ARCHIVE_CONTEXT.search(question)
        if not any((deck, chart, authors, relevance, directions, related, results)):
            return None
        if (directions or related) and not turn.scope.allow_web:
            return Answers._empty("blocked", "Public web access is disabled for this research request.")
        turn.archive_focus = receipt
        stage("reading_saved_archive")
        try:
            if deck:
                matches = match_member(members, deck[1], {".pptx", ".ppt", ".odp"})
                if matches:
                    return self._open_presentation(turn, identity, deck[1], stage, archive=(directory, receipt, matches))
                return None
            if chart:
                desired = chart[1].strip()
                matches = match_member(members, desired, {".csv"})
                if len(matches) != 1:
                    return Answers._empty("clarification", "Which CSV in the saved ZIP should I chart? Give me its filename.")
                entry = matches[0]
                _, raw = verified_member(directory, entry)
                table = CsvData.read(raw)
                groups = table.groups("RMSE")
                if not groups:
                    return Answers._empty("clarification", "Which numeric measure and grouping should I chart from this CSV?")
                html = infographic(Path(entry["name"]).stem.replace("_", " "), table, entry["name"], entry["sha256"])
                artifact = self._store_artifact(turn.scope, "Results infographic.html", html.encode(), generated=True)
                result = Answers._empty("answered", f"I created a downloadable infographic from {len(table.rows)} CSV rows across {len(groups)} model-condition groups.")
                result["artifacts"] = [artifact]
                result["evidence"] = [self._archive_table_citation(turn.scope, receipt, entry, table)]
                return result
            entry = final_paper(members)
            if not entry:
                return Answers._empty("clarification", "Which paper in the saved ZIP should I use?")
            _, raw = verified_member(directory, entry)
            pages = extract(entry["name"], raw, pdf_layout=False)
            if not pages:
                return Answers._empty("unknown", "The saved paper has no readable text.")
            byline = author_line(pages[0].text)
            if authors:
                if not byline:
                    return Answers._empty("unknown", "I couldn’t verify an author byline on the first page.")
                result = Answers._empty("answered", f"The authors listed on the paper are {byline}.")
                result["evidence"] = [self._archive_paper_citation(turn.scope, receipt, entry, pages[0], byline)]
                return result
            if related or directions:
                return self._archive_literature(turn, stage, receipt, directory, entry, pages, byline, bool(directions))
            return self._archive_results(turn, receipt, directory, entry, pages, bool(relevance))
        except (InputError, OSError, ValueError, RuntimeError, PyPdfError) as exc:
            if isinstance(exc, Interrupted):
                raise
            return Answers._empty("blocked", f"I couldn’t verify that research step. {response_error(exc)}")

    def _requested_reviewer(self, turn, stage):
        pending, turn.pending_review = turn.pending_review, None
        if REPEAT_REQUEST.fullmatch(turn.question):
            turn.pending_review = pending
            return Answers._empty("local", "")
        requested = reviewer_request(turn.question)
        if requested is None and pending is not None:
            requested = refine_review_request(pending, turn.question)
        if requested is None:
            return None
        scope = turn.scope
        if not scope.allow_web:
            return Answers._empty("blocked", "Public access is disabled for this study guide.")
        if not requested.topics:
            return Answers._empty("clarification", "Which course topics should the reviewer cover?")
        turn.pending_review = requested
        if not requested.repository and not requested.owner:
            return Answers._empty("clarification", "Whose public GitHub repository or which GitHub link should I use?")
        try:
            stage("finding_review_sources")
            reused_pin = False
            try:
                found = lookup_reviewer(requested)
            except InputError as exc:
                if not github_access_limited(exc):
                    raise
                found = verified_catalog(requested, self._recent_receipts())
                if not found:
                    return Answers._empty("blocked", "GitHub discovery is temporarily unavailable, and I couldn’t verify a saved catalog for this request.")
                reused_pin = True
            if not found:
                return Answers._empty("clarification", "I couldn’t verify a matching GitHub course catalog. Tell me the repository name or share its link, and I’ll continue your reviewer.")
            _, repository, index, rows = found
            stage("acquiring_review_sources")
            gathered, faults = acquire_review_sources(repository, index, rows, scope.stop)
            if scope.stop.is_set():
                raise Interrupted("Request was stopped")
            if not any(gathered.values()):
                return Answers._empty("blocked", "I found the course catalog, but couldn’t retrieve its selected notes or code.")
            stage("building_reviewer")
            source_zip, file_manifest = bundle_sources(index, gathered)
            guide = render_reviewer(repository, index, gathered, faults).encode()
            guide_info = self._store_artifact(scope, "Study reviewer.html", guide, generated=True)
            bundle_info = self._store_artifact(scope, "Reviewer sources.zip", source_zip)
        except Interrupted:
            raise
        except (InputError, OSError, ValueError, KeyError, TypeError) as exc:
            return Answers._empty("blocked", f"I couldn’t finish collecting the reviewer sources. {response_error(exc)}")
        covered = [topic for topic, items in gathered.items() if items]
        result = Answers._empty("answered", f"I created the study reviewer and saved {len(file_manifest) - 1} course files. "
                                f"It covers {len(covered)} requested topics with source links and reading pointers.")
        if any(faults.values()) or len(covered) < len(requested.topics):
            result["answer"] += " The reviewer marks any sources I couldn’t verify."
        if reused_pin:
            result["answer"] += " GitHub discovery is temporarily unavailable. I used the last verified catalog commit and downloaded its linked files."
        turn.pending_review = None
        if requested.open_result:
            guide_info = {**guide_info, "preview_url": guide_info["url"] + "?preview=1"}
        result["artifacts"] = [guide_info, bundle_info]
        result["study_review"] = {"repository": repository, "commit": index["commit"],
                                  "topics": covered, "worked_topics": [], "source_files": len(file_manifest) - 1,
                                  "missing_requested_topics": [topic for topic in requested.topics if topic not in covered],
                                  "unavailable_links": sum(len(links) for links in faults.values())}
        if reused_pin:
            result["study_review"]["catalog_method"] = "verified_previous_pin"
        turn.study_focus = {**result["study_review"], "catalog":index["url"], "bundle":bundle_info}
        record = supplied_record("", repository, f"Verified the catalog at commit {index['commit']} and "
                                 f"downloaded {len(file_manifest) - 1} catalog-linked files. The source bundle lists each SHA-256.",
                                 kind="external", url=index["url"])
        record.update(locator="pinned README and source bundle manifest", digest=sha(index["raw"]))
        result["evidence"] = [self._web_citation(scope, record, record["text"])]
        result["links"] = [{"title": "Open the pinned course catalog", "url": index["url"]}]
        return result

    def _study_followup(self, turn, stage):
        question = turn.continued_question or turn.question
        named = topic_names(question)
        visual = re.search(r"\b(?:generat\w*|creat\w*|draw|make|show)\b.*\b(?:infographics?|diagrams?)\b", question, re.I)
        all_topics = re.search(r"\b(?:each|all|every)\b.*\btopics?\b|\b(?:the|this) (?:reviewer|study guide)\b", question, re.I)
        experiment = ("Autoencoders" in named and re.search(r"\b(?:run|execute|train)\b.*\b(?:code|notebook|autoencoder|model)\b", question, re.I))
        if not (visual or experiment):
            return None
        with self.lock:
            study = self.open_studies.get(turn.conversation)
        if not study:
            if visual and not (named or all_topics):
                return None
            return Answers._empty("clarification", "Create the course reviewer in this conversation so I can use its topic list and verified source files.")
        try:
            bundle = study["bundle"]
            path = self.artifact(bundle["id"], bundle["name"])
            if visual:
                selected = [topic for topic in study["topics"] if all_topics or topic in named
                            or normalized(topic) in normalized(question)]
                if not selected:
                    return None
                stage("building_reviewer")
                raw = checked_read(path)
                if sha(raw) != bundle["sha256"]:
                    raise InputError("The reviewer source bundle changed.")
                with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                    files = json.loads(archive.read("sources.json"))["files"]
                artifact = self._store_artifact(
                    turn.scope, "Study diagrams.html", render_diagrams(selected, study["catalog"], files).encode(),
                    generated=True)
                result = Answers._empty("answered", f"I mapped {len(selected)} study topics to their verified course sources.")
                result["study_diagrams"] = selected
                record = supplied_record("", study["repository"], f"Verified course catalog at {study['commit']}. "
                                         f"Selected topics: {', '.join(selected)}.",
                                         kind="external", url=study["catalog"])
                citations = [self._web_citation(turn.scope, record, record["text"])]
            else:
                if not turn.scope.allow_python:
                    return Answers._empty("blocked", "Isolated Python execution is disabled for this request.")
                runtime = self.data.parent / "runtime"
                item, dataset, metrics = run_autoencoder(path, bundle["sha256"], study["commit"],
                                                         runtime / "study-python", runtime / "study-data" / "mnist",
                                                         turn.scope.allow_web, turn.scope.stop, stage)
                artifact = self._store_artifact(turn.scope, "Autoencoder results.html", render_experiment(item, dataset, metrics).encode(),
                                                generated=True)
                result = Answers._empty("answered",
                                        f"I ran the notebook’s autoencoder on the Pi CPU for {metrics['epochs']} epochs "
                                        f"with {metrics['train']} MNIST training images and {metrics['test']} held-out images. "
                                        f"Held-out mean squared error was {metrics['before']:.4f} before training "
                                        f"and {metrics['after']:.4f} afterward. The report shows {len(metrics['examples'])} reconstructions.")
                result["study_experiment"] = {**{k:v for k,v in metrics.items() if k != "examples"}, "reconstructions":len(metrics["examples"]),
                                              "notebook":item["url"], "notebook_sha256":item["sha256"], "dataset":dataset}
                source = supplied_record("", item["path"], "Executed notebook definitions Encoder, Decoder, and Autoencoder.",
                                         kind="external", url=item["url"])
                source["digest"] = item["sha256"]
                execution = supplied_record("", "Isolated CPU PyTorch run", result["answer"], kind="computed")
                citations = [self._web_citation(turn.scope, record, record["text"]) for record in (source, execution)]
        except Interrupted:
            raise
        except (InputError, OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile) as exc:
            return Answers._empty("blocked", f"I couldn’t complete that study follow-up. {response_error(exc)}")
        result["artifacts"] = [{**artifact, "preview_url": artifact["url"] + "?preview=1"}]
        result["evidence"] = citations
        return result

    def _latest_arxiv(self, turn, stage):
        question = turn.continued_question or turn.question
        if web_action(question) in {"open", "download", "summary"}:
            return None
        topic = arxiv_request(question)
        if topic is None:
            return None
        alias = re.sub(r"(?<!artificial )\bintelligence\b", "artificial intelligence", topic, flags=re.I)
        recent = bool(re.search(r"\b(?:recent|latest|newest)\b", question, re.I))
        return self._arxiv_papers_reply(turn, stage, topic, fallback_topics=(alias,) if alias != topic else (), recent=recent)

    def _arxiv_papers_reply(self, turn, stage, topic, *, fallback_topics=(), recent=False):
        if not turn.scope.allow_web:
            return Answers._empty("blocked", "Public web access is disabled for this arXiv request.")
        if not topic:
            return Answers._empty("clarification", "Which topic should I search on arXiv?")
        stage("searching_arxiv")
        def dated_papers(query):
            papers, checked_at = latest_papers(query)
            if recent:
                cutoff = (datetime.now(timezone.utc).date() - timedelta(days=365)).isoformat()
                papers = [paper for paper in papers if paper["date"] >= cutoff]
            return papers, checked_at
        try:
            papers, checked_at = dated_papers(topic)
            for candidate in fallback_topics:
                if papers or turn.scope.stop.is_set():
                    break
                papers, checked_at = dated_papers(candidate)
                if papers:
                    topic = candidate
        except (InputError, OSError, ValueError) as exc:
            return Answers._empty("blocked", f"I couldn’t check the latest arXiv entries. {response_error(exc)}")
        if not papers:
            period = " from the past year" if recent else ""
            return Answers._empty("unknown", f"The arXiv feed returned no verified matches{period} for {topic}.")
        labels = [f"{item['title']} ({item['date']})" for item in papers]
        label = "preprint" if len(papers) == 1 else "preprints"
        result = Answers._empty("answered", f"I found {len(papers)} recent arXiv {label} on {topic}, ordered by submission date. "
                                + ". ".join(labels) + ".")
        result["links"] = [{"title":label,"url":item["url"]} for item, label in zip(papers,labels)]
        turn.web_context = WebContext(tuple(WebSource(item["title"], item["url"], scholarly=True,
                                                      authors=tuple(item.get("authors", ()))) for item in papers))
        result["evidence"] = []
        for item in papers:
            heading = f"{item['title']} · submitted {item['date']}"
            record = supplied_record("", item["title"], heading + "\n" + item["abstract"], kind="external", url=item["url"])
            record.update(locator="arXiv metadata and available abstract", retrieved_at=checked_at)
            result["evidence"].append(self._web_citation(turn.scope, record, heading))
        result["arxiv_lookup"] = {"topic":topic,"checked_at":checked_at,"papers":[{"title":p["title"],"date":p["date"],"url":p["url"]} for p in papers]}
        return result

    @staticmethod
    def _archive_table_citation(scope, receipt, entry, table):
        start, first = table.rows[0]
        last = table.rows[-1][0]
        return VoicePi._observed_citation(scope, entry["name"], f"header and rows {start}–{last}",
                                          " | ".join(f"{name}={value}" for name, value in first.items()),
                                          entry["sha256"], member=entry["name"], url=receipt["url"])

    @staticmethod
    def _archive_paper_citation(scope, receipt, entry, part, quote):
        return VoicePi._observed_citation(scope, entry["name"], part.locator, quote, part.digest,
                                          member=entry["name"], url=receipt["url"])

    @staticmethod
    def _archive_table(receipt, directory, title):
        matching = match_member(receipt["extracted_files"], title, {".csv"})
        if len(matching) != 1:
            return None, None
        entry = matching[0]
        _, raw = verified_member(directory, entry)
        return entry, CsvData.read(raw)

    def _archive_results(self, turn, receipt, directory, entry, pages, significance):
        scope = turn.scope
        abstract = re.split(r"\b(?:index\s*terms|key\s*words|introduction)\b",
                            re.split(r"\babstract\b", pages[0].text, flags=re.I, maxsplit=1)[-1], flags=re.I, maxsplit=1)[0]
        sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z])", " ".join(abstract.split()))
        observations = [sentence for sentence in sentences if 45 <= len(sentence) <= 320
                        and re.search(r"\b(?:held-out|results show|achieves|informative|diagnostic analyses|maintenance decision cost)\b", sentence, re.I)]
        evidence = [self._archive_paper_citation(scope, receipt, entry, pages[0], sentence) for sentence in observations[:3]]
        if significance:
            tests, table = self._archive_table(receipt, directory, "significance tests")
            answer = "The paper evaluates predictive accuracy alongside the cost of maintenance decisions. " if any("maintenance" in s for s in observations) else ""
            if table and "p_value" in table.fields:
                observed = sum(number(row["p_value"]) is not None for _, row in table.rows)
                if observed:
                    answer += f"The significance table reports numeric p-values for {observed} of {len(table.rows)} comparisons. Use those comparisons and the study design to assess statistical support."
                else:
                    answer += f"The significance table lists {len(table.rows)} comparisons with blank p-values. Statistical significance is unverified."
                evidence.append(self._archive_table_citation(scope, receipt, tests, table))
            else:
                answer += "I couldn’t verify a statistical significance result in the saved files."
        else:
            answer = "The final paper reports: " + " ".join(observations[:3]) if observations else ""
            results, table = self._archive_table(receipt, directory, "all results")
            if table and (groups := table.groups("RMSE")):
                name, average, count = groups[0]
                answer += f" Across the CSV folds, the lowest mean RMSE was {average:.2f} for {' · '.join(name)}, based on {count} rows. The CSV averages cover a different evaluation scope from the paper’s held-out case."
                evidence.append(self._archive_table_citation(scope, receipt, results, table))
                calculation = supplied_record("", "VoicePi CSV calculation", f"Group by condition and model, average the RMSE column, then sort ascending. Lowest mean {average:.6g} across {count} rows for {' · '.join(name)}.", kind="computed")
                result = Answers._empty("answered", answer.strip())
                result["evidence"] = evidence + [self._web_citation(scope, calculation, calculation["text"])]
                return result
        result = Answers._empty("answered" if evidence else "unknown", answer.strip() or "I couldn’t verify a results summary from the saved paper.")
        result["evidence"] = evidence
        return result

    def _archive_literature(self, turn, stage, receipt, directory, entry, pages, byline, directions):
        first = pages[0]
        stage("reading_web")
        _, records = self._paper_literature_records(first, byline)
        if not records:
            return Answers._empty("unknown", "I checked the paper’s topic, but the literature index returned no verifiable matches.")
        if not directions:
            turn.web_context = self._literature_context(records)
            return self._related_paper_reply(turn.scope, records)
        summary = self._archive_results(turn, receipt, directory, entry, pages, False) if directions else None
        references = []
        for record in records:
            references.append(self._web_citation(turn.scope, record, record["text"].splitlines()[0]))
        links = [{"title": record["source"], "url": record["url"]} for record in records]
        if directions:
            local = [self._archive_research_record(receipt, entry, first)]
            for item in receipt["extracted_files"]:
                if turn.scope.stop.is_set():
                    raise Interrupted("Request was stopped")
                if item == entry or Path(item["name"]).suffix.lower() not in SUPPORTED or item["bytes"] > 2 * 1024**2:
                    continue
                try:
                    _, raw = verified_member(directory, item)
                    part = next(iter(extract(item["name"], raw, pdf_layout=False)), None)
                except (InputError, OSError, ValueError, RuntimeError, PyPdfError):
                    continue
                if part and part.kind != "visual":
                    local.append(self._archive_research_record(receipt, item, part))
            query = ("Propose three testable follow-up studies based on the saved project and the observed literature. "
                     "Use project data and external evidence with separate claims. Identify proposals as inferences, "
                     "state the comparison and outcome to measure, and report limitations of metadata-only sources.")
            try:
                draft = self.answers.answer(query, turn.scope, records=local + records, on_event=stage, deadline_seconds=42)
            except Interrupted:
                raise
            except BackendError:
                draft = Answers._empty("unknown", "")
            if (draft["status"] == "answered" and any(e.get("archive_member") for e in draft["evidence"])
                    and any(e.get("url", "").startswith("https://doi.org/") for e in draft["evidence"])):
                draft["links"] = links
                return draft
            _, table = self._archive_table(receipt, directory, "all results")
            significance = self._archive_results(turn, receipt, directory, entry, pages, True)
            proposals = []
            if table and "Heldout_Unit" in table.fields:
                groups = {row["Heldout_Unit"] for _, row in table.rows if row["Heldout_Unit"]}
                if groups:
                    proposals.append(f"The CSV covers {len(groups)} held-out units. Test whether the model ranking holds on additional independent units.")
                if "RMSE" in table.fields:
                    proposals.append("Estimate uncertainty in paired RMSE differences using matched held-out units.")
            if table and "Cost" in table.fields:
                proposals.append("Vary the decision thresholds and cost weights, then check whether the model with the lowest cost changes.")
            if proposals:
                answer = "Proposed follow-up experiments. " + " ".join(proposals)
                answer += " Use the related publications below to choose comparison methods. The links are bibliographic matches."
            else:
                answer = "Use the related publications below to identify comparison methods. I couldn’t verify task-specific research proposals from the material available."
            result = Answers._empty("answered", answer)
            result["evidence"] = list({item["evidence_id"]: item for item in
                                       summary["evidence"] + significance["evidence"] + references}.values())
        result["links"] = links
        return result

    @staticmethod
    def _paper_title(first, byline):
        front = re.split(r"\babstract\b", first.text, maxsplit=1, flags=re.I)[0]
        opening = (front.split(byline, 1)[0].strip() or front) if byline else front
        return " ".join(opening[:270].split())[:190]

    def _paper_literature_records(self, first, byline, *, recent=False):
        title = self._paper_title(first, byline)
        arguments = {"recent": True} if recent else {}
        return title, literature(title.split(":", 1)[0], title, **arguments)

    def _related_paper_reply(self, scope, records):
        names = [record["text"].splitlines()[0] for record in records[:3]]
        intro = ("I found a related paper in the literature index. " if len(names) == 1
                 else "I found these related papers in the literature index. ")
        result = Answers._empty("answered", intro + ". ".join(names) + ".")
        result["evidence"] = [self._web_citation(scope, record, record["text"].splitlines()[0]) for record in records]
        result["links"] = [{"title": record["source"], "url": record["url"]} for record in records]
        return result

    @staticmethod
    def _archive_research_record(receipt, item, part):
        record = supplied_record("", item["name"], part.text[:3400], url=receipt["url"])
        return {**record, "locator": part.locator, "archive_member": item["name"], "digest": part.digest}

    def _uploaded_diagram(self, turn, stage):
        scope, question = turn.scope, turn.question
        if not scope.collection or WEB.search(question) or requests_gmail(question) or mail.HTTPS_LINK.search(question):
            return None
        explicit = re.search(r"\b(?:mermaid|diagram|flowchart)\b", question, re.I)
        overview = re.search(r"\b(?:explain|describe|summari[sz]e|walk me through|how does (?:it|this) work)\b", question, re.I)
        if not (explicit or overview):
            return None
        sources = {part["source"] for part in self.library.sources(scope.collection)}
        diagrams = {name for name in sources if Path(name).suffix.lower() in MERMAID}
        markdown = sorted(name for name in sources if Path(name).suffix.lower() in {".md", ".markdown"})
        if markdown:
            diagrams.update(part["source"] for part in self.library.opening(scope.collection, 16, markdown)
                            if re.search(r"(?im)^[ \t]*(?:`{3,}|~{3,})[ \t]*mermaid\b", part["text"]))
        if not diagrams or (not explicit and diagrams != sources):
            return None
        stage("reading_document")
        records = self.library.opening(scope.collection, 14, sorted(diagrams))
        return self.answers.answer(
            question + "\nRead the supplied Mermaid source as a diagram. Explain the nodes and the direction "
            "and meaning of relevant connections or messages in plain language. Cite short exact source lines "
            "that show those connections. Distinguish separate diagrams when present.",
            scope, records=[{**part, "collection": scope.collection} for part in records], on_event=stage,
        )

    def _selected_raster(self, turn, stage):
        scope, question = turn.scope, turn.question
        if not scope.collection or WEB.search(question) or requests_gmail(question) or mail.HTTPS_LINK.search(question):
            return None
        parts = self.library.opening(scope.collection, 2)
        if len(parts) != 1 or parts[0]["locator"] not in {"original image", "image OCR"}:
            return None
        source = parts[0]["source"]
        stage("reading_document")
        try:
            records = self._inspect_visual(scope, scope.collection, source, 1, question, retry=True)
        except (InputError, BackendError) as exc:
            if isinstance(exc, Interrupted):
                raise
            if parts[0]["locator"] == "image OCR":
                return None
            records = []
        if not records:
            raw = self._selected_source_bytes(scope.collection, source)
            labels = raster_labels(raw)
            if scope.stop.is_set():
                raise Interrupted("Request was stopped")
            if not labels:
                return Answers._empty("unknown", f"I couldn’t verify readable details in {source}.")
            records = [{**supplied_record("", source, body[:2200]), "locator": "Image OCR · " + region,
                        "digest": sha(raw), "collection": scope.collection} for region, body in labels]
            try:
                result = self.answers.answer(question + "\nDescribe the components supported by these OCR labels. "
                                             "OCR text alone cannot establish an arrow's direction.",
                                             scope, records=records, on_event=stage, deadline_seconds=44)
                if result["status"] == "answered":
                    return result
            except Interrupted:
                raise
            except BackendError:
                pass
            result = Answers._empty("local", "I recovered these labels from the diagram. Arrow directions still need visual verification.\n\n"
                                    + "\n\n".join(f"{part['locator']}\n{part['text'][:330]}" for part in records[:5]))
            result["evidence"] = [self._observed_citation(scope, source, part["locator"], part["text"], part["digest"])
                                  for part in records[:5]]
            return result
        try:
            result = self.answers.answer(
                question + "\nExplain the visible flow in a few readable paragraphs, grouping related "
                "components by their apparent role. Paraphrase the observations instead of copying runs of "
                "labels. Leave out ambiguous names, versions and cropped text. Cite short literal phrases "
                "from the inspection observations and avoid inferring connections that were not observed.",
                scope, records=records, on_event=stage,
            )
            if result["status"] == "answered":
                return result
        except Interrupted:
            raise
        except BackendError:
            pass
        result = Answers._empty("local", "Here are the observations I recovered from the diagram’s image.\n\n"
                                + "\n\n".join(part["text"][:900] for part in records[:5]))
        result["evidence"] = [self._observed_citation(scope, source, part["locator"], part["text"], part["digest"])
                              for part in records[:5]]
        return result

    def _selected_pdf_pages(self, scope):
        if not scope.collection or scope.reference_only:
            return []
        sources = self.library.sources(scope.collection)
        if len({part["source"] for part in sources}) != 1:
            return []
        if not sources[0]["source"].casefold().endswith(".pdf") or sum(part["passages"] for part in sources) > 8:
            return []
        source = sources[0]["source"]
        raw = self._selected_source_bytes(scope.collection, source)
        digest = sha(raw)
        # Re-read the original so existing attachments also benefit from improved PDF extraction.
        recovered = dict(pdf_parts(raw, layout=False, max_pages=8, ocr=False))
        records = []
        for part in self.library.opening(scope.collection, 8, characters=7500):
            if part["digest"] != digest:
                raise InputError("The selected PDF changed. Attach it again to refresh the index.")
            page_text = recovered.get(part["locator"], "").strip()
            if len(page_text) < 65 and part["kind"] == "document":
                page_text = part["text"]
            if page_text:
                records.append({**part, "text": page_text[:7500], "kind": "document", "collection": scope.collection})
        return records

    def _source_names(self, scope, *, suffix=""):
        path = scope.local_source
        if not path:
            names = [item["source"] for item in self.library.sources(scope.collection)]
        elif path.resolve() != path:
            raise InputError("The local source has moved outside its original path.")
        elif path.is_dir():
            names = []
            inspected = 0
            for location, folders, files in os.walk(path, followlinks=False):
                if scope.stop.is_set():
                    raise Interrupted("Request was stopped")
                folder = Path(location)
                folders[:] = sorted(name for name in folders if not name.startswith(".") and not (folder / name).is_symlink())
                for name in sorted(files):
                    member = folder / name
                    if not (name.startswith(".") or member.is_symlink() or local_private_file(name)):
                        names.append(member.relative_to(path).as_posix())
                inspected += len(files) + len(folders) + 1
                if inspected >= 4000:
                    break
        else:
            with zipfile.ZipFile(path) as archive:
                members = archive_members(archive, max_member=MAX_FULL_ARCHIVE, max_expanded=MAX_FULL_EXPANDED)
                names = [f"{path.name}/{member.filename}" for member in members if not local_private_file(Path(member.filename).name)]
        return [name for name in names if name.casefold().endswith(suffix)]

    def _source_content(self, scope, source):
        path = scope.local_source
        if not path:
            return self._selected_source_bytes(scope.collection, source)
        if path.resolve() != path or local_private_file(Path(source).name):
            raise InputError("The local source is unavailable at its original path.")
        if path.is_dir():
            member = path / source
            if member.resolve() != member or not member.is_relative_to(path):
                raise InputError("The file is outside the requested folder.")
            return checked_read(member, 12 * 1024**2)
        raw, _ = source_bytes(path, path.name, source)
        return raw

    def _branch_location_reply(self, turn, stage):
        scope, question = turn.scope, turn.continued_question or turn.question
        request = retail_expansion.BRANCH_LOCATION_QUERY.fullmatch(question.strip())
        if not request or not (scope.collection or scope.local_source) or WEB.search(question) or public_lookup.FRESH.search(question):
            return None
        stage("reading_document")
        matches = []
        for source in self._source_names(scope, suffix=".docx"):
            try:
                directory = retail_expansion.network(source, self._source_content(scope, source), scope.stop)
            except (InputError, OSError, ValueError, zipfile.BadZipFile):
                continue
            if area := retail_expansion.branches_in(directory, request["place"], request["retailer"] or ""):
                matches.append((directory, area))
        if not matches:
            return None
        if len(matches) != 1:
            return Answers._empty("clarification", "More than one directory covers that area. Which retailer’s branches should I use?")
        directory, (place, branches) = matches[0]
        label = "fictional branch directory" if directory["fictional"] else "branch directory"
        unit = "branch" if len(branches) == 1 else "branches"
        result = Answers._empty("answered", f"The {label} lists {len(branches)} {unit} in {place}.")
        quotes = [row["locator"] for row in branches]
        record = supplied_record(scope.collection, directory["source"], "\n".join(quotes))
        record.update(locator="Detailed Branch Profiles", digest=directory["sha256"])
        citation = self._web_citation(scope, record, quotes[0])
        citation["quotes"] = quotes[:4]
        result["evidence"] = [citation]
        if request["action"].lower() not in {"how many", "count"}:
            result["table"] = {"columns": ["Branch", "Store code", "City", "Region"], "total": len(branches),
                               "rows": [[row["name"], row["code"], row.get("city", ""), row["region"]] for row in branches]}
        return result

    def _store_sales_reply(self, turn, stage):
        scope, question = turn.scope, turn.continued_question or turn.question
        request = retail.EARNINGS_QUERY.fullmatch(question.strip())
        if not request or not (scope.collection or scope.local_source):
            return None
        stage("reading_document")
        gross_profit = (request["metric"] or "").casefold() == "gross profit"
        needed = {"sold_30d", "price", "cost"} if gross_profit else {"sold_30d", "price"}
        stores = []
        for source in self._source_names(scope, suffix=".xlsx"):
            try:
                book, rows = retail.inventory(source, self._source_content(scope, source), scope.stop, operations=True)
            except (InputError, OSError, ValueError, zipfile.BadZipFile):
                continue
            if not book["store"] or not needed <= {column["field"] for column in book["schema"]}:
                continue
            amount, missing = retail.sales_estimate(rows, gross_profit=gross_profit)
            if missing < len(rows):
                stores.append((amount, missing, book, rows))
        if len(stores) < 2:
            return None
        codes = {book["store"]["code"] for _, _, book, _ in stores}
        dates = {book["date"] for _, _, book, _ in stores}
        if len(codes) != len(stores) or len(dates) != 1 or not next(iter(dates)):
            return Answers._empty("clarification", "Which store reports should I compare? A fair comparison needs one report per store for the same period.")
        stores.sort(key=lambda entry: entry[0], reverse=True)
        best, _, leader, _ = stores[0]
        metric = "gross profit" if gross_profit else "sales revenue"
        formula = "units sold × (selling price minus unit cost)" if gross_profit else "units sold × listed selling price"
        if stores[1][0] == best:
            message = f"The highest estimated 30-day {metric} is tied at ₱{best:,.2f}."
        else:
            message = f"{leader['retailer']} has the highest estimated 30-day {metric} among rows with figures, at ₱{best:,.2f}."
        message += f" I used {formula} for the workbook stores as of {leader['date']}."
        if any(missing for _, missing, _, _ in stores):
            message += " Missing inputs leave the store totals incomplete."
        if gross_profit is False:
            message += " Net earnings require actual sales and expense records."
        result = Answers._empty("answered", message)
        evidence, table = [], []
        for amount, missing, book, rows in stores:
            store = book["store"]
            sheet, code = book["sheet"], store["code"]
            columns = ", ".join(f"{column['header']} ({column['column']})"
                                for column in book["schema"] if column["field"] in needed)
            location = f"{store['locator']} · {sheet} rows {rows[0]['row']}–{rows[-1]['row']}"
            detail = f"{code}. Subtotal ₱{amount:,.2f} from {columns}. Rows with missing inputs: {missing}."
            record = supplied_record(scope.collection, book["source"], detail, kind="computed")
            record.update(locator=location, digest=book["sha256"])
            evidence.append(self._web_citation(scope, record, detail))
            table.append([book["retailer"], code, f"₱{amount:,.2f}", missing])
        result.update(evidence=evidence, table={"columns": ["Workbook store", "Store code", f"Estimated {metric}", "Rows missing inputs"],
                                                "rows": table, "total": len(table)})
        return result

    def _purchase_order_reply(self, turn, stage):
        scope, question = turn.scope, turn.continued_question or turn.question
        if not (scope.collection or scope.local_source) or WEB.search(question):
            return None
        order_ids = set(PURCHASE_ORDER.findall(question))
        if (len(order_ids) != 1 or not re.match(r"^(?:please\s+)?(?:which|who|what|when|how many|show|list)\b", question, re.I)
                or re.search(r"\b(?:compare|create|change|update|publish|download)\b", question, re.I)):
            return None
        stage("reading_document")
        matches = []
        for source in self._source_names(scope, suffix=".xlsx"):
            try:
                raw = self._source_content(scope, source)
                found = purchase_order(raw, next(iter(order_ids)), scope.stop)
            except (InputError, OSError, ValueError, zipfile.BadZipFile):
                continue
            if scope.stop.is_set():
                raise Interrupted("Purchase-order lookup stopped")
            for sheet, lines in found.get("sheets", {}).items():
                matches.append((source, sha(raw), sheet, lines, found["suppliers"]))
        if not matches:
            return None
        if len(matches) != 1:
            return Answers._empty("clarification", "That order number appears in multiple tables. Which vendor or workbook should I use?")
        source, digest, sheet, lines, suppliers = matches[0]
        evidence, rows, seen_suppliers = [], [], set()

        def cite(locator, cells):
            quotes = [f"{cell.ref}={cell.value}" for cell in cells]
            record = supplied_record(scope.collection, source, "\n".join(quotes))
            record.update(locator=locator, digest=digest)
            citation = self._web_citation(scope, record, quotes[0])
            citation["quotes"] = quotes
            evidence.append(citation)

        def value(row, field):
            cell = row.get(field)
            return cell.value.strip() if cell else ""

        for number, line in lines:
            cite(f"{sheet} row {number}", list(line.values()))
            supplier_id = value(line, "supplier")
            supplier = value(line, "supplier_name")
            if not supplier and supplier_id and (master := suppliers.get("".join(heading(supplier_id).split()))):
                supplier_sheet, id_cell, name_cell = master
                supplier = name_cell.value
                if (supplier_sheet, id_cell.ref) not in seen_suppliers:
                    cite(f"{supplier_sheet}!{id_cell.ref}:{name_cell.ref}", (id_cell, name_cell))
                    seen_suppliers.add((supplier_sheet, id_cell.ref))
            rows.append([value(line, "product") or value(line, "sku"), value(line, "sku"),
                         value(line, "quantity"), supplier or supplier_id, value(line, "status"), value(line, "received")])

        order = value(lines[0][1], "order")
        names = ", ".join(dict.fromkeys(row[3] for row in rows if row[3]))
        if len(rows) == 1 and rows[0][0]:
            product, sku, quantity, _, status, received = rows[0]
            detail = f"{quantity} units of {product}" if quantity else product
            answer = f"{order} covered {detail}" + (f" (SKU {sku})." if sku and sku != product else ".")
            if status:
                answer += f" The delivery row shows {status.lower()}." if not received else f" The delivery row shows {status.lower()} on {received}."
        else:
            answer = f"The table shows {len(rows)} order lines for {order}."
        answer += f" The supplier listed is {names}." if names else " The order lacks a verifiable supplier."
        result = Answers._empty("answered", answer)
        result.update(evidence=evidence[:12], table={"columns": ["Item", "SKU", "Quantity ordered", "Supplier", "Status", "Actual delivery"],
                                                   "rows": rows, "total": len(rows)})
        return result

    def _selected_fact_reply(self, turn, stage):
        scope, question = turn.scope, turn.continued_question or turn.question
        if (not scope.collection or WEB.search(question) or public_lookup.FRESH.search(question)
                or not re.match(r"^(?:please\s+)?(?:who|what|where|when|which|how (?:many|much))\b", question, re.I)
                or re.search(r"\b(?:compare|explain|infer|generate|build|summari[sz]e|download)\b", question, re.I)):
            return None
        question = re.sub(r"(?<=[.!?])\s+(?:please\s+)?(?:cite|include (?:a|the) (?:citation|source|page|location))"
                          r"\b[^.!?]*[.!?]*$", "", question, flags=re.I)
        if question.count("?") > 1:
            return None
        if not (bm25_identifier(question) or local_source.DEFINITION_QUERY.search(question)
                or re.search(r"\b(?:who|prerequisites?)\b", question, re.I)):
            return None
        stage("retrieving_bm25")
        claims, evidence = [], {}
        for fact in local_source.fact_queries(question):
            records = self.library.bm25(scope.collection, fact, limit=12)
            matches = {}
            for record in records:
                workbook = local_source.workbook_value([record], fact)
                match = (workbook or local_source.labelled_record_value([record], fact)
                         or local_source.definition_value([record], fact)
                         or local_source.pdf_fact([record], fact))
                if not match:
                    continue
                record, detail, quotes = match
                if workbook:
                    cell = quotes[-1].split("=", 1)[0]
                    sheet = record["locator"].rsplit(" rows ", 1)[0]
                    record = {**record, "locator": f"{sheet}!{cell}"}
                matches.setdefault((record["source"], detail), (record, quotes))
            if len(matches) != 1:
                return None
            (_, detail), (record, quotes) = next(iter(matches.items()))
            citation = self._web_citation(scope, {**record, "collection": scope.collection}, quotes[0])
            key = citation["evidence_id"]
            citation["quotes"] = list(dict.fromkeys([*evidence.get(key, {}).get("quotes", ()), *quotes]))
            evidence[key] = citation
            claims.append({"text": detail, "role": "document", "sources": [key]})
        result = Answers._empty("answered", " ".join(claim["text"] for claim in claims))
        result.update(claims=claims, evidence=list(evidence.values()))
        return result

    def _local_bm25_reply(self, turn, stage):
        scope, question = turn.scope, turn.question
        if not scope.local_source or not re.search(r"\bBM25\b", question, re.I):
            return None
        queries = local_source.bm25_queries(question)
        if not 1 <= len(queries) <= 12 or len({name.casefold() for name, _ in queries}) != len(queries):
            return Answers._empty("clarification", "Give me one question per source on a separate line, using filename :: question.")

        names = self._source_names(scope)
        records_by_file = {}
        stage("retrieving_bm25")
        for filename, query in queries:
            if scope.stop.is_set():
                raise Interrupted("Request was stopped")
            candidates = [name for name in names if filename.casefold() in {name.casefold(), Path(name).name.casefold()}]
            if len(candidates) != 1:
                continue
            name = candidates[0]
            try:
                raw = self._source_content(scope, name)
                collection = "ref-" + sha((str(scope.local_source) + "\0" + name + "\0" + sha(raw)).encode())[:28]
                library = self.references.library
                try:
                    library.require(collection, "reference")
                except InputError:
                    library.replace(collection, extract(name, raw, pdf_layout=False), scope="reference")
                records_by_file[filename] = library.bm25(collection, query, limit=3)
            except (InputError, OSError, ValueError, PyPdfError, zipfile.BadZipFile):
                continue

        vetted = []
        evidence = {}
        missing = {}
        for filename, query in queries:
            records = records_by_file.get(filename, [])
            for fact in local_source.fact_queries(query):
                workbook = local_source.workbook_value(records, fact)
                resolved = (workbook or local_source.labelled_record_value(records, fact) or
                            local_source.definition_value(records, fact) or local_source.pdf_fact(records, fact))
                if not resolved:
                    missing.setdefault(filename, []).append(fact)
                    continue
                record, answer, quotes = resolved
                if workbook:
                    address = quotes[-1].split("=", 1)[0]
                    sheet = record["locator"].rsplit(" rows ", 1)[0]
                    record = {**record, "locator": f"{sheet}!{address}"}
                citation = self._web_citation(scope, record, quotes[0])
                key = citation["evidence_id"]
                if key in evidence:
                    quotes = list(dict.fromkeys([*evidence[key]["quotes"], *quotes]))
                citation["quotes"] = quotes
                evidence[key] = citation
                vetted.append((filename, {"text": answer, "role": "document", "sources": [key]}))
        single = {filename: facts[0] for filename, facts in missing.items() if len(facts) == 1}
        records = [record for filename in single for record in records_by_file.get(filename, [])]
        response = None
        if records:
            questions = "\n".join(f"{filename} :: {query}" for filename, query in single.items())
            try:
                response = self.answers.answer(
                    "Use only the BM25 results from the named file for each question below. Write one independent claim per "
                    "file and include exact supporting quotes. Where the question names a stock or branch identifier, quote that "
                    "identifier together with the requested value. For Excel, preserve the recorded value and relevant cell address.\n" + questions,
                    scope, records=records, on_event=stage, deadline_seconds=22,
                )
            except Interrupted:
                raise
            except (BackendError, InvalidModelOutput):
                pass
        if response:
            by_id = {item["evidence_id"]: item for item in response["evidence"]}
            evidence.update(by_id)
            supported = set()
            for claim in response["claims"]:
                if re.search(r"\b(?:not (?:present|found|available|provided|specified|shown|listed)|"
                             r"(?:cannot|couldn['’]t|unable to) (?:find|verify|determine)|no (?:matching |verifiable )?evidence)\b",
                             claim["text"], re.I):
                    continue
                used = {by_id[key]["source"] for key in claim["sources"] if key in by_id}
                if len(used) != 1:
                    continue
                source = next(iter(used))
                for filename in single:
                    if source not in {record["source"] for record in records_by_file.get(filename, [])}:
                        continue
                    identifier = bm25_identifier(single[filename])
                    quotes = [quote for key in claim["sources"] if key in by_id for quote in by_id[key].get("quotes", [])]
                    if identifier and not any(identifier.casefold() in quote.casefold() for quote in quotes):
                        continue
                    vetted.append((filename, claim))
                    supported.add(filename)
                    break
            missing = {name: query for name, query in missing.items() if name not in supported}

        rows = []
        validated_ids = set()
        for filename, _ in queries:
            claims = [claim for name, claim in vetted if name == filename]
            ids = {key for claim in claims for key in claim["sources"] if key in evidence}
            validated_ids.update(ids)
            pages = ", ".join(sorted({evidence[key]["locator"] for key in ids}))
            text = " ".join(claim["text"] for claim in claims)
            if text and filename in missing:
                text += " Part of this request is still unverified."
            rows.append([filename, text or "I couldn't verify this detail.", pages])
        verified = len(queries) - len(missing)
        result = Answers._empty("answered" if verified else "unknown", f"SQLite FTS5 BM25 verified {verified} of {len(queries)} file answers.")
        result["table"] = {"columns": ["File", "Verified detail", "Location"], "rows": rows, "total": len(rows)}
        result["evidence"] = [item for key, item in evidence.items() if key in validated_ids]
        result["claims"] = [claim for _, claim in vetted]
        result["retrieval"] = {"method": "fts5_bm25", "semantic": False, "verified": verified,
                               "queries": [{"file": name, "locations": [record["locator"] for record in records_by_file.get(name, [])]}
                                           for name, _ in queries]}
        return result

    def _answer_local_contents(self, turn, stage):
        scope, question = turn.scope, turn.question
        if requests_gmail(question) or not scope.local_source:
            return None
        names = [name for name in self._source_names(scope) if Path(name).suffix.casefold() in SUPPORTED - {".zip"}]
        terms = set(tokens(question)) - STOP
        rank = lambda name: len(terms & set(tokens(re.sub(r"[_-]", " ", Path(name).stem))))
        names.sort(key=rank, reverse=True)
        if names and rank(names[0]) >= 2:
            names = [name for name in names if rank(name) > 0]
        records = []
        stage("reading_document")
        for name in names[:6]:
            if scope.stop.is_set():
                raise Interrupted("Request was stopped")
            try:
                parts = extract(name, self._source_content(scope, name), pdf_layout=False)
            except (InputError, OSError, ValueError, PyPdfError, zipfile.BadZipFile):
                continue
            usable = [part for part in parts if part.text.strip()]
            usable.sort(key=lambda part: len(terms & set(tokens(part.text))), reverse=True)
            records.extend({**supplied_record("", part.source, focused_text(part.text, question, 4000)),
                            "digest": part.digest, "locator": part.locator} for part in usable[:4])
        if not records:
            return None
        answer = self.answers.answer(question, scope, records=records, on_event=stage, deadline_seconds=48)
        return answer if answer["status"] != "unknown" or public_lookup.PRIVATE.search(question) else None

    def _selected_source_bytes(self, collection, source):
        directory = self.uploads / collection
        manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
        raw, _ = source_bytes(directory / "input", manifest["name"], source)
        return raw

    def _retail_operations_dashboard(self, turn, stage):
        scope = turn.scope
        if not (scope.collection or scope.local_source):
            return Answers._empty("clarification", "Give me the Pi folder name or select the branch directory and both inventory workbooks in Sources.")
        stage("reading_inventory")
        try:
            names = self._source_names(scope)
            directory = retail_expansion.branch_source(names)
            sources = retail.select_sources(names, turn.question)
            if not directory or len(sources) != 2:
                return Answers._empty("clarification", "Which branch directory and two inventory workbooks should I use? Give me their filenames.")
            report = retail_operations.build(directory, self._source_content(scope, directory), sources,
                                             [self._source_content(scope, source) for source in sources], scope.stop)
        except Interrupted:
            raise
        except (InputError, OSError, ValueError, zipfile.BadZipFile) as exc:
            return Answers._empty("blocked", response_error(exc))
        if scope.stop.is_set():
            raise Interrupted("Replenishment analysis stopped")
        stage("building_dashboard")
        message = retail_operations.summary(report)
        artifact = self._store_artifact(scope, retail_operations.REPORT_FILE, json.dumps(report, ensure_ascii=False).encode(), generated=True)
        records = [supplied_record("", directory, f"{len(report['directory']['profiles'])} branch profiles were read from their numbered directory entries.")]
        for book in report["workbooks"]:
            findings = book["stats"]
            record = supplied_record("", book["source"], f"{findings['below']} of {findings['covered']} assessed rows are below their recorded reorder point.")
            record["locator"] = book["sheet"]
            records.append(record)
        result = Answers._empty("local", message)
        result.update(artifacts=[artifact], evidence=scope.add(records), speech_text=message,
                      retail_dashboard={"url": "/retail/" + artifact["id"], "id": artifact["id"], "kind": "operations"})
        return result

    def _retail_workflow(self, turn, stage, history):
        if retail_operations.requested(turn.question):
            return self._retail_operations_dashboard(turn, stage)
        prior = next((item["retail_dashboard"] for item in reversed(history)
                      if item.get("collection") == turn.scope.collection and item.get("retail_dashboard")
                      and item["retail_dashboard"].get("kind") in {"inventory", "expansion"}), None)
        expansion = retail_expansion.requested(turn.question, has_inventory=bool(prior))
        if expansion or retail.requested(turn.question):
            return self._retail_dashboard(turn, stage, expansion=expansion, prior=prior)
        return None

    def _retail_dashboard(self, turn, stage, *, expansion=False, prior=None):
        scope = turn.scope
        if not (scope.collection or scope.local_source):
            return Answers._empty("clarification", "Attach the branch directory and inventory workbooks." if expansion else
                                  "Attach or select the two inventory workbooks.")
        stage("reading_inventory")
        try:
            available = self._source_names(scope)
            sources = retail.select_sources(available, turn.question)
            if len(sources) != 2:
                return Answers._empty("clarification", "Which two Excel inventory workbooks should I compare? Give their filenames.")
            directory = retail_expansion.branch_source(available) if expansion else None
            if expansion and not directory:
                return Answers._empty("clarification", "Which Word document contains the branch directory? Give its filename or select it in Sources.")
            inputs = [self._source_content(scope, source) for source in sources]
            report = self._retail_previous(prior, sources, inputs) if expansion and prior and not re.search(
                r"\b(?:fresh|recompute|from scratch)\b", turn.question, re.I) else None
            reused = report is not None
            if report is None:
                workbooks = [retail.inventory(source, raw, scope.stop) for source, raw in zip(sources, inputs)]
                stage("matching_inventory")
                pairs, unmatched = retail.compare(workbooks)
                report = {"type": "retail_inventory", "workbooks": [book for book, _ in workbooks], "pairs": pairs,
                          "unmatched": unmatched, "market": {}}
            report["checks"] = retail.check_pairs(report["pairs"], report["workbooks"], inputs)
            if directory:
                stage("reading_branch_directory")
                report["expansion"] = retail_expansion.network(directory, self._source_content(scope, directory), scope.stop)
                report["expansion"]["reused_comparison"] = reused
                report["expansion"]["initial_scenario"] = retail_expansion.initial_scenario(turn.question)
        except (InputError, OSError, zipfile.BadZipFile) as exc:
            return Answers._empty("blocked", response_error(exc))
        report["allow_web"] = scope.allow_web
        report["input_collection"] = scope.collection
        pairs, unmatched = report["pairs"], report["unmatched"]
        if scope.allow_web and (pairs or expansion):
            stage("checking_market_prices")
            retail.refresh(report, scope.stop)
            if expansion:
                stage("checking_operating_costs")
                retail_expansion.refresh_costs(report, scope.stop)
        elif reused and not scope.allow_web:
            report["market"] = {}
        stage("building_dashboard")
        stats = retail.findings(report)
        report["findings"] = stats
        filename = retail_expansion.REPORT_FILE if expansion else retail.REPORT_FILE
        artifact = self._store_artifact(scope, filename, json.dumps(report, ensure_ascii=False).encode(), generated=True)
        url = "/retail/" + artifact["id"]
        inputs = " and ".join(f"{book['count']:,} product rows from {book['retailer']}" for book in report["workbooks"])
        message = f"I read {inputs} and found {len(pairs):,} unique workbook matches. {len(unmatched):,} rows are unmatched or uncertain."
        if any(book["simulated"] for book in report["workbooks"]):
            message += " The workbook inventories are simulated."
        if largest := stats["largest"]:
            message += (f" The largest absolute workbook price gap was {largest['a']['name']}, "
                        f"at {abs(largest['delta']) / 100:,.2f} pesos per recorded pack.")
        if category := stats["category"]:
            message += f" {category[0]} had the largest average absolute gap, {category[1]:,.2f} pesos across {category[2]} pairs."
        if scope.allow_web:
            message += (f" ShopMetro provided {stats['exact']} exact-specification prices and {stats['approximate']} approximate references."
                        f" {len(pairs) - stats['exact']:,} workbook matches lack a verified exact public price.")
            if stats["market_counts"]:
                counts = stats["market_counts"]
                message += f" Among workbook prices with an exact reference, {counts.get('above', 0)} were above and {counts.get('below', 0)} were below it."
        else:
            message += " Web access was off for this request. The dashboard shows the workbook comparison."
        if report["checks"]:
            message += f" I checked {len(report['checks'])} paired products against their source price and stock cells."
        records = [supplied_record("", book["source"], f"{book['sheet']} contains {book['count']} product records.")
                   for book in report["workbooks"]]
        for record, book in zip(records, report["workbooks"]):
            record["locator"] = book["sheet"]
        if directory:
            message, branch_record = self._retail_expansion_summary(report, message, reused)
            assumptions = report["expansion"]["initial_scenario"]
            if "payroll" in assumptions:
                message += (f" The requested starting scenario gives monthly payroll of ₱{assumptions['payroll']:,} "
                            f"from {assumptions['stores']} stores, {assumptions['staff']} staff per store, "
                            f"₱{assumptions['wage']:,} per staff day, and {assumptions['payd']} paid days.")
            records.append(branch_record)
            for offer in report.get("operating_costs", {}).get("offers", {}).values():
                if offer["status"] == "Verified":
                    records.append(supplied_record("", offer["source"],
                                                   f"{offer['label']}. {offer['value']} {offer['unit']}. {offer['period']}. {offer['scope']}",
                                                   kind="external", url=offer["url"]))
        result = Answers._empty("local", message)
        evidence = scope.add(records)
        result.update(artifacts=[artifact], evidence=evidence, cited=[record["evidence_id"] for record in evidence],
                      speech_text=message.replace("ShopMetro", "Shop Metro"),
                      retail_dashboard={"url": url, "id": artifact["id"], "kind": "expansion" if expansion else "inventory",
                                        "matched": len(pairs), "unmatched": len(unmatched),
                                        "exact_quotes": stats["exact"], "approximate_quotes": stats["approximate"]})
        return result

    def _retail_previous(self, prior, sources, inputs):
        try:
            filename = retail_expansion.REPORT_FILE if prior.get("kind") == "expansion" else retail.REPORT_FILE
            report = json.loads(checked_read(self.artifact(prior["id"], filename)))
        except (InputError, OSError, ValueError, KeyError):
            return None
        fingerprints = [(book["source"], book["sha256"]) for book in report["workbooks"]]
        if fingerprints != [(source, sha(raw)) for source, raw in zip(sources, inputs)]:
            return None
        return {key: report[key] for key in ("type", "workbooks", "pairs", "unmatched", "market")}

    @staticmethod
    def _retail_expansion_summary(report, inventory, reused):
        network = report["expansion"]
        profiles = network["profiles"]
        islands = Counter(row["island"] for row in profiles)
        region_counts = Counter(row["region"] for row in profiles)
        remaining = [item for item in report["unmatched"] if item["status"] == "Unmatched"]
        opportunities = Counter(item["product"].get("category", "Uncategorized") for item in remaining)
        island_text = ", ".join(f"{name} {count}" for name, count in islands.most_common())
        biggest_region, region_count = region_counts.most_common(1)[0]
        hours = sum(row["hours"] == 24 for row in profiles)
        centers = len({row["distribution_center"] for row in profiles if row.get("distribution_center")})
        message = (f"I built an expansion dashboard using {len(profiles)} {'fictional ' if network['fictional'] else ''}branch profiles. "
                   f"The directory lists {island_text}, with {hours} stores open 24 hours and {centers} assigned distribution centres. "
                   f"{biggest_region} has the most profiles in the directory ({region_count}). ")
        if reused:
            message += "I reused the prior inventory comparison after verifying both workbook fingerprints. "
        if opportunities:
            name, count = opportunities.most_common(1)[0]
            message += f"{name} has {count} unmatched inventory rows, a starting point for checking assortment differences. "
        message += "The dashboard shows store formats, staffing, operating hours and centre assignments. Its scenario costs use editable assumptions. "
        message += inventory
        evidence = supplied_record("", network["source"], f"{len(profiles)} detailed profiles. {island_text}. {hours} operate around the clock. "
                                                            f"{centers} distribution centres appear in the assignments.")
        evidence["locator"] = "Detailed Branch Profiles"
        return message, evidence

    def _compound_document_records(self, scope, question, records):
        if (not scope.collection or scope.reference_only or
                re.search(r"\b(?:download|export|create|generate|publish|commit|upload|execute|run)\b", question, re.I)):
            return records
        clauses = re.split(
            r"\n{2,}|(?<=[.!?])\s+(?=(?:(?:then|next|finally|after that)\b[, ]*|"
            r"(?:what|which|how|why|when|where|explain|summari[sz]e|describe|compare|list|trace)\b))",
            question, flags=re.I,
        )
        parts = [part for clause in clauses for part in local_source.question_parts(clause)
                 if len(set(tokens(part)) - STOP) >= 2]
        if len(parts) < 2:
            return records
        gathered = {(item["collection"], item["id"]): item for item in records}
        for part in parts[:6]:
            if scope.stop.is_set():
                raise Interrupted("Request was stopped")
            for hit in self.library.search(scope.collection, part, 2, semantic=False):
                gathered.setdefault((scope.collection, hit["id"]), {**hit, "collection": scope.collection})
        return list(gathered.values())

    def _retry_collection_question(self, turn, question, earlier, stage):
        scope = turn.scope
        if (not scope.collection or scope.reference_only or WEB.search(question) or requests_gmail(question)
                or not re.search(r"\b(?:what|which|whose|how|explain|describe|compare|list|why|when|where)\b", question, re.I)
                or re.search(r"\b(?:download|export|create|generate|publish|commit|upload|execute|run)\b", question, re.I)):
            return None
        stage("searching_documents")
        try:
            expanded = self.search(scope, question, 18)
            positions = {part["id"] for part in earlier}
            new = [part for part in expanded if part["id"] not in positions and part["kind"] == "document"]
            if not new:
                return None
            choices = [*expanded[:4], *new[:8]]
            passages = {}
            for part in choices:
                if scope.stop.is_set():
                    raise Interrupted("Request was stopped")
                if part["kind"] != "document" or part.get("collection") != scope.collection:
                    continue
                full = self.library.read(scope.collection, part["id"])
                passages[part["id"]] = {**part, "text": focused_text(full["text"], question, size=2200)}
            if not passages:
                return None
            recovered = list(passages.values())
            try:
                result = self.answers.answer(
                    question + "\nUse the expanded passages from the selected collection. Answer every supported part "
                    "with exact source quotations and state what remains unverified.",
                    scope, records=recovered, on_event=stage, document_reading=True, deadline_seconds=52,
                )
                if result["status"] == "answered":
                    return result
            except Interrupted:
                raise
            except BackendError:
                pass
            excerpts = self._pdf_evidence_excerpts(question, recovered)
            if excerpts:
                result = Answers._empty("unknown", "I searched additional passages in the selected documents. "
                                        "These excerpts are the closest matches I could verify.")
                result["evidence"] = [
                    self._observed_citation(scope, part["source"], part["locator"], excerpt, part["digest"])
                    for part, excerpt in excerpts
                ]
                return result
        except (InputError, OSError, sqlite3.Error):
            return None
        return None

    def _selected_pdf_heading(self, scope, question):
        if not scope.collection or scope.reference_only:
            return []
        names = {item["source"] for item in self.library.sources(scope.collection)}
        if len(names) != 1:
            return []
        source = names.pop()
        if not source.casefold().endswith(".pdf"):
            return []
        wanted = set(tokens(question)) - STOP
        if len(wanted) < 2:
            return []
        raw = self._selected_source_bytes(scope.collection, source)
        matches = []
        for locator, body in pdf_parts(raw, layout=False, max_pages=100, ocr=False):
            if scope.stop.is_set():
                raise Interrupted("Request was stopped")
            lines = [line.strip() for line in body.splitlines() if line.strip()]
            for index, line in enumerate(lines):
                heading = set(tokens(line)) - STOP
                if not 2 <= len(heading) <= 12 or not heading <= wanted or line.endswith((".", "!", "?")):
                    continue
                following = "\n".join(lines[index + 1:index + 10])
                # A heading in a contents list generally has no adjacent prose.
                if not any(len(row.split()) >= 10 for row in lines[index + 1:index + 5]):
                    continue
                matches.append((len(heading), locator, line + "\n" + following[:1400]))
        if not matches:
            return []
        matches.sort(key=lambda item: -item[0])
        digest = sha(raw)
        return [{**supplied_record("", source, excerpt), "locator": locator, "digest": digest,
                 "collection": scope.collection} for _, locator, excerpt in matches[:3]]

    def _answer_pdf_content(self, question, scope, records, stage, history=()):
        stage("reading_document")
        citations = (" Write a separate claim for each point. Use literal supporting phrases under 140 characters "
                     "each, with a separate supports entry for each phrase.")
        request = (question + "\nExplain what the supplied PDF reports. Include the concrete details that answer "
                   "the question, any explicit limits, and relevant findings when only part of the question can "
                   "be answered." + citations)
        try:
            result = self.answers.answer(request, scope, records=records, history=history, on_event=stage,
                                         document_reading=True, deadline_seconds=48)
        except InvalidModelOutput:
            result = Answers._empty("unknown", "")
        if result["status"] == "unknown":
            followup = ("Report the most relevant finding, supporting detail, or unanswered question the "
                        "supplied document actually discusses. Explain how it bears on this question, while "
                        "respecting the document's stated scope.\n" + question + citations)
            try:
                result = self.answers.answer(followup, scope, records=records, on_event=stage,
                                             document_reading=True, deadline_seconds=40)
            except InvalidModelOutput:
                result = Answers._empty("unknown", "")
        if result["status"] != "unknown":
            return result
        source = records[0]["source"]
        result["answer"] = f"I couldn’t verify a complete answer in {source}."
        excerpts = self._pdf_evidence_excerpts(question, records)
        if excerpts:
            result["answer"] += " Here are the closest passages from the document.\n\n"
            result["answer"] += "\n\n".join(f"{part['locator']}. “{excerpt}”" for part, excerpt in excerpts)
            result["evidence"] = [
                self._observed_citation(scope, part["source"], part["locator"], excerpt, part["digest"],
                                        member=part.get("archive_member", ""))
                for part, excerpt in excerpts
            ]
        return result

    @staticmethod
    def _pdf_evidence_excerpts(question, records):
        terms = set(tokens(question)) - STOP - {
            "paper", "pdf", "document", "section", "explain", "describe", "presented", "proposed",
        }
        if not terms:
            return []
        ranked = []
        for part in records:
            lines = [line.strip() for line in part["text"].splitlines() if line.strip()]
            for index, line in enumerate(lines):
                matched = terms.intersection(tokens(line))
                if not matched:
                    continue
                # Keep qualifying text that continues across a line break.
                excerpt = " ".join(lines[index:index + 2])[:255].strip()
                ranked.append((len(matched), part, excerpt))
        ranked.sort(key=lambda item: -item[0])
        best = {}
        for _, part, excerpt in ranked:
            best.setdefault((part["source"], part["locator"]), (part, excerpt))
        return list(best.values())[:2]

    def _requested_pdf_section(self, turn, stage):
        scope, question = turn.scope, turn.question
        references = set(SECTION_REFERENCE.findall(question))
        if len(references) != 1 or WEB.search(question) or requests_gmail(question) or mail.HTTPS_LINK.search(question):
            return None
        label = references.pop()
        if scope.collection:
            sources = self.library.sources(scope.collection)
            names = {item["source"] for item in sources}
            if len(names) != 1:
                return None
            source = names.pop()
            if not source.casefold().endswith(".pdf"):
                return None
            raw = self._selected_source_bytes(scope.collection, source)
        else:
            with self.lock:
                active = self.open_pdfs.get(turn.conversation)
            if not active:
                return None
            raw = self.pdf.file(active)
            source = active.title + ".pdf"
        stage("reading_document")
        headings, passages, matches = numbered_sections(raw, label)
        if matches > 1:
            return Answers._empty("clarification", f"I found multiple headings marked {label} in {source}. Which page should I use?")
        if not passages:
            recognized = ", ".join(list(headings)[:12])
            detail = f" I could verify headings numbered {recognized}." if recognized else ""
            return Answers._empty("unknown", f"I couldn’t locate section {label} in {source}.{detail}")
        digest = sha(raw)
        records = [
            {**supplied_record("", source, body[:7500]), "locator": f"section {label} · {locator}",
             "digest": digest, "collection": scope.collection}
            for locator, body in passages[:12]
        ]
        return self._answer_pdf_content(question, scope, records, stage)

    def _requested_overview(self, turn, stage):
        question, scope = turn.question, turn.scope
        outline = re.search(r"\b(?:give|provide|make|create|prepare|show)\b.{0,35}\b(?:schema|outline|reading map|roadmap)\b"
                            r"|\boutline\s+(?:the|this|that)\s+(?:document|paper|pdf)\b", question, re.I)
        if not (outline or SUMMARY.search(question)) or WEB.search(question) or requests_gmail(question) or requested_zip(question):
            return None
        with self.lock:
            page = self.open_pdfs.get(turn.conversation)
        named, query = None, question
        title_request = (r"\b(?:schema|outline|reading map|roadmap)\s+(?:of|for (?:explaining|understanding))"
                         if outline else r"\b(?:summari[sz]e|summary of|overview of|recap of)")
        match = re.search(title_request + r"\s+(?:the )?(?:entire |whole |full )?(.+?)[.?!]*$", question, re.I)
        folder = self.folders.get("Bookshelf") if BOOKSHELF.search(question) else None
        if match:
            title = re.sub(r"\s+(?:pdf|document)$", "", match[1], flags=re.I)
            if folder:
                if re.fullmatch(r"(?:(?:this|that|the) )?book", title, re.I):
                    book = re.search(r"\bbook (?:called|named|titled)\s+(.+?)(?:[.!?;,]|\s+(?:and|then)\s+|$)", question, re.I)
                    title = book[1].strip(" \"'“”") if book else title
                else:
                    title = re.sub(r"^book\s+(?:(?:called|named|titled)\s+)?", "", title, flags=re.I)
            uploaded = self._pdf_uploads(scope)
            if outline and scope.collection and len(uploaded) == 1 and (
                normalized(title) in {"document", "paper", "pdf", "file", "it"}
                or set(tokens(title)) <= set(tokens(uploaded[0][1]))
            ):
                candidates = uploaded
            else:
                candidates = self.pdf.locate(title, uploaded, folder=folder)
            if len(candidates) == 1:
                named = candidates[0]
                if not outline:
                    query = f"Give a summary of the entire document {named[1]}."
            elif len(candidates) > 1:
                return Answers._empty("clarification", "Which of the matching PDFs would you like me to summarize?")
        refers_to_open = ACTIVE_DOCUMENT.search(question) or re.search(r"\b(?:summari[sz]e|recap)\s+it\b", question, re.I)
        if outline and not named and scope.collection:
            uploads = self._pdf_uploads(scope)
            if len(uploads) == 1:
                named = uploads[0]
        if not named and not (page and refers_to_open):
            return None
        stage("reading_document")
        try:
            if named:
                page = self.pdf.page(*named, 1)
            raw = self.pdf.file(page)
            passages = extract(page.title + ".pdf", raw, pdf_layout=False)
        except (OSError, ValueError, RuntimeError) as exc:
            return Answers._empty("blocked", "I couldn’t read the requested PDF for a summary. " + response_error(exc))
        readable = [item for item in passages if item.kind != "visual" and item.text.strip()]
        if not readable:
            return Answers._empty("unknown", "The PDF opened, but I couldn’t extract readable text for a summary.")
        if len(readable) <= 60:
            selected = readable
        else:
            selected = [readable[position * (len(readable) - 1) // 59] for position in range(60)]
        scope.overview = {"document": page.title, "pages": page.count, "readable_pages": len(readable),
                          "pages_in_evidence": len(selected)}
        if outline:
            scope.overview["format"] = "outline"
            divisions = printed_divisions(readable)
            if divisions:
                entries = []
                evidence = []
                for part, heading, opening in divisions[:18]:
                    label, _, title = heading.partition("\n")
                    entry = label.title() + (f" · {' '.join(title.split())}" if title else "")
                    entries.append(f"{entry} ({part.locator})" + (f"\n{opening}" if opening else ""))
                    citation = self._observed_citation(scope, part.source, part.locator, heading, part.digest)
                    if opening:
                        citation["quotes"].append(opening)
                    evidence.append(citation)
                result = Answers._empty("answered", "\n\n".join(entries))
                result.update(coverage={**scope.overview, "method": "printed_headings"}, evidence=evidence)
                return result
            query += ("\nBuild a concise reading outline in document order. Use the actual major divisions if "
                      "visible and explain what each one contributes to the author’s argument. Make each "
                      "step a separate, independently cited claim. Quote brief evidence from its own pages.")
        records = []
        per_page = min(4200, max(900, 66_000 // len(selected)))
        for item in selected:
            text = item.text
            if len(text) > per_page:
                first = per_page * 2 // 3
                center = len(text) // 2
                text = text[:first].rsplit(" ", 1)[0] + "\n\n" + text[center:center + per_page - first].split(" ", 1)[-1]
            record = supplied_record("", page.title + ".pdf", text)
            records.append({**record, "locator": item.locator, "digest": page.digest})
        minimum = 3 if len(selected) >= 8 else 1
        result = None
        with self.lock:
            try_model = time.monotonic() >= self.overview_retry_at
        if try_model:
            try:
                for attempt in (query, query + " Give a brief overview with short exact support from several different portions."):
                    draft = self.answers.answer(attempt, scope, records=records, on_event=stage, deadline_seconds=60,
                                                document_reading=bool(outline))
                    if draft["status"] == "answered" and len({item["locator"] for item in draft["evidence"]}) >= minimum:
                        result = draft
                        break
            except Interrupted:
                raise
            except BackendError:
                with self.lock:
                    self.overview_retry_at = time.monotonic() + 60
        if result is None:
            result = self._extractive_overview(scope, selected, minimum)
        result["coverage"] = scope.overview
        return result

    def _recent_receipts(self):
        try:
            with self.receipts.open("rb") as log:
                size = log.seek(0, os.SEEK_END)
                start = max(0, size - 4 * 1024 * 1024)
                log.seek(start)
                if start:
                    log.readline()
                candidates = log.read().splitlines()
        except OSError:
            return
        for line in reversed(candidates):
            try:
                yield json.loads(line)
            except (UnicodeError, ValueError):
                continue

    def _extractive_overview(self, scope, pages, minimum):
        evidence = []
        scope.overview["method"] = "extractive"
        terms = Counter(token for item in pages for token in set(tokens(item.text)) - STOP if len(token) > 3)
        group_count = min(4, len(pages))
        for group in range(group_count):
            candidates = []
            segment = pages[group * len(pages) // group_count:(group + 1) * len(pages) // group_count]
            for part in segment:
                body = " ".join(part.text.split())
                for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z])", body):
                    sentence = re.sub(r"^\d{1,3}\.\s+", "", sentence).strip()
                    if not (75 <= len(sentence) <= 220 and sentence[:1].isupper() and sentence.endswith((".", "?", "!"))):
                        continue
                    if re.search(r"https?://|www\.|\bchapter [ivxl]+\b", sentence, re.I):
                        continue
                    relevant = {word for word in tokens(sentence) if word in terms and terms[word] >= 2}
                    score = sum(terms[word] for word in relevant) / max(12, len(tokens(sentence)))
                    candidates.append((score, part, sentence))
            if candidates:
                _, part, sentence = max(candidates, key=lambda entry: entry[0])
                evidence.append(self._observed_citation(scope, part.source, part.locator, sentence, part.digest))
        if len(evidence) < minimum:
            return Answers._empty("unknown", "I opened the PDF, but couldn’t verify a summary from the available text.")
        result = Answers._empty("answered", "Here are key passages selected across the PDF. " + " ".join(item["quotes"][0] for item in evidence))
        result["evidence"] = evidence
        return result

    def _follow_web_source(self, turn, stage):
        question = turn.continued_question or turn.question
        if requested_zip(question) or requests_gmail(question):
            return None
        if BIBLIOGRAPHY_REQUEST.search(question) and requested_number(question) is not None and turn.scope.collection:
            return None
        with self.lock:
            context = self.web_contexts.get(turn.conversation, WebContext())
        action = web_action(question)
        choice = source_choice(question)
        urls = list(dict.fromkeys(link.rstrip(".,;)]}") for link in mail.HTTPS_LINK.findall(question)))
        arxiv_sources = [source for source in context.sources if arxiv_pdf_url(source.url)]
        infographic = INFOGRAPHIC_REQUEST.search(question) and not COMPARISON_INFOGRAPHIC.search(question)
        pending = public_lookup.requested(turn.pending_web_question) if turn.pending_web_question else None
        requested_download = public_lookup.requested(question) if action == "download" else None
        if requested_download and requested_download.kind != "download":
            requested_download = None
        titled = []
        if pending and pending.kind == "download" and not action and 1 <= len(tokens(question)) <= 12:
            key = title_key(question)
            titled = [source for source in context.sources if key and f" {key} " in f" {title_key(source.title)} "]
        if len(titled) == 1:
            resolved = "download", titled[0]
        elif choice is not None and context.sources:
            action = pending.kind if pending and pending.kind == "download" else web_action(turn.pending_web_question) or "select"
            resolved = action, context.sources[choice - 1] if choice <= len(context.sources) else None
            question = turn.pending_web_question or question
        elif infographic and arxiv_sources:
            target = re.search(r"\binfographic\b\s+(?:(?:based|drawing)\s+on|about|on|from|of)\s+(.+)", question, re.I)
            if target:
                subject = re.sub(r"^(?:the\s+)?(?:results|findings|conclusions)\s+(?:of|in|from)\s+",
                                 "", target[1], flags=re.I)
                matches = paper_reference(subject, arxiv_sources, context.active)
                if not matches and re.fullmatch(r"(?:the|this|that)\s+(?:paper|preprint|article|pdf)[.!?]*"
                                                 r"|its\s+(?:results|findings|conclusions)[.!?]*", subject, re.I):
                    matches = [context.active] if context.active in arxiv_sources else arxiv_sources
                if matches:
                    action = "infographic"
                    resolved = action, matches[0] if len(matches) == 1 else None
                else:
                    return None
            else:
                return None
        elif len(urls) == 1 and (action in {"summary", "download"} and not is_zip_url(urls[0])
                                 or arxiv_pdf_url(urls[0]) and PUBLIC_BYLINE.search(question)):
            resolved = action, WebSource("", urls[0], scholarly=bool(arxiv_pdf_url(urls[0])))
            context = WebContext((resolved[1],))
        else:
            resolved = resolve_web_followup(question, context)
            if action in {"summary", "download", "open"} and arxiv_sources and not urls:
                title = paper_title_request(question)
                matches = paper_reference(title, arxiv_sources, context.active)
                terms = paper_title_terms(title)
                named_paper = bool(PAPERS.search(question) and terms and not NUMBERED.search(question))
                if not matches and named_paper and len(terms) >= 3:
                    if not turn.scope.allow_web:
                        return Answers._empty("blocked", "Public web access is disabled for this request.")
                    stage("searching_arxiv")
                    try:
                        papers = find_paper_titles(title)
                        matches = title_matches(title, [WebSource(item["title"], item["url"], scholarly=True,
                                                                  authors=tuple(item.get("authors", ()))) for item in papers])
                    except (InputError, OSError, ValueError):
                        matches = []
                    if len(matches) == 1 and matches[0] not in context.sources:
                        context = WebContext((*context.sources, matches[0]), context.active)
                if len(matches) == 1:
                    resolved = action, matches[0]
                elif matches or named_paper and not (resolved and resolved[1]):
                    resolved = action, None
        if not resolved and action in {"summary", "question"} and re.search(r"\b(?:summary|summari[sz]e|about)\b", question, re.I):
            query = f" {title_key(question)} "
            named = []
            for prior in context.sources:
                if not prior.pdf_artifact:
                    continue
                filename = Path(urlsplit(prior.url).path).stem
                slug = title_key(re.sub(r"^\d{6,12}[-_]", "", filename))
                if 2 <= len(slug.split()) <= 10 and f" {slug} " in query:
                    named.append(prior)
            if len(named) == 1:
                resolved = "summary", named[0]
        if not resolved:
            return None
        if not turn.scope.allow_web:
            return Answers._empty("blocked", "Public web access is disabled for this request.")
        action, source = resolved
        if not source:
            result = Answers._empty("clarification", "Which web source do you mean? Give me its title, result number, or link.")
            result["links"] = context.links()
            turn.pending_web_question = question
            return result
        turn.web_context = WebContext(context.sources, source)
        if action == "select":
            result = Answers._empty("answered", f"I selected result {choice}, {source.title}.")
            result["links"] = WebContext((source,), source).links()
            return result
        if arxiv_pdf_url(source.url):
            if action in {"summary", "download", "infographic"}:
                return self._arxiv_paper_reply(turn, stage, action, context, source)
            if action == "question" and PUBLIC_BYLINE.search(question):
                return self._arxiv_author_reply(turn, stage, context, source)
        if action == "download" and source.scholarly:
            return self._download_scholarly_sources(turn, stage, selected=source, context=context)
        if action == "question" and source.scholarly and PUBLIC_BYLINE.search(question):
            return self._scholarly_author_reply(turn, stage, context, source)
        resume = pending if pending and (titled or choice is not None) else requested_download
        if action == "download" and resume and resume.kind == "download":
            return self._implicit_web_action(turn, resume, [{"title": source.title, "url": source.url}], stage,
                                             confirmed=True)
        if action in {"summary", "download"}:
            return self._public_document_reply(turn, stage, action, context, source)
        stage("reading_web")
        try:
            lookup = source.title if action == "open" else f"{source.title}. {turn.question}"
            records = evidence_for_public_page(source.url, lookup)
        except (InputError, OSError, ValueError):
            return Answers._empty("blocked", "I found the earlier link. The publisher’s page is unavailable right now.")
        records = [record for record in records if record.get("kind") == "external" and record.get("url") and record["text"].strip()]
        if not records:
            return Answers._empty("unknown", "I couldn’t verify readable content at the earlier link.")
        canonical = records[0]["url"]
        records = [item for item in records if item["url"] == canonical]
        selected = replace(source, url=source.url if arxiv_pdf_url(source.url) else canonical)
        if source.expected_heading:
            matches = [(item, line.strip()) for item in records for line in item["text"].splitlines()
                       if normalized(source.expected_heading) in normalized(line) and len(line) <= 150]
            if not matches:
                return Answers._empty("unknown", "The link opened, but I couldn’t verify the document title on the page.")
        turn.web_context = WebContext(tuple(selected if item == source else item for item in context.sources), selected)
        link_label = "Open the official declaration in browser" if source.expected_heading else "Open in browser · " + source.title
        if action == "open":
            if source.expected_heading:
                record, heading = min(matches, key=lambda pair: len(pair[1]))
            else:
                record, heading = self._web_excerpt(records, source.title)
            answer = Answers._empty("answered", f"I opened {source.title}.")
            answer["evidence"] = [self._web_citation(turn.scope, record, heading)]
        else:
            query = f"Use only the fetched source named {source.title}. {turn.question}"
            try:
                answer = self.answers.answer(query, turn.scope, records=records, on_event=stage, deadline_seconds=50)
            except Interrupted:
                raise
            except BackendError:
                answer = Answers._empty("unknown", "I opened the source, but couldn’t verify a complete answer.")
        answer["links"] = [{"title": link_label, "url": canonical}]
        return answer

    def _scholarly_author_reply(self, turn, stage, context, source):
        authors, url = source.authors, source.url
        locator = "Scholarly index author metadata"
        if not authors:
            stage("reading_web")
            try:
                _, document, url = public_paper(source.title, source=source.url, download=False,
                                                stop=turn.scope.stop, deadline=time.monotonic() + 20)
                authors = tuple(document.markup.citation_authors) if document and document.markup else ()
                locator = "Publisher author metadata"
            except (InputError, OSError, ValueError):
                pass
        result = Answers._empty("unknown", f"I couldn’t verify the authors of {source.title}.")
        result["links"] = [{"title": "Open the public record", "url": url or source.url}]
        if authors:
            byline = ", ".join(dict.fromkeys(authors))
            result["status"] = "answered"
            result["answer"] = f"The author{'s are' if len(authors) > 1 else ' is'} {byline}."
            record = supplied_record("", source.title, byline, kind="external", url=url or source.url)
            record["locator"] = locator
            result["evidence"] = [self._web_citation(turn.scope, record, byline)]
            updated = replace(source, authors=authors)
            turn.web_context = WebContext(tuple(updated if item == source else item for item in context.sources), updated)
        return result

    def _saved_public_pdf(self, source):
        if source.pdf_artifact:
            identity, name, digest = source.pdf_artifact
            try:
                raw = checked_read(self.artifact(identity, name))
                if raw.startswith(b"%PDF-") and sha(raw) == digest:
                    return PublicDocument(source.url, "application/pdf", raw, ".pdf", source.title, "", None)
            except (InputError, OSError):
                pass
        return None

    def _verified_arxiv_document(self, scope, source, deadline):
        url = arxiv_pdf_url(source.url)
        if saved := self._saved_public_pdf(source):
            return replace(saved, url=url)
        paper = PublicDocument.fetch(url, stop=scope.stop, deadline=deadline, limit=MAX_FILE)
        canonical = arxiv_pdf_url(paper.url)
        same_version = canonical == url or (
            canonical and not re.search(r"v\d+$", url) and re.sub(r"v\d+$", "", canonical) == url
        )
        if not same_version or paper.suffix != ".pdf" or (source.title and not matches_document_title(paper, source.title)):
            raise InputError("The PDF did not match the selected arXiv record.")
        return paper

    @staticmethod
    def _arxiv_focus(context, source, updated):
        return WebContext(tuple(updated if item == source else item for item in context.sources), updated)

    def _arxiv_author_reply(self, turn, stage, context, source):
        active = source
        if not active.authors:
            stage("reading_web")
            try:
                record = paper_metadata(source.url)
                if record and (not source.title or title_matches(source.title, [WebSource(record["title"], record["url"])])):
                    active = replace(source, title=record["title"], url=record["url"], authors=tuple(record["authors"]))
            except (InputError, OSError, ValueError):
                pass
        if not active.authors:
            result = Answers._empty("unknown", "I couldn’t verify the authors in the selected arXiv record.")
        else:
            byline = ", ".join(active.authors)
            record = supplied_record("", active.title, byline, kind="external", url=active.url)
            record["locator"] = "arXiv author metadata"
            label = "author is" if len(active.authors) == 1 else "authors are"
            result = Answers._empty("answered", f"The {label} {byline}.")
            result["evidence"] = [self._web_citation(turn.scope, record, byline)]
        result["links"] = [{"title": "Open the arXiv record", "url": active.url}]
        turn.web_context = self._arxiv_focus(context, source, active)
        return result

    def _arxiv_paper_reply(self, turn, stage, action, context, source):
        scope = turn.scope
        url = arxiv_pdf_url(source.url)
        links = [{"title": "Open the arXiv record", "url": source.url}, {"title": "Open arXiv PDF", "url": url}]
        stage("reading_web")
        try:
            paper = self._verified_arxiv_document(scope, source, time.monotonic() + 32)
        except (InputError, OSError, ValueError, PyPdfError) as exc:
            result = Answers._empty("blocked", f"I couldn’t verify the original arXiv PDF. {response_error(exc)}")
            result["links"] = links
            return result
        title = source.title or f"arXiv {url.split('/pdf/', 1)[1]}"
        digest = sha(paper.raw)
        active = source
        result = Answers._empty("unknown", "")
        observed = {"record_url": source.url, "pdf_url": paper.url, "sha256": digest, "bytes": len(paper.raw)}
        if action == "download":
            stage("saving_web_document")
            name, raw = paper.attachment(title)
            artifact = self._store_artifact(scope, name, raw)
            result["artifacts"] = [artifact]
            active = replace(active, pdf_artifact=(artifact["id"], name, digest))
            saved = f"Downloaded the original arXiv PDF for {title}."
            result["answer"] = saved
            result["status"] = "answered"
            record = supplied_record("", title, saved + f" Verified {len(raw):,} bytes.", kind="external", url=paper.url)
            record.update(locator="PDF download receipt", digest=digest)
            result["evidence"].append(self._web_citation(scope, record, record["text"]))
        if action in {"summary", "infographic"} or SUMMARY_TAIL.search(turn.continued_question or turn.question):
            stage("preparing_web_summary")
            try:
                records, pages = overview_records(paper, title, pdf_page_limit=40)
                excerpts = paper_passages(records)
                numeric = paper_results_passages(records)
            except (InputError, OSError, ValueError, PyPdfError):
                pages, excerpts = 0, []
            observed["pages_with_text"] = pages
            if excerpts:
                preferred = {part["locator"]: part for part, _ in (*numeric, *excerpts)}
                active = replace(active, passages=tuple(preferred.values())[:8])
                result["status"] = "answered"
                if action == "infographic":
                    emphasizes_results = re.search(r"\b(?:results|findings|conclusions)\b", turn.question, re.I)
                    findings = list(dict((quote, (record, quote))
                                         for record, quote in [*(numeric if emphasizes_results else []), *excerpts]).values())
                    result = self._arxiv_infographic(turn, title, findings)
                else:
                    result["summary_method"] = "extractive"
                    result["answer"] += (" " if result["answer"] else "") + (
                        "Key points from the PDF in the authors’ words. " + " ".join(quote for _, quote in excerpts)
                    )
                    result["evidence"].extend(self._web_citation(scope, record, quote) for record, quote in excerpts)
            else:
                result["answer"] += (" " if result["answer"] else "") + "I couldn’t verify a summary from the readable pages."
        result["arxiv_paper"] = observed
        result["links"] = links
        turn.web_context = self._arxiv_focus(context, source, active)
        return result

    def _arxiv_infographic(self, turn, title, excerpts):
        rows = excerpts[:4]
        findings = [(record["locator"], quote) for record, quote in rows]
        artifact = self._store_artifact(turn.scope, "Study findings.html", study_html(title, findings))
        artifact["preview_url"] = artifact["url"] + "?preview=1"
        artifacts = [artifact]
        if re.search(r"\bpng\b", turn.question, re.I):
            artifacts.append(self._store_artifact(turn.scope, "Study findings.png", study_png(title, findings)))
        result = Answers._empty("local", f"I created an infographic with cited findings from {title}.")
        result.update(evidence=[self._web_citation(turn.scope, record, quote) for record, quote in rows],
                      artifacts=artifacts, paper_infographic={"member": "", "artifacts": artifacts,
                          "rows": [{**{key: record[key] for key in ("source", "locator", "kind", "digest", "url")},
                                    "quote": quote} for record, quote in rows]})
        return result

    def _public_document_reply(self, turn, stage, action, context, source, *, document=None):
        scope = turn.scope
        deadline = min(turn.started + 100, time.monotonic() + 45)
        stage("reading_web")
        try:
            document = document or self._saved_public_pdf(source) or PublicDocument.fetch(
                source.url, stop=scope.stop, deadline=deadline, limit=MAX_FILE if action == "download" else MAX_HTTP)
            title = source.title or document.label or "Public document"
            host = urlsplit(document.url).hostname or ""
            encyclopedia = host == "wikipedia.org" or host.endswith(".wikipedia.org")
            kind = referenced_kind(turn.question)
            alternatives = []
            if encyclopedia and source.title and (action == "download" or kind in {"essay", "paper", "report", "pdf"}):
                stage("locating_web_document")
                alternatives = related_documents(title, kind or "document", document)
                verified = []
                for candidate in alternatives:
                    if scope.stop.is_set():
                        raise Interrupted("Request was stopped")
                    try:
                        alternative = PublicDocument.fetch(candidate, stop=scope.stop, deadline=deadline)
                    except (InputError, OSError, ValueError):
                        continue
                    if matches_document_title(alternative, title):
                        verified.append(alternative)
                        if len(verified) == 2:
                            break
                if not verified:
                    result = Answers._empty("clarification", f"I found a reference page for {title}, but couldn’t verify a downloadable copy. Can you share the publisher or file link?")
                    result["links"] = [{"title": "Open the reference page", "url": source.url}]
                    return result
                document, *alternatives = verified
            if action == "download" and document.markup and re.search(r"\b(?:pdf|encyclical)\b", turn.question, re.I):
                return self._save_lookup_document(turn, stage, title, document, deadline, require_pdf=True)
            links = [{"title": "Open in browser · " + title, "url": document.url}]
            links.extend({"title": "Alternative verified copy · " + urlsplit(item.url).hostname,
                          "url": item.url} for item in alternatives)
            if action == "download":
                stage("saving_web_document")
                name, raw = document.attachment(title)
                artifact = self._store_artifact(scope, name, raw)
                saved = f"Saved a text copy of {title}." if document.markup else f"Downloaded {title}."
                result = Answers._empty("answered", saved + " Use the download link to save it on this device.")
                result["artifacts"] = [artifact]
                record = supplied_record("", title, f"Fetched the public file and verified the saved {name} ({artifact['bytes']} bytes).",
                                         kind="external", url=document.url)
                record.update(locator="download receipt", digest=sha(document.raw))
                result["evidence"] = [self._web_citation(scope, record, record["text"])]
            else:
                stage("preparing_web_summary")
                abstract = document.markup.abstract() if source.scholarly and document.markup else ""
                if abstract:
                    record = supplied_record("", title, abstract, kind="external", url=document.url)
                    record["locator"] = "Public abstract"
                    result = self._summarize_public_document(turn, stage, title, [record], 1)
                    if result["status"] == "answered":
                        result["answer"] = "Based on the public abstract. " + result["answer"]
                else:
                    records, section_count = overview_records(document, title)
                    result = self._summarize_public_document(turn, stage, title, records, section_count)
        except Interrupted:
            raise
        except (InputError, OSError, ValueError, PyPdfError) as exc:
            result = Answers._empty("blocked", f"I couldn’t {action} the public document. {response_error(exc)}")
            result["links"] = [{"title": "Open the public link", "url": source.url}]
            return result
        selected = replace(source, title=title, url=source.url if source.scholarly or document.suffix == ".pdf" else document.url,
                           expected_heading=source.expected_heading if document.url == source.url else "")
        if action == "download" and document.suffix == ".pdf":
            selected = replace(selected, pdf_artifact=(artifact["id"], artifact["name"], artifact["sha256"]))
        turn.web_context = WebContext(tuple(selected if item == source else item for item in context.sources), selected)
        result["links"] = links
        return result

    def _summarize_public_document(self, turn, stage, title, records, section_count):
        if not records:
            return Answers._empty("unknown", f"I opened {title}, but couldn’t extract readable text for a summary.")
        opening = re.search(r"^ON ([A-Z][A-Z ,–-]{20,180}(?:\n[A-Z][A-Z ,–-]{4,100})?)"
                            r"(?=\s*(?:\[|_{3,}|INTRODUCTION\b|ABSTRACT\b))", records[0]["text"], re.M)
        purpose = " ".join(opening[1].split()) if opening else ""
        focus = set(tokens(purpose)) - STOP
        excerpts = overview_passages(records, focus=focus)
        samples = [records[index * (len(records) - 1) // (min(8, len(records)) - 1)]
                   for index in range(min(8, len(records)))] if len(records) > 1 else records
        query = (f"Summarize the main points of the fetched source {title}, covering its beginning, middle, and end. "
                 "Identify the kind of source and support each major point with a short quote. "
                 "Ignore navigation, cross-references, and opening notes.")
        try:
            answer = self.answers.answer(query, turn.scope, records=samples, on_event=stage, deadline_seconds=24)
        except Interrupted:
            raise
        except BackendError:
            answer = Answers._empty("unknown", f"I opened {title}, but couldn’t verify a summary.")
        if answer["status"] == "answered" and (section_count <= 2 or len({item["locator"] for item in answer["evidence"]}) >= 2):
            answer["summary_method"] = "synthesis"
            return answer
        if not excerpts:
            return Answers._empty("unknown", f"I opened {title}, but couldn’t verify a summary from its readable text.")
        evidence = [self._web_citation(turn.scope, record, quote) for record, quote in excerpts]
        lead = f"{title} addresses {purpose.casefold()}. " if purpose else ""
        if purpose:
            evidence.insert(0, self._web_citation(turn.scope, records[0], " ".join(opening[0].split())))
        answer = Answers._empty("answered", lead + "Key passages from the source. " + " ".join(quote for _, quote in excerpts))
        answer["evidence"] = evidence
        answer["summary_method"] = "extractive"
        return answer

    @staticmethod
    def _web_excerpt(records, title=""):
        if title:
            subjects = [(item, line.strip()) for item in records for line in item["text"].splitlines()
                        if normalized(title) in normalized(line) and len(line) <= 220]
            if subjects:
                return min(subjects, key=lambda pair: len(pair[1]))
        for item in records:
            for line in item["text"].splitlines():
                line = " ".join(line.split())
                if len(line) >= 55:
                    return item, line if len(line) <= 215 else line[:215].rsplit(" ", 1)[0]
        return records[0], records[0]["text"].strip()[:215]

    @staticmethod
    def _web_citation(scope, record, quote):
        item = scope.add([record])[0]
        return {**public_evidence(item["evidence_id"], record), "quotes": [quote]}

    def _archive_summary_fallback(self, turn, records):
        if not re.search(r"\b(?:summari[sz]e|summary|overview)\b", turn.question, re.I):
            return None
        members = {}
        for record in records:
            member = record.get("archive_member", "")
            if member and Path(member).stem.casefold() not in {"index", "readme", "contents"}:
                members.setdefault(member, []).append(record)
        final_papers = sorted(members, key=lambda name: not (
            Path(name).suffix.lower() == ".pdf" and re.search(r"\bfinal\b", Path(name).stem.replace("_", " "), re.I)
        ))
        for member in final_papers:
            ordered = sorted(members[member], key=lambda item: tuple(int(n) for n in re.findall(r"\d+", item["locator"])))
            passages = overview_passages(ordered)
            if passages:
                result = Answers._empty("answered", f"Key points from {Path(member).name}, in the source’s words. " +
                                        " ".join(quote for _, quote in passages))
                result["evidence"] = [self._web_citation(turn.scope, record, quote) for record, quote in passages]
                result["summary_method"] = "extractive"
                return result
        return None

    def _found_web_sources(self, scope, context, records, *, partial=False):
        if len(context.sources) == 1:
            source = context.sources[0]
            host = urlsplit(source.url).hostname or ""
            message = f"I found a Wikipedia entry for {source.title}." if host.endswith(".wikipedia.org") else f"I found {source.title}."
        else:
            message = f"I found {len(context.sources)} public results. Which one should I open?"
        if partial:
            message += " I could verify the links and excerpts. A full answer is still unavailable."
        answer = Answers._empty("answered" if len(context.sources) == 1 else "clarification", message)
        for source in context.sources:
            subjects = [item for item in records if item.get("url") == source.url]
            if subjects:
                record, quote = self._web_excerpt(subjects, source.title)
                answer["evidence"].append(self._web_citation(scope, record, quote))
        answer["links"] = context.links()
        return answer

    def _implicit_public_reply(self, turn, lookup, stage):
        scope = turn.scope
        if lookup.kind == "clock":
            local_time, zones = public_lookup.clock(lookup.subject)
            if local_time:
                label = f"In {lookup.subject}, it is {local_time:%H:%M on %d %B %Y} ({zones[0]}, UTC{local_time:%z})."
                record = supplied_record("", "Raspberry Pi clock and IANA time zone database", label, kind="computed")
                result = Answers._empty("answered", label)
                result["evidence"] = [self._web_citation(scope, record, label)]
                return result
            if zones:
                return Answers._empty("clarification", f"Which city in {lookup.subject}? It has more than one time zone.")
            return Answers._empty("clarification", f"I couldn’t identify {lookup.subject} in the time zone database. Which city or country do you mean?")
        if not scope.allow_web:
            return Answers._empty("blocked", "Public web access is disabled for this request.")
        stage("reading_web")
        try:
            if lookup.kind == "pontiff":
                return self._pontiff_profile(turn, lookup)
            if lookup.kind == "weather":
                forecast, fallback, links = public_lookup.weather_forecast(lookup, scope.stop)
                if not forecast:
                    result = Answers._empty("clarification", fallback + f"Which {lookup.subject} do you mean? Give me the city and country or region.")
                    result["links"] = links
                    return result
                place, date, provider, url = (forecast[key] for key in ("city", "date", "provider", "url"))
                condition = forecast["condition"]
                fields = [condition] if condition else []
                for key, label in (("low", "Low"), ("high", "High"), ("rain", "Peak precipitation chance")):
                    value = forecast[key]
                    if type(value) in (int, float) and -130 < value < 200:
                        fields.append(f"{label} {value:g}{'%' if key == 'rain' else ' °C'}")
                if not fields:
                    raise InputError("The provider returned no conditions or temperatures for that date")
                statement = f"{provider} forecast for {place} on {date:%d %B %Y}. " + ". ".join(fields) + "."
                result = Answers._empty("answered", fallback + statement)
                record = supplied_record("", provider, statement, kind="external", url=url)
                record["locator"] = f"Daily forecast for {date:%Y-%m-%d}"
                result["evidence"] = [self._web_citation(scope, record, statement)]
                result["links"] = links
                return result
            if lookup.kind == "exchange":
                rate = public_lookup.exchange(turn.continued_question or turn.question)
                if not rate:
                    turn.pending_exchange = turn.continued_question or turn.question
                    return Answers._empty("clarification", "Which two currencies should I use for the latest reference rate?")
                base, target, value, date, url, provider = rate
                statement = f"The latest reference rate is 1 {base} = {value} {target}, dated {date:%d %B %Y} ({provider})."
                result = Answers._empty("answered", statement + " Banks and payment services may quote a different rate.")
                record = supplied_record("", "Foreign exchange reference rates", statement, kind="external", url=url)
                result["evidence"] = [self._web_citation(scope, record, statement)]
                return result
            if lookup.kind == "earthquakes":
                data = public_lookup.earthquakes(lookup.subject)
                if data:
                    label, start, checked, rows, url = data
                    period = (f"within 100 km of {label} from {start:%d %b %Y %H:%M UTC} "
                              f"to {checked:%d %b %Y %H:%M UTC}")
                    statement = ((f"Here are up to five of the latest magnitude 2.5 or stronger earthquakes {period}.\n\n" +
                                  "\n".join(row for row, _ in rows)) if rows else
                                 f"The USGS catalog showed no earthquakes of magnitude 2.5 or stronger {period}.")
                    result = Answers._empty("answered", statement)
                    record = supplied_record("", "USGS Earthquake Catalog", statement, kind="external", url=url)
                    result["evidence"] = [self._web_citation(scope, record, statement[:240])]
                    result["links"] = [{"title": row, "url": link} for row, link in rows
                                       if link.startswith("https://earthquake.usgs.gov/")]
                    return result
            matches = self._public_candidates(lookup, scope)
        except (InputError, OSError, ValueError, KeyError, IndexError, TypeError) as exc:
            label = "the live data source" if lookup.kind in {"exchange", "earthquakes", "weather"} else "public search"
            return Answers._empty("blocked", f"I couldn’t check {label}. {response_error(exc)}")

        if lookup.kind in {"open", "download"}:
            return self._implicit_web_action(turn, lookup, matches, stage)
        sources, records = {}, []
        news_fetch_deadline = time.monotonic() + 22
        if any(hit.get("published_at") for hit in matches):
            matches = sorted(matches, key=lambda hit: hit.get("published_at", ""), reverse=True)
        for hit in matches[:8 if lookup.fresh else 3]:
            if scope.stop.is_set():
                raise Interrupted("Request was stopped")
            try:
                if lookup.kind == "plot":
                    doc = PublicDocument.fetch(hit["url"], stop=scope.stop, deadline=time.monotonic() + 8)
                    paragraphs = list(public_lookup.plot_passages(doc.markup)) if doc.markup else []
                    found = []
                    if paragraphs:
                        title = doc.label or hit["title"]
                        lead = next((value for tag, value in doc.markup.parts if tag == "p" and len(value) >= 65), "")
                        content = [("Opening synopsis", lead)] + [(f"Plot paragraph {n}", part)
                                                                  for n, part in enumerate(paragraphs[:7], 1)]
                        found = [{**supplied_record("", title, part, kind="external", url=doc.url), "locator": locator,
                                  "digest": sha(doc.raw), "web_title": title} for locator, part in content if part]
                elif hit.get("published_at"):
                    if time.monotonic() >= news_fetch_deadline:
                        break
                    document = PublicDocument.fetch(hit["url"], stop=scope.stop,
                                                    deadline=min(news_fetch_deadline, time.monotonic() + 7))
                    lead = public_lookup.news_lead(document.prose, lookup.subject + " " + hit["title"])
                    stamp = document.markup.published_at if document.markup else ""
                    published = public_lookup.date_in(re.sub(r"(?<=\d)T(?=\d)", " ", stamp, count=1))
                    if published and published > datetime.now(timezone.utc).date() + timedelta(days=1):
                        published = None
                    found = []
                    if lead:
                        name = urlsplit(document.url).hostname or hit["title"]
                        body = document.prose[:3200]
                        if lead not in body:
                            body = f"{lead}\n\n{body}"
                        found = [{**supplied_record("", name, body, kind="external", url=document.url),
                                  "locator": f"Article published {published:%d %B %Y}" if published else "Article text",
                                  "web_title": hit["title"], "news_lead": lead, "digest": sha(document.raw)}]
                else:
                    focus = " ".join((turn.question, *lookup.queries))
                    found = evidence_for_public_page(hit["url"], focus)
            except (InputError, OSError, ValueError, PyPdfError):
                continue
            for record in found:
                source = WebSource(record.get("web_title") or hit["title"], record["url"])
                sources.setdefault(source.url, source)
                records.append({**record, "source": record["source"] if record.get("news_lead") else source.title})
            if lookup.kind == "plot" and records:
                break
            if len({record["source"] for record in records if record.get("news_lead")}) >= 3:
                break
        if not records:
            result = Answers._empty("blocked", "I couldn’t retrieve a readable public source for this question.")
            result["links"] = [{"title": hit["title"], "url": hit["url"]} for hit in matches[:3]]
            return result
        turn.web_context = WebContext(tuple(sources.values()))
        question = turn.question
        if lookup.fresh:
            question += " State only the latest stage or facts the retrieved sources establish. Check the question's premise."
        if re.search(r"\b(?:criminal case|charges?|indictment)\b", turn.question, re.I):
            question += " Identify the court and the charges or alleged conduct first. State the procedural stage separately if supported."
        if re.search(r"\b(?:bill|legislation)\b", turn.question, re.I):
            question += " Explain what the proposal would do. Give the date and the latest stage the cited evidence establishes, and flag any gap in current status."
        if lookup.kind == "official":
            question += " Use the incumbent named in the current office listing."
        elif lookup.kind == "plot":
            question = f"Summarize the plot of {hit['title']} using the provided Plot section. Identify the film version in the answer."
        elif re.search(r"\b(?:famous|popular|well.known)\b", question, re.I):
            question += " Address recognition with sourced achievements."
        news = [record for record in records if record.get("news_lead")]
        try:
            result = self.answers.answer(question, replace(scope, local_source=None), records=records, on_event=stage,
                                         deadline_seconds=24 if news else None)
        except Interrupted:
            raise
        except BackendError:
            if not news:
                raise
            result = Answers._empty("unknown", "")
        if result["status"] == "unknown" and news:
            requested_terms = public_lookup.title_terms(lookup.subject)
            news.sort(key=lambda record: len(requested_terms & public_lookup.title_terms(record["news_lead"])), reverse=True)
            distinct = []
            for record in news:
                if all(item["source"] != record["source"] and item["news_lead"] != record["news_lead"] for item in distinct):
                    distinct.append(record)
            selected = distinct[:2]
            excerpts = [f"{record['source']} reports “{record['news_lead']}”"
                        + (f" (Published {record['locator'].removeprefix('Article published ')})" if record["locator"] != "Article text" else "")
                        for record in selected]
            result = Answers._empty("answered", "\n\n".join(excerpts))
            result["evidence"] = [self._web_citation(scope, record, record["news_lead"]) for record in selected]
            result["links"] = [{"title": record["web_title"], "url": record["url"]} for record in selected]
        if lookup.kind == "plot" and not any(item.get("locator", "").startswith("Plot paragraph ")
                                            for item in result["evidence"]):
            result = self._plot_excerpt(scope, records) or result
        if result["status"] == "unknown":
            result["answer"] = "I checked these public sources, but couldn’t verify the requested detail."
            result["links"] = turn.web_context.links()
        else:
            cited = {item.get("url") for item in result["evidence"]}
            if len(cited) == 1:
                turn.web_context = WebContext(tuple(sources.values()), sources.get(next(iter(cited))))
        return result

    def _pontiff_profile(self, turn, lookup):
        scope = turn.scope
        name = public_lookup.PONTIFF.fullmatch(lookup.subject)["name"]
        deadline = time.monotonic() + 18
        directory = PublicDocument.fetch(public_lookup.PONTIFF_DIRECTORY, stop=scope.stop, deadline=deadline)
        matches = public_lookup.pontiff_links(directory.markup, name) if directory.markup else []
        if len(matches) != 1:
            result = Answers._empty("clarification", f"Which Pope {name} do you mean? Give me the full papal name and number.")
            result["links"] = [{"title": "Official list of popes", "url": directory.url}]
            return result
        profile = PublicDocument.fetch(matches[0], stop=scope.stop, deadline=deadline)
        rows = {match[1].casefold(): (match[1], match[2].strip(), match[0].strip()) for match in
                re.finditer(r"^\s*\|\s*([^|\n]+?)\s*\|\s*([^|\n]+)\s*$", profile.prose, re.M)}
        role = re.search(r"\b\d+(?:st|nd|rd|th) Pope of the Catholic Church\b", profile.prose)
        facts = []
        if role:
            facts.append((f"{profile.label} is the {role[0]}.", role[0], profile))
        for key in ("secular name", "birth", "beginning pontificate", "end pontificate"):
            if key in rows:
                label, value, quote = rows[key]
                if re.search(r"[a-z0-9]", value, re.I):
                    facts.append((f"{label} — {value}.", quote, profile))
        biography = profile
        links = [url for url, _, label in profile.markup.anchors if title_key(label) == "biography"
                 and urlsplit(url).hostname == "www.vatican.va"] if profile.markup else []
        try:
            if links:
                biography = PublicDocument.fetch(links[0], stop=scope.stop, deadline=deadline)
                actual = [url for url, _, _ in biography.markup.anchors if urlsplit(url).hostname == "www.vatican.va"
                          and "/en/biography/documents/" in urlsplit(url).path] if biography.markup else []
                if actual and "/biography/documents/" not in urlsplit(biography.url).path:
                    biography = PublicDocument.fetch(actual[0], stop=scope.stop, deadline=deadline)
                sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z])", " ".join(biography.prose.split()))
                election = next((line for line in sentences if re.search(r"\belected (?:pope|supreme pontiff)\b", line, re.I)
                                 and re.search(r"\b\d{4}\b", line) and 8 <= len(line.split()) <= 42), "")
                if election:
                    facts = [item for item in facts if not item[0].startswith("Beginning Pontificate")]
                    facts.append((election, election, biography))
        except (InputError, OSError, ValueError):
            biography = profile
        if not facts:
            return Answers._empty("unknown", "I opened the official profile, but couldn’t verify readable biographical details.")
        answer = Answers._empty("answered", " ".join(line for line, _, _ in facts))
        for document in dict.fromkeys(item[2].url for item in facts):
            relevant = [(quote, item) for _, quote, item in facts if item.url == document]
            record = supplied_record("", relevant[0][1].label, relevant[0][1].prose, kind="external", url=document)
            citation = self._web_citation(scope, record, relevant[0][0])
            citation["quotes"] = [quote for quote, _ in relevant]
            answer["evidence"].append(citation)
        source = WebSource(biography.label or profile.label, biography.url)
        turn.web_context = WebContext((source,), source)
        answer["links"] = [{"title": "Official Vatican profile", "url": profile.url}]
        if source.url != profile.url:
            answer["links"].append({"title": "Official Vatican biography", "url": source.url})
        return answer

    def _planned_public_reply(self, turn, stage):
        question = turn.continued_question or turn.question
        scope = turn.scope
        action = web_action(question) or ("question" if question.rstrip().endswith("?") else None)
        if (not scope.allow_web or action not in {"question", "summary", "open", "download"}
                or public_lookup.PRIVATE.search(question) or local_private_file(question) or requested_zip(question)
                or re.search(r"https?://|\.(?:pdf|docx?|xlsx?|pptx?|txt|csv|zip|md)(?:\s|[.!?]|$)", question, re.I)
                or len(tokens(question)) < 3):
            return None
        with self.lock:
            active = self.web_contexts.get(turn.conversation, WebContext()).active
        named = re.search(r"\b(?:download|save)\s+(?:a copy of\s+)?(.+?)[.?!]*$", question, re.I) if action == "download" else None
        if named and active and re.match(r"^(?:and|then)\b", question, re.I):
            lookup = public_lookup.Lookup("download", named[1], site=active.title, source_url=active.url)
            result = self._implicit_public_reply(turn, lookup, stage)
            if result["status"] != "blocked" or result.get("links"):
                return result
        try:
            stage("reading_web")
            self.answers.hermes.reserve(1, time.monotonic() + 25, scope.stop, stage)
            data = object_result(self.answers.hermes.ask(public_lookup.PLANNER, json.dumps({
                "request": question, "active_public_source": active.title if active else None,
            }, ensure_ascii=False), timeout=22, stop=scope.stop))
        except Interrupted:
            raise
        except BackendError:
            return None
        lookup = public_lookup.planned(data, active)
        if not lookup:
            return None
        if active and not lookup.source_url:
            named_terms = set(tokens(active.title)) & set(tokens(question)) - STOP
            if len(named_terms) >= 2 and any(len(term) >= 4 and not term.isdecimal() for term in named_terms):
                lookup = replace(lookup, source_url=active.url)
        if action == "download":
            if named:
                lookup = replace(lookup, kind="download", subject=named[1])
            if active and (not lookup.site or re.match(r"^(?:and|then)\b", question, re.I)):
                lookup = replace(lookup, site=active.title, source_url=active.url)
        result = self._implicit_public_reply(turn, lookup, stage)
        if named and result["status"] == "blocked" and not result.get("links"):
            return Answers._empty("clarification", f"I couldn’t verify a document titled ‘{named[1]}’. Could you confirm its title or give me the publisher’s link?")
        if (result["status"] in {"unknown", "blocked"} and action == "summary"
                and (media := re.search(r"\b(song|album|film|movie|book)\b", question, re.I))):
            label = re.sub(rf"^(?:the )?{media[1]}\s+|\s+{media[1]}$", "", lookup.subject, flags=re.I)
            return Answers._empty("clarification", f"I couldn’t identify the {media[1]} ‘{label}’. Could you give its creator, exact title, or a link?")
        return result

    def _public_candidates(self, lookup, scope):
        roots = public_lookup.site_roots(lookup.site or lookup.subject)
        if lookup.kind == "open" and roots:
            return [{"title": lookup.subject, "url": roots[0]}]
        if lookup.kind == "download" and lookup.fresh and (matches := self._publication_matches(lookup, scope)):
            return matches
        pages = []
        if lookup.source_url:
            pages.append(lookup.source_url)
        pages.extend(roots)
        if lookup.kind == "download" and lookup.require_pdf and re.search(r"\bencyclical\b", lookup.subject, re.I):
            pages = [url for url in pages if urlsplit(url).hostname in {"www.vatican.va", "vatican.va"}] or pages
        links = []
        discovery_deadline = time.monotonic() + 16
        terms = public_lookup.publication_terms(lookup) if lookup.kind == "download" else public_lookup.title_terms(lookup.subject)
        for url in dict.fromkeys(pages):
            try:
                if time.monotonic() >= discovery_deadline:
                    break
                page = PublicDocument.fetch(url, stop=scope.stop, deadline=min(discovery_deadline, time.monotonic() + 8))
            except (InputError, OSError, ValueError):
                continue
            if lookup.kind == "fact":
                links.append({"title": page.label or lookup.site, "url": page.url})
            if not page.markup:
                continue
            for link, _, label in page.markup.anchors:
                if roots and lookup.kind == "download" and urlsplit(link).hostname not in {urlsplit(root).hostname for root in roots}:
                    continue
                overlap = terms & public_lookup.title_terms(title_key(label))
                near = lookup.kind == "download" and bool(roots) and public_lookup.close_publication_title(lookup, label)
                if (overlap or near) and label and link.startswith("https://") and urlsplit(link).path != urlsplit(url).path:
                    links.append({"title": label, "url": link, "relevance": len(overlap) + int(near)})
        links.sort(key=lambda hit: -hit.get("relevance", 0))
        mapped = []
        if lookup.source_url and lookup.kind == "fact":
            try:
                mapped = public_lookup.sitemap_candidates(lookup.source_url, lookup)
            except (InputError, OSError, ValueError, ParseError):
                pass
        if lookup.kind == "download" and links and (roots or any(terms and terms <= public_lookup.title_terms(item["title"]) for item in links)):
            return links
        discovered = public_lookup.discover(lookup, stop=scope.stop)
        return list({item["url"]: item for item in (*mapped[:2], *links[:2], *discovered[:7])}.values())

    def _plot_excerpt(self, scope, records):
        synopsis = records[0]
        plot_terms = set(tokens(" ".join(item["text"] for item in records[1:3]))) - STOP
        excerpts = []
        for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z])", synopsis["text"]):
            lead = re.split(r",\s+(?=(?:determined|hoping|seeking|vowing|forcing|leaving|prompting|trying)\b)", sentence, maxsplit=1)[0]
            for part in dict.fromkeys((sentence, lead)):
                if 8 <= len(part.split()) <= 25 and len(plot_terms & set(tokens(part))) >= 4:
                    excerpts.append(part)
        if not excerpts:
            return None
        excerpt = max(excerpts, key=lambda part: len(plot_terms & set(tokens(part))))
        title = synopsis["source"].removesuffix(" - Wikipedia")
        result = Answers._empty("answered", f"For {title}, the opening synopsis gives this premise. “{excerpt}”")
        result["evidence"] = [self._web_citation(scope, synopsis, excerpt)]
        return result

    @staticmethod
    def _publication_matches(lookup, scope):
        index = next((url for publisher, url in public_lookup.PUBLICATION_INDEXES.items()
                      if publisher in normalized(lookup.subject)), "")
        if not index:
            return []
        try:
            document = PublicDocument.fetch(index, stop=scope.stop, deadline=time.monotonic() + 8)
        except (InputError, OSError, ValueError):
            return []
        if not document.markup:
            return []
        format_name = re.search(r"\b(letter|report|bulletin|statement|release|publication)\b", lookup.subject, re.I)
        dated = {}
        for url, _, title in document.markup.anchors:
            if (urlsplit(url).hostname == urlsplit(document.url).hostname and format_name
                    and re.search(rf"\b{format_name[1]}\b", title, re.I) and (date := public_lookup.date_in(title))):
                dated.setdefault(url, (date, title))
        return [{"title": title, "url": url} for url, (date, title) in
                sorted(dated.items(), key=lambda item: item[1][0], reverse=True)]

    def _implicit_web_action(self, turn, lookup, matches, stage, *, confirmed=False):
        scope = turn.scope
        today = datetime.now(timezone.utc).date()
        deadline = time.monotonic() + (20 if lookup.require_pdf else 30)
        dated = []
        unverified = []
        choices = []
        near_matches = {}
        publishers = {urlsplit(url).hostname for url in public_lookup.site_roots(lookup.site)}
        require_pdf = lookup.require_pdf or bool(re.search(r"\b(?:encyclical|pdf)\b", lookup.subject, re.I))
        for hit in matches[:5]:
            if scope.stop.is_set():
                raise Interrupted("Request was stopped")
            if time.monotonic() > deadline:
                break
            try:
                doc = PublicDocument.fetch(hit["url"], stop=scope.stop, deadline=deadline)
            except (InputError, OSError, ValueError):
                unverified.append(hit)
                continue
            title = doc.label or hit["title"]
            if lookup.kind == "open":
                if (urlsplit(doc.url).hostname or "").endswith(".wikipedia.org"):
                    official = [url for url, _, label in doc.markup.anchors if
                                label.casefold() in {"official website", "official site"} and url.startswith("https://")] if doc.markup else []
                    if len(set(official)) != 1:
                        continue
                    try:
                        doc = PublicDocument.fetch(official[0], stop=scope.stop, deadline=deadline)
                    except (InputError, OSError, ValueError):
                        continue
                    title = doc.label or hit["title"]
                source = WebSource(title, doc.url)
                turn.web_context = WebContext((source,), source)
                result = Answers._empty("answered", f"I found {title}. Use the link to open it in your browser.")
                result["links"] = [{"title": "Open " + title, "url": doc.url}]
                record = supplied_record("", title, title, kind="external", url=doc.url)
                result["evidence"] = [self._web_citation(scope, record, title)]
                return result
            if not lookup.fresh:
                terms = public_lookup.publication_terms(lookup)
                title_text = title + " " + hit["title"] + " " + urlsplit(doc.url).path
                official = urlsplit(doc.url).hostname in publishers
                if publishers and not official:
                    continue
                if confirmed or (terms and terms <= public_lookup.title_terms(title_key(title_text))):
                    if (doc.markup and re.search(r"\bpastoral letter\b", lookup.subject, re.I)
                            and not re.search(r"\b(?:pastoral letter|letter from the prelate)\b", title_text + " " + doc.prose[:3500], re.I)):
                        continue
                    return self._save_lookup_document(turn, stage, title, doc, deadline, require_pdf=require_pdf)
                if official and (public_lookup.close_publication_title(lookup, title)
                                 or public_lookup.close_publication_title(lookup, hit["title"])):
                    near_matches.setdefault(title_key(title), (title, doc))
                if terms & public_lookup.title_terms(title_text):
                    choices.append(WebSource(hit["title"], doc.url))
                continue
            if not re.search(r"\b(?:letters? and|category|archive|index)\b", hit["title"], re.I):
                date = public_lookup.date_in(title) or public_lookup.date_in(hit["title"]) or public_lookup.date_in(doc.url)
                if date and date <= today and doc.suffix in {".pdf", ".html"}:
                    dated.append((date, hit["title"], doc))
        if len(near_matches) == 1:
            title, doc = next(iter(near_matches.values()))
            return self._save_lookup_document(turn, stage, title, doc, deadline, require_pdf=require_pdf)
        if dated:
            date, title, doc = max(dated, key=lambda item: item[0])
            newer = [hit for hit in unverified if (day := public_lookup.date_in(hit["title"])) and date < day <= today]
            if not newer:
                saved = self._save_lookup_document(turn, stage, title, doc, deadline, require_pdf=require_pdf)
                if saved["status"] == "answered":
                    saved["answer"] = f"The most recent dated match I could verify was {date:%d %B %Y}. " + saved["answer"]
                return saved
        if choices:
            turn.web_context = WebContext(tuple(choices[:5]))
            turn.pending_web_question = turn.question
            result = Answers._empty("clarification", "Which title did you mean? I found these possible matches.")
            result["links"] = turn.web_context.links()
            return result
        answer = ("I couldn’t verify and download the latest publication. Here are the closest public links I found."
                  if lookup.kind == "download" else "I couldn’t verify the website. Here are the closest public links I found.")
        result = Answers._empty("blocked", answer if matches else "I couldn’t find a relevant public source for this request.")
        result["links"] = [{"title": hit["title"], "url": hit["url"]} for hit in matches[:4]]
        return result

    def _save_lookup_document(self, turn, stage, title, document, deadline, *, require_pdf=False):
        source = WebSource(title, document.url)
        if document.markup:
            for url in public_lookup.dated_pdf_links(document.markup, title)[:3]:
                if time.monotonic() >= deadline:
                    break
                try:
                    pdf = PublicDocument.fetch(url, stop=turn.scope.stop, deadline=deadline, limit=MAX_FILE)
                except (InputError, OSError, ValueError):
                    continue
                if pdf.suffix == ".pdf" and pdf.raw.startswith(b"%PDF-"):
                    document = pdf
                    break
        if require_pdf and document.suffix != ".pdf":
            turn.web_context = WebContext((source,), source)
            result = Answers._empty("blocked", f"I verified the publisher’s page for {title}, but couldn’t retrieve its PDF.")
            result["links"] = [{"title": "Open the publisher’s page", "url": source.url}]
            return result
        return self._public_document_reply(turn, stage, "download", WebContext((source,), source), source, document=document)

    def _requested_web(self, turn, mixed, stage):
        question, scope = turn.continued_question or turn.question, turn.scope
        urls = list(dict.fromkeys(link.rstrip(".,;)]}") for link in mail.HTTPS_LINK.findall(question)))[:3]
        search = re.search(r"\b(?:search|look up|research|find)\b.+?\b(?:web|online|internet)\b|"
                           r"^(?:please |could you )?(?:look up|research|search for)\b", question, re.I)
        if not urls and not search:
            return None
        turn.web_context = WebContext()
        if not scope.allow_web:
            return Answers._empty("blocked", "Public web access is disabled for this request.")
        if not urls and re.search(r"\b(?:about|on|of|for|by|the|from)[.!?]*$", question, re.I):
            return Answers._empty("clarification", "What topic should I search for?")
        stage("reading_web")
        resolved_title = ""
        source_question = question
        explicit = bool(urls)
        titles = {}
        if not urls:
            subject = re.sub(r"^.*?\b(?:web|online|internet)\b[ ,:]*", "", question, flags=re.I)
            subject = re.sub(r"^(?:please )?(?:(?:search|look up|research|find) )?(?:for )?(?:information )?"
                             r"(?:(?:regarding|about|on) )?(?:the )?(?:document |paper |article |pdf )?", "", subject, flags=re.I).strip(" .?!\"“”")
            if not subject:
                subject = question
            if re.search(r"\b(?:new|recent|latest)\b.*\bdeclaration\b", subject, re.I) and re.search(r"\b(?:vatican|holy see)\b", subject, re.I):
                try:
                    candidate = vatican_declaration(subject)
                except (InputError, OSError, ValueError):
                    candidate = None
                if candidate:
                    title, url, index, digest = candidate
                    heading = re.split(r"\s+on\s+|\s+\(", re.sub(r"^declaration\s+", "", title, flags=re.I), maxsplit=1, flags=re.I)[0]
                    turn.web_context = WebContext((WebSource(title, url, heading),))
                    result = Answers._empty("clarification", f"The closest match I found in the Vatican’s official index is {title}. Did you mean that declaration, or one with a more recent date?")
                    record = supplied_record("", "Vatican doctrinal documents index", title, kind="external", url=index)
                    record.update(locator="declaration title and date", digest=digest)
                    item = scope.add([record])[0]
                    result["evidence"] = [{**public_evidence(item["evidence_id"], record), "quotes": [title]}]
                    result["links"] = [{"title": "Open the official declaration", "url": url}]
                    return result
            with self.lock:
                active = self.open_pdfs.get(turn.conversation)
            terms = set(tokens(subject)) - STOP
            if active and active.web_url:
                slug = Path(urlsplit(active.web_url).path).stem
                title_terms = set(tokens(re.sub(r"[^A-Za-z]+", " ", slug))) - STOP
                if title_terms and (ACTIVE_DOCUMENT.search(subject) or any(len(term) >= 6 for term in terms & title_terms)):
                    urls = [active.web_url]
                    if title_terms - terms:
                        resolved_title = " ".join(word.capitalize() for word in re.findall(r"[a-zA-Z]+", slug))
                        described_title = re.split(r"[,;]|\b(?:and|then)\s+(?:tell|explain|summarize|find|compare|check|report)\b",
                                                   subject, maxsplit=1, flags=re.I)[0].strip()
                        if described_title:
                            source_question = question.replace(described_title, resolved_title, 1)
            if not urls:
                try:
                    matches = web_search(subject)
                except (InputError, OSError, ValueError) as exc:
                    return Answers._empty("blocked", f"Web search didn’t complete. {response_error(exc)}")
                exact = [item for item in matches if terms and terms.issubset(set(tokens(item.get("title", ""))))]
                if re.search(r"\b(?:document|paper|article|pdf)\b", question, re.I) and not exact:
                    return Answers._empty("clarification", "I couldn’t match that document title. What is the exact title or public link?")
                titles = {item["url"]: item.get("title", "") for item in (exact or matches)[:3] if item.get("url", "").startswith("https://")}
                urls = list(titles)
        evidence, canonical = [], set()
        sources = {}
        for url in urls:
            if scope.stop.is_set():
                raise Interrupted("Request was stopped")
            try:
                found = evidence_for_public_page(url, source_question)
            except (InputError, OSError, ValueError):
                continue
            for item in found:
                if not (item.get("url", "").startswith("https://") and item.get("kind") == "external" and item["text"].strip()):
                    continue
                canonical.add(item["url"])
                evidence.append(item)
                title = titles.get(url) or item.get("web_title") or urlsplit(item["url"]).hostname or item["url"]
                sources.setdefault(item["url"], WebSource(str(title).strip()[:180], item["url"]))
        if not evidence:
            return Answers._empty("blocked", "I found no readable evidence at the requested web source.")
        turn.web_context = WebContext(tuple(sources.values()))
        return evidence, canonical if explicit and len(urls) == 1 else set(), resolved_title, source_question

    @staticmethod
    def _explicit_page_title(scope, question, records, urls):
        if len(urls) != 1 or not re.search(r"\btitle and (?:main )?(?:topic|subject)(?: of the (?:document|page|article))?[.!?]*$", question, re.I):
            return None
        for record in records:
            if record.get("url") not in urls or record.get("kind") != "external":
                continue
            lines = [line.strip() for line in record["text"].splitlines() if line.strip()]
            for n, line in enumerate(lines[:70]):
                if line not in {"ENCYCLICAL LETTER", "DECLARATION", "APOSTOLIC EXHORTATION", "APOSTOLIC LETTER"} or n + 1 >= len(lines):
                    continue
                title = lines[n + 1]
                if not title.isupper() or not 5 <= len(title) <= 100:
                    continue
                for k in range(n + 2, min(n + 13, len(lines))):
                    if not lines[k].startswith("ON ") or not lines[k].isupper() or len(lines[k]) > 130:
                        continue
                    topic = [lines[k]]
                    for continuation in lines[k + 1:k + 3]:
                        if not continuation.isupper() or not 8 <= len(continuation) <= 110 or continuation.startswith(("[", "CHAPTER ", "INTRODUCTION")):
                            break
                        topic.append(continuation)
                    topic_text = " ".join(topic)[3:].lower().rstrip(".")
                    message = f"The title is {title.title()}. Its stated topic is {topic_text}."
                    result = Answers._empty("answered", message)
                    item = scope.add([record])[0]
                    result["evidence"] = [{**public_evidence(item["evidence_id"], record), "quotes": [title, *topic]}]
                    return result
        return None

    def _recent_github_destination(self, turn):
        with self.lock:
            return next((job.result for job in reversed(self.jobs.values()) if job.conversation == turn.conversation
                         and job.stage == "completed" and (job.result.get("github_repository")
                         or job.result.get("github_publication", {}).get("verified"))), None)

    def _open_github_repository(self, turn):
        prior = self._recent_github_destination(turn)
        if prior:
            published = prior.get("github_publication", {})
            repository = (prior.get("github_repository") or published).get("repository", "")
            if github_destination(repository):
                result = Answers._empty("local", f"Here’s the GitHub repository {repository}.")
                result["links"] = [{"title": f"Open {repository} on GitHub", "url": f"https://github.com/{repository}"}]
                if published.get("verified"):
                    result["links"].append({"title": f"Open verified {published['path']}", "url": published["url"]})
                return result
        login = self.github.login()
        if login and not re.search(r"\b(repo|repository)\b", turn.question, re.I):
            result = Answers._empty("local", f"Here’s your GitHub account, {login}.")
            result["links"] = [{"title": "Open your GitHub account", "url": f"https://github.com/{login}"}]
            return result
        return Answers._empty("clarification", "Which GitHub repository should I open? Give me its name or URL.")

    def _reading_lab_followup(self, turn, history):
        question = turn.question
        if teaching.CREATE_TEACHING.search(question) or not re.search(
            r"\b(?:which|what|where)\b[^.!?]{0,120}\b(?:paper|reading|lab|assignment|preprint)\b", question, re.I
        ) or not re.search(r"\b(?:assign\w*|lab|assignment|syllabus)\b", question, re.I):
            return None
        draft = next((row["teaching_source"] for row in reversed(history)
                      if row.get("teaching_source") and row.get("collection") == turn.scope.collection), None)
        if not draft:
            return None
        repository = self._open_github_repository(turn) if GITHUB_RECENT.match(question) else None
        links = list(repository.get("links", [])) if repository else []
        terms = teaching.reading_terms(question) - STOP - {"paper", "network", "networks", "research", "arxiv",
                                                            "which", "assigned", "lab", "assignment", "pdf"}
        ranked = [(len(terms & teaching.reading_terms(reading.get("topic", ""))), index, reading)
                  for index, reading in enumerate(draft.get("readings", []), 1) if reading.get("lab_task")]
        score = max((item[0] for item in ranked), default=0)
        best = [item for item in ranked if item[0] == score] if score else []
        prefix = ""
        if repository:
            prefix = (repository["answer"] if links else "This conversation has no verified GitHub repository for the syllabus.") + " "
        if len(best) != 1:
            result = Answers._empty("answered" if links else "unknown",
                                    prefix + "I couldn’t verify a single assigned paper for that lab in the current syllabus.")
            result["links"] = links
            return result
        _, index, reading = best[0]
        marker = f"Reading lab {index}"
        artifact = draft.get("artifact") or {}
        locator = marker
        if artifact.get("name", "").lower().endswith(".pdf"):
            try:
                from pypdf import PdfReader

                raw = checked_read(self.artifact(artifact["id"], artifact["name"]))
                if sha(raw) == artifact["sha256"]:
                    for page, content in enumerate(PdfReader(io.BytesIO(raw)).pages, 1):
                        if marker in (content.extract_text() or ""):
                            locator = f"page {page}, {marker}"
                            break
            except (InputError, OSError, PyPdfError):
                pass
        result = Answers._empty("answered", prefix + f"The assigned paper is {reading['title']} by {reading['authors']}. "
                                f"The assignment appears in {locator}. {reading['lab_task']}")
        record = supplied_record("", artifact.get("name", "Syllabus draft"), draft["text"])
        record.update(locator=locator, digest=artifact.get("sha256") or record["digest"])
        citation = self._web_citation(turn.scope, record, reading["title"])
        citation["quotes"].append(reading["lab_task"])
        result["evidence"] = [citation]
        result["links"] = [*links, {"title": "Open the assigned arXiv preprint", "url": reading["url"]}]
        if artifact:
            result["artifacts"] = [artifact]
        return result

    def _latest_infographic(self, turn):
        with self.lock:
            return next((job.result["paper_infographic"] for job in reversed(self.jobs.values())
                         if job.conversation == turn.conversation and job.scope.collection == turn.scope.collection
                         and job.stage == "completed" and job.result.get("paper_infographic")), None)

    def _publish_generated_artifact(self, turn, stage, question, history=()):
        pending = turn.pending_artifact_publication
        turn.pending_artifact_publication = None
        if GITHUB_WRITE_NEGATION.search(question):
            return None
        request = artifact_publication(question, pending=bool(pending))
        if request is None:
            if not pending:
                return None
            reply = re.fullmatch(r"(?:use|call it|(?:the )?(?:repository|repo)(?: name)? is(?: named| called)?)\s+(.+)",
                                 question.strip(), re.I)
            target = github_destination(question) or (repository_slug(reply[1]) if reply else "")
            if not target:
                turn.pending_artifact_publication = pending
                return None
            request = {**pending, "target": target, "name": target}
        if (pending and ARTIFACT_REFERENCE.fullmatch(request["reference"])
                and ("pdf" not in tokens(request["reference"]) or Path(pending["artifact"]["name"]).suffix.lower() == ".pdf")):
            request["artifact"] = pending["artifact"]
        produced = None
        if teaching.CREATE_TEACHING.search(question) and curriculum.curriculum_intent(question) in {"syllabus", "materials"}:
            require_pdf = "pdf" in tokens(request["reference"])
            produced = self._curriculum_reply(turn, stage, history, require_pdf=require_pdf)
            if produced is None:
                return Answers._empty("clarification", "Select the curriculum and give the course code so I can prepare and publish the syllabus.")
            if produced["status"] != "answered":
                return produced
            extension = ".pdf" if require_pdf or teaching.PDF_OUTPUT.search(question) else ".md"
            item = next((artifact for artifact in produced["artifacts"]
                         if Path(artifact["name"]).suffix.lower() == extension and artifact.get("generated")), None)
            if item is None:
                produced["answer"] += " The requested format is unavailable for the GitHub commit."
                produced["status"] = "blocked"
                return produced
        elif request.get("artifact"):
            item = request["artifact"]
        else:
            item, ambiguous = self._resolve_generated_artifact(turn, request["reference"])
            if not item:
                if not ambiguous and re.fullmatch(r"(?:it|that|this)", request["reference"], re.I):
                    return None
                detail = "I found more than one matching file." if ambiguous else "I couldn’t find the requested generated file in this conversation."
                return Answers._empty("clarification", detail + " Which generated filename should I publish?")
        if not request["target"] and not request["name"]:
            turn.pending_artifact_publication = {**request, "artifact": item}
            clarification = Answers._empty("clarification", f"Which GitHub repository should receive {item['name']}?")
            if produced is None:
                return clarification
            produced["answer"] += " " + clarification["answer"]
            produced["status"] = clarification["status"]
            return produced
        creation = {"name": request["name"] or request["target"], "upload": True} if request["create"] else None
        publication = self._publish_website(turn, stage, question, creation, target=request["target"], generated=item)
        if publication.get("repository_collision"):
            turn.pending_artifact_publication = {**request, "artifact": item}
        if produced is None:
            return publication
        produced["answer"] += " " + publication["answer"]
        produced["status"] = publication["status"]
        produced["links"] = produced.get("links", []) + publication.get("links", [])
        for key in ("github_repository", "github_publication"):
            if key in publication:
                produced[key] = publication[key]
        return produced

    def _resolve_generated_artifact(self, turn, reference):
        with self.lock:
            candidates = [
                [item for item in job.result.get("artifacts", []) if item.get("generated")]
                for job in reversed(self.jobs.values())
                if job.conversation == turn.conversation and job.scope.collection == turn.scope.collection
                and job.stage == "completed" and job.result.get("status") != "farewell"
            ]
        recent = [items for items in candidates if items]
        if not recent:
            return None, False
        code = set(curriculum.codes(reference))
        usable = [item for items in recent for item in items
                  if not code or code.intersection(curriculum.codes(item["name"]))]
        extensions = set(tokens(reference)) & {"pdf", "pptx", "md", "html", "csv"}
        if extensions:
            usable = [item for item in usable if Path(item["name"]).suffix.lower().lstrip(".") in extensions]
        folded = normalized(reference)
        exact = next((item for item in usable if normalized(item["name"]) in folded), None)
        if exact:
            return exact, False
        generic = {"artifact", "file", "generated", "created", "made", "draft", "sample", "teaching",
                   "just", "you", "your", "it", "that", "this", "there"}
        aliases = {"outline": "syllabus", "slides": "pptx", "powerpoint": "pptx", "deck": "pptx"}
        words = {aliases.get(term, term) for term in tokens(reference) if term not in STOP | generic and not term.isdigit()}
        words -= {letter.lower() for item in code for letter in item.split()[:1]}
        if not words:
            active = recent[0] if not code else next(([item for item in items if item in usable]
                                                       for items in recent if any(item in usable for item in items)), [])
            return (active[0], False) if len(active) == 1 else (None, len(active) > 1)
        scored = {}
        for item in usable:
            name = item["name"]
            terms = {aliases.get(term, term) for term in tokens(name)}
            points = len(words & terms)
            if points:
                scored.setdefault(normalized(name), (points, item))
        if not scored:
            return None, False
        highest = max(score for score, _ in scored.values())
        matches = [item for score, item in scored.values() if score == highest]
        return (matches[0], False) if len(matches) == 1 else (None, True)

    def _publish_website(self, turn, stage, question, creation=None, *, website=None, infographic=False,
                         target="", same=False, generated=None):
        asset = generated["name"] if generated else "infographic" if infographic else "website"
        login = self.github.login()
        if not login:
            return Answers._empty("clarification", "Connect your account in VoicePi’s GitHub setup first.")
        visual = infographic if isinstance(infographic, dict) else None
        if infographic and visual is None:
            visual = turn.pending_infographic_visual or self._latest_infographic(turn)
        destination_receipt = self._recent_github_destination(turn) if same else None
        if creation:
            repository = creation["name"].rstrip(".").removesuffix(".git")
            if "/" not in repository:
                repository = f"{login}/{repository}" if repository else ""
        else:
            repository = github_destination(question)
            if not repository and target:
                repository = target if "/" in target else f"{login}/{target}"
            if not repository and destination_receipt:
                repository = (destination_receipt.get("github_repository") or destination_receipt["github_publication"])["repository"]
        if not repository and not (creation and infographic):
            if infographic:
                turn.pending_infographic_publication = True
                turn.pending_infographic_visual = visual
                return Answers._empty("clarification", f"Which repository on {login}’s GitHub account should receive the infographic? "
                                      "Give its name, or explicitly ask me to create a new private repository.")
            return Answers._empty("clarification", "Which GitHub repository should I use? Include it as owner/repository.")
        upload = not creation or bool(creation["upload"])
        if upload:
            if generated:
                item = generated
            elif infographic:
                if visual is None:
                    return Answers._empty("clarification", "Create the infographic in this conversation first.")
                item = next((artifact for artifact in visual["artifacts"]
                             if Path(artifact["name"]).suffix.lower() == ".html"), None)
                if item is None:
                    return Answers._empty("clarification", "I couldn’t find the HTML infographic from this conversation.")
            elif website is None:
                with self.lock:
                    prior = next((job for job in reversed(self.jobs.values()) if job.conversation == turn.conversation
                                  and job.stage == "completed" and job.result.get("mail_menu_site")), None)
                if prior is None:
                    return Answers._empty("clarification", "Create the website in this conversation first.")
                website = prior.mail_assets[0]
            try:
                if infographic or generated:
                    path = self.artifact(item["id"], item["name"])
                    asset_root = self.artifacts
                else:
                    path, item = website
                    asset_root = self.mail_files
                if path.resolve() != path or not path.is_relative_to(asset_root):
                    raise InputError(f"The saved {asset} is unavailable.")
                raw = checked_read(path)
                if sha(raw) != item["sha256"]:
                    raise InputError(f"The saved {asset}’s checksum has changed.")
                if infographic and not repository:
                    repository = f"{login}/{infographic_slug(item['name'], item['sha256'])}"
            except (InputError, OSError) as exc:
                return Answers._empty("blocked", f"I couldn’t read the saved {asset}. {response_error(exc)}")
        created_repository = None
        if creation:
            stage("creating_github_repository")
            try:
                created_repository = self.github.create_repository(repository, turn.scope.stop)
            except (InputError, OSError) as exc:
                return Answers._empty("blocked", f"I couldn’t create the repository. {response_error(exc)}")
            created_name = created_repository["repository"]
            repository_answer = (f"I created the private repository {created_name}."
                                 if created_repository["created"] else f"The private repository {created_name} already exists.")
            repository_link = {"title":"Open the GitHub repository","url":created_repository["url"]}
            if generated and not created_repository["created"] and re.search(
                    r"\bif\b[^.!?]{0,70}\b(?:already )?exists?\b[^.!?]{0,85}\b(?:ask|confirm|fresh name)\b", question, re.I):
                result = Answers._empty("clarification", repository_answer + " Which new repository name should I use?")
                result.update(repository_collision=True, links=[repository_link])
                return result
            if not upload:
                result = Answers._empty("local", repository_answer)
                result["links"] = [repository_link]
                result["github_repository"] = created_repository
                return result
        stage("publishing_github_file" if generated else "publishing_infographic" if infographic else "publishing_website")
        try:
            replace_existing = bool(re.search(r"\breplace\s+(?:the\s+)?(?:existing\s+)?index\.html\b",
                                              question, re.I))
            file_options = {}
            if infographic and not creation and not replace_existing:
                previous = (destination_receipt or {}).get("github_publication", {})
                replay = (previous.get("verified") and previous.get("source_sha256") == item["sha256"]
                          and previous.get("repository", "").casefold() == repository.casefold())
                file_options["filename"] = (previous["path"] if replay
                                            else infographic_slug(item["name"], item["sha256"]) + ".html")
            if generated:
                receipt = self.github.publish_file(repository, item["name"], raw, turn.scope.stop,
                                                   require_private=bool(creation))
            else:
                receipt = self.github.publish_site(repository, raw, turn.scope.stop, replace_existing=replace_existing,
                                                   require_private=bool(creation), **file_options)
        except (InputError, OSError) as exc:
            answer = f"I couldn’t commit the {asset} to {repository}. {response_error(exc)}"
            if created_repository:
                result = Answers._empty("blocked", repository_answer + " " + answer)
                result["links"] = [repository_link]
                result["github_repository"] = created_repository
                return result
            return Answers._empty("blocked", answer)
        if receipt["existing"]:
            answer = f"The same {asset} is already in {receipt['repository']}."
        elif receipt["verified"]:
            answer = f"I committed the {asset} to {receipt['repository']} and verified {receipt['path']}."
        else:
            answer = f"GitHub returned commit {receipt['commit'][:12]}. I couldn’t verify the committed file."
        if generated and receipt.get("committed_sha256") and re.search(r"\bsha[\s-]*256\b", question, re.I):
            answer += f" Matching SHA-256 is {receipt['committed_sha256']}."
        result = Answers._empty("local" if receipt["verified"] else "blocked", answer)
        result["links"] = [{"title":f"Open {receipt['path']} on GitHub","url":receipt["url"]}]
        result["github_publication"] = {**receipt,"source_sha256":item["sha256"]}
        if created_repository:
            result["answer"] = repository_answer + " " + answer
            result["github_repository"] = created_repository
            result["links"].append(repository_link)
        return result

    def _mail_menu_site(self, turn, stage, identity):
        question, scope = turn.question, turn.scope
        site_request = SITE_REQUEST.search(question)
        if not ((requests_gmail(question) or turn.menu_mail_subject) and site_request
                and re.search(r"\bmenu\b", question, re.I)):
            return None
        if not scope.allow_mail:
            return Answers._empty("blocked", "Gmail reads are disabled for this request.")
        if match := gmail_subject(question):
            subject = (match[1] or match[2]).strip()
        else:
            subject = turn.menu_mail_subject
        if not subject:
            return Answers._empty("clarification", "What is the subject of the Gmail message with the menu workbook?")
        try:
            stage("finding_mail_attachments")
            mailbox = self.gmail if self.gmail.connected() else mail
            candidates = [item for item in mailbox.search_subject(subject) if normalized(item["subject"]) == normalized(subject)]
            if not candidates:
                return Answers._empty("unknown", f"I couldn’t find an inbox message with the subject {subject!r}.")
            if len(candidates) != 1:
                return Answers._empty("clarification", f"I found several inbox messages with subject {subject!r}. Which email should I use?")
            selected = candidates[0]
            message, raw_message = mailbox.get_message(selected["uid"], selected["uid_validity"])
            books = [(name, part) for name, part in mail.attachments(message) if Path(name).suffix.casefold() == ".xlsx"]
            if not books:
                return Answers._empty("unknown", "I couldn’t find an attached Excel menu workbook in that message.")
            if len(books) != 1:
                named = [book for book in books if normalized(book[0]) in normalized(question)]
                if len(named) != 1:
                    return Answers._empty("clarification", "That message contains several Excel workbooks. Include the menu workbook’s filename in the request.")
                books = named
            filename, part = books[0]
            raw = part.get_payload(decode=True)
            if not isinstance(raw, bytes) or len(raw) > MAX_FILE:
                raise InputError("The menu workbook is unavailable or exceeds the size limit.")
            stage("building_menu_site")
            sections = menu_sections(filename, raw, scope.stop)
            if not sections:
                return Answers._empty("unknown", "I couldn’t identify a menu schedule with weekday headers and meal rows in that workbook.")
            title_match = re.search(r"\b(?:featuring|showcasing|for|based\s+on)\s+(?:the\s+)?"
                                    r"(?:attachment\s+)?([^.!?]{1,95}?\bmenu)\b",
                                    question[site_request.end():], re.I)
            title = title_match[1].strip() if title_match else Path(filename).stem.replace("-", " ")
            title = title[:100]
            html = render_menu(title, filename, sections)
            if scope.stop.is_set():
                raise Interrupted("Request was stopped")
            turn.mail_assets = tuple(self._save_mail_attachments(identity, [("Menu website.html", html)]))
        except (InputError, OSError, ParseError, ValueError, zipfile.BadZipFile) as exc:
            return Answers._empty("blocked", f"I couldn’t build the menu website from that email. {response_error(exc)}")
        result = Answers._empty("local", f"I created a website from the menu workbook, with {len(sections)} menu sections. "
                                "You can preview it here or download the HTML file.")
        _, item = turn.mail_assets[0]
        item["preview_key"] = identifier()
        public = {key: value for key, value in item.items() if key != "preview_key"}
        public["preview_url"] = item["url"] + "?preview=" + item["preview_key"]
        result["artifacts"] = [public]
        digest = sha(raw)
        for section in sections[:12]:
            _, _, _, entries = section.days[0]
            _, ref, body = entries[0]
            result["evidence"].append(self._observed_citation(scope, filename, f"{section.sheet.strip()}!{ref}", body, digest))
        result["mail_menu_site"] = {
            "subject": selected["subject"], "message_sha256": sha(raw_message), "source": filename, "source_sha256": digest,
            "sections": len(sections), "days": sum(len(section.days) for section in sections),
            "menu_entries": sum(len(entries) for section in sections for _, _, _, entries in section.days),
        }
        return result

    def _mail_workbook_reply(self, turn, stage, identity):
        question, scope = turn.question, turn.scope
        if not (requests_gmail(question) and EXCEL_REQUEST.search(question)) or requested_zip(question):
            return None
        if not scope.allow_mail:
            return Answers._empty("blocked", "Gmail reads are disabled for this request.")
        rank = DONATION_RANKING.search(question)
        if not rank and not re.search(r"\b(?:download|save|get|retrieve)\b", question, re.I):
            return None
        match = gmail_subject(question)
        if not match:
            return Answers._empty("clarification", "What is the subject of the email with the Excel attachments?")
        subject = (match[1] or match[2]).strip()
        stage("finding_mail_attachments")
        try:
            mailbox = self.gmail if self.gmail.connected() else mail
            candidates = [item for item in mailbox.search_subject(subject) if normalized(item["subject"]) == normalized(subject)]
            if not candidates:
                return Answers._empty("unknown", f"I couldn’t find an inbox message with the subject {subject!r}.")
            if len(candidates) != 1:
                return Answers._empty("clarification", f"I found several inbox messages with subject {subject!r}. Which email should I use?")
            selected = candidates[0]
            message, raw_message = mailbox.get_message(selected["uid"], selected["uid_validity"])
            files = [(name, part) for name, part in mail.attachments(message) if Path(name).suffix.lower() in {".xlsx", ".xls"}]
            count = re.search(r"\b(one|two|three|four|five|[1-9]\d?)\s+(?:excel|workbooks?|spreadsheets?|xlsx|xls)\b", question, re.I)
            if count:
                amount = count[1].lower()
                expected = int(amount) if amount.isdecimal() else ("one", "two", "three", "four", "five").index(amount) + 1
                if len(files) != expected:
                    return Answers._empty("clarification", f"I found {len(files)} Excel attachments in that email. Which files should I use?")
            if not files:
                return Answers._empty("unknown", f"The email with subject {subject!r} has no attached Excel files.")
            if len(files) > 20:
                return Answers._empty("clarification", "That email has more than 20 Excel attachments. Which workbooks should I use?")
            stage("saving_mail_attachments")
            books = []
            for name, part in files:
                if scope.stop.is_set():
                    raise Interrupted("Request was stopped")
                raw = part.get_payload(decode=True)
                if not isinstance(raw, bytes) or not raw:
                    raise InputError("Gmail returned an empty Excel attachment.")
                if len(name) > 220 or any(char in name for char in '/\\<>:"|?*') or any(ord(char) < 32 for char in name):
                    raise InputError("An attachment has an unsupported filename.")
                books.append((name, raw))
            assets = self._save_mail_attachments(identity, books)
            turn.mail_assets = tuple(assets)
        except (InputError, OSError) as exc:
            return Answers._empty("blocked", f"I couldn’t retrieve the Excel attachments from Gmail. {response_error(exc)}")
        result = Answers._empty("answered", f"I downloaded {len(assets)} Excel attachments from “{selected['subject']}.”")
        result["artifacts"] = [metadata for _, metadata in assets]
        result["gmail_workbooks"] = {"subject":selected["subject"], "message_sha256":sha(raw_message),
                                     "attachment_count":len(assets)}
        if rank:
            stage("calculating_workbook_totals")
            self._rank_mail_donations(turn, books, result)
        return result

    def _mail_exam_reply(self, turn, stage, identity, targets=()):
        question, scope = turn.question, turn.scope
        exam = bool(EXAM_REQUEST.search(question))
        gmail = requests_gmail(question)
        subject = mail_selection_subject(question)
        selected = turn.exam_mail_selection
        if exam:
            if not (gmail or turn.exam_mail_subject or selected) or requested_zip(question):
                return None
            if gmail:
                match = gmail_subject(question)
                subject = (match[1] or match[2]).strip() if match else ""
            else:
                subject = turn.exam_mail_subject
        elif not subject:
            return None
        if not scope.allow_mail:
            return Answers._empty("blocked", "Gmail reads are disabled for this request.")
        if not subject and not selected:
            return Answers._empty("clarification", "What is the subject of the Gmail message containing the exam sources?")
        try:
            mailbox = self.gmail if self.gmail.connected() else mail
            stage("finding_mail_attachments")
            if selected is None:
                matches = exam_mail_matches(mailbox, subject)
                if not matches:
                    return Answers._empty("unknown", f"I couldn’t find an inbox message with the subject {subject!r}.")
                if len(matches) != 1:
                    return Answers._empty("clarification", "Several inbox messages match that subject. Which message should I use?")
                selected = matches[0]
            turn.exam_mail_subject = selected["subject"]
            turn.exam_mail_selection = selected
            if not exam:
                return Answers._empty("answered", f"I found the Gmail message “{selected['subject']}.”")
            if scope.stop.is_set():
                raise Interrupted("Request was stopped")
            message, raw = mailbox.get_message(selected["uid"], selected["uid_validity"])
            parts = [item for item in mail.attachments(message) if Path(item[0]).suffix.casefold() == ".pdf"]
            if not parts:
                return Answers._empty("unknown", "The selected Gmail message has no attached PDFs.")
            if len(parts) > 10:
                return Answers._empty("clarification", "The message has more than ten PDF attachments. Which files should I use for the exam?")
            if len({name.casefold() for name, _ in parts}) != len(parts):
                return Answers._empty("clarification", "Some attachments have the same filename. Upload the PDFs you want me to use in Sources.")
            files = []
            for filename, part in parts:
                if len(filename) > 220 or any(char in filename for char in '/\\<>:"|?*') or any(ord(char) < 32 for char in filename):
                    raise InputError("An attachment has an unsupported filename.")
                data = part.get_payload(decode=True)
                if not isinstance(data, bytes) or not data.startswith(b"%PDF-"):
                    raise InputError("Gmail returned an attachment without PDF content.")
                files.append((filename, data))
            stage("saving_mail_attachments")
            turn.mail_assets = tuple(self._save_mail_attachments(identity, files))
        except (InputError, OSError) as exc:
            return Answers._empty("blocked", f"I couldn’t use the selected Gmail attachments. {response_error(exc)}")
        result = Answers._empty("answered", f"I downloaded {len(files)} PDF attachments from “{selected['subject']}.”")
        result["artifacts"] = [item for _, item in turn.mail_assets]
        stage("building_mock_exam")
        questions, sources = assemble_exam(files, scope.stop)
        if questions:
            turn.mail_exam = Exam(selected["subject"], tuple(questions), turn.mail_assets)
            result["answer"] += f" The {len(questions)}-question mock exam and its answer key are below."
            result["mock_exam"] = [{"title":item.title,"question":item.question,"answer":item.answer,"source":name,"page":item.page}
                                   for name, item in questions]
            digests = {item["name"]:item["sha256"] for _, item in turn.mail_assets}
            for name, item in questions:
                result["evidence"].append(self._observed_citation(scope, name, item.page, item.evidence, digests[name]))
            if any(not item["questions"] for item in sources):
                result["answer"] += " Some PDFs had no extractable question and answer material."
        else:
            result["answer"] += " I couldn’t verify enough text to build questions with an answer key."
        result["mail_exam"] = {"subject":selected["subject"],"message_sha256":sha(raw),"attachment_count":len(files),
                               "question_count":len(questions),"source_coverage":sources}
        if questions and targets:
            exported = self._mail_exam_pdf_reply(turn, stage, identity, targets)
            result["answer"] += " " + exported["answer"]
            result["artifacts"].extend(exported["artifacts"])
            if "mail_exam_export" in exported:
                result["mail_exam_export"] = exported["mail_exam_export"]
        return result

    def _mail_exam_pdf_reply(self, turn, stage, identity, targets):
        with self.lock:
            exam = turn.mail_exam or self.open_mail_exams.get(turn.conversation)
        if exam is None:
            return Answers._empty("clarification", "Create a mock exam in this conversation first.")
        cached = {}
        for path, item in exam.pdfs:
            job = item["url"].split("/")[-2]
            try:
                if self.get_job(job, turn.conversation).stage == "completed" and sha(checked_read(path)) == item["sha256"]:
                    cached[item["name"]] = (path, item)
            except (InputError, OSError):
                continue
        missing = tuple(kind for kind in targets if PDF_NAMES[kind] not in cached)
        if not missing:
            result = Answers._empty("local", "Here are the download links." if len(targets) > 1 else "Here’s the download link.")
            result["artifacts"] = [cached[PDF_NAMES[kind]][1] for kind in targets]
            result["exam_pdf_links"] = {"targets": targets, "reused": True}
            return result
        stage("exporting_mock_exam")
        files = {}
        used = {name for name, _ in exam.questions}
        try:
            for path, item in exam.assets:
                if item["name"] not in used:
                    continue
                if path.resolve() != path or not path.is_relative_to(self.mail_files):
                    raise InputError("An exam source is unavailable.")
                raw = checked_read(path)
                if len(raw) != item["bytes"] or sha(raw) != item["sha256"]:
                    raise InputError("An exam source has changed.")
                files[item["name"]] = raw
            outputs, images = render_exam(exam, files, missing, turn.scope.stop)
            if turn.scope.stop.is_set():
                raise Interrupted("Request was stopped")
            saved = self._save_mail_attachments(identity, outputs, offset=len(turn.mail_assets))
            turn.mail_assets += tuple(saved)
        except (InputError, OSError):
            return Answers._empty("blocked", "I couldn’t export the saved exam. Create it again from the original PDFs.")
        labels = {"exam": "the mock exam", "key": "the answer key"}
        cached.update((item["name"], (path, item)) for path, item in saved)
        turn.mail_exam = replace(exam, pdfs=tuple(cached.values()))
        result = Answers._empty("local", f"I exported {' and '.join(labels[kind] for kind in missing)} as "
                                + ("separate PDFs." if len(missing) == 2 else "a PDF."))
        if len(missing) < len(targets):
            result["answer"] += " Both PDFs are available below."
        result["artifacts"] = [cached[PDF_NAMES[kind]][1] for kind in targets]
        result["mail_exam_export"] = {"targets": missing, "question_count": len(exam.questions),
                                      "original_layout_sections": images,
                                      "source_sha256": [item["sha256"] for _, item in exam.assets if item["name"] in used]}
        return result

    def _save_mail_attachments(self, identity, books, *, offset=0):
        folder = self.mail_files / identity
        if self.mail_files.is_symlink():
            raise InputError("The Gmail storage directory is redirected.")
        if offset:
            if not folder.is_dir() or folder.resolve() != folder:
                raise InputError("The attachment directory is unavailable.")
        else:
            folder.mkdir(mode=0o700)
        assets = []
        created = []
        try:
            for index, (name, raw) in enumerate(books, offset):
                path = folder / f"{index}{Path(name).suffix.lower()}"
                with path.open("xb") as stream:
                    created.append(path)
                    stream.write(raw)
                digest = sha(raw)
                if sha(path.read_bytes()) != digest:
                    raise InputError("Attachment readback failed.")
                assets.append((path, {"id":identifier(), "name":name, "sha256":digest, "bytes":len(raw),
                                      "url":f"/api/mail-files/{identity}/{index}"}))
        except (InputError, OSError):
            for path in created:
                path.unlink()
            if not offset:
                folder.rmdir()
            raise
        return assets

    def _rank_mail_donations(self, turn, books, result):
        entries = []
        tables = []
        unreadable = []
        seen = set()
        unassigned = missing = 0
        for name, raw in books:
            if turn.scope.stop.is_set():
                raise Interrupted("Request was stopped")
            digest = sha(raw)
            if digest in seen:
                continue
            seen.add(digest)
            try:
                if not name.casefold().endswith(".xlsx"):
                    raise InputError("Ranking needs the .xlsx version of a legacy workbook.")
                donations, sheets, unnamed, no_amount = workbook_donations(name, raw, turn.scope.stop)
            except (InputError, OSError, ParseError, ValueError, KeyError, zipfile.BadZipFile):
                unreadable.append(name)
                continue
            if sheets:
                tables.append({"workbook":name, "sheets":sheets, "sha256":digest, "named_rows":len(donations)})
            entries.extend(donations)
            unassigned += unnamed
            missing += no_amount
        report = result["gmail_workbooks"]
        report.update(tables=tables, named_rows=len(entries), unassigned_rows=unassigned, missing_amount_rows=missing,
                      unreadable_workbooks=unreadable)
        if unreadable:
            result["answer"] += " I couldn’t verify the highest total across both files because I couldn’t analyze " + ", ".join(unreadable) + "."
            return
        total, winners = highest_recipients(entries)
        if not winners:
            result["answer"] += " I couldn’t verify any named recipients with numeric donation amounts in those workbooks."
            return
        names = [group[0].name for group in winners]
        amount = display_amount(total)
        if len(winners) == 1:
            result["answer"] += f" {names[0]} had the highest recorded total, {amount}."
        else:
            result["answer"] += f" The highest recorded total was {amount} each. " + ", ".join(names) + "."
        if len(tables) < len(seen):
            noun = "workbook had" if len(tables) == 1 else "workbooks had"
            result["answer"] += f" {len(tables)} {noun} a donation table."
        if unassigned:
            label = "row had" if unassigned == 1 else "rows had"
            result["answer"] += f" {unassigned} {label} a numeric amount without a named recipient."
        report.update(highest_amount=str(total), winning_recipients=names)
        for rows in winners:
            for entry in rows:
                if len(result["evidence"]) >= 12:
                    break
                result["evidence"].append(self._observed_citation(
                    turn.scope, entry.workbook, f"{entry.sheet}!{entry.name_cell}, {entry.amount_cell}",
                    f"{entry.name_cell}={entry.name} | {entry.amount_cell}={display_amount(entry.amount)}", entry.digest))
        detail = f"Summed numeric donation rows by recipient. Used {len(entries)} named rows in {len(tables)} workbook(s)."
        calculated = supplied_record("", "Donation totals", detail, kind="computed")
        calculated["locator"] = "Recipient totals across inspected workbooks"
        result["evidence"].append(self._web_citation(turn.scope, calculated, detail))

    def _follow_mail_workbooks(self, turn, stage):
        question = turn.continued_question or turn.question
        if requests_gmail(question) or WEB.search(question) or requested_zip(question):
            return None
        staff = STAFF_CONTEXT.search(question)
        total = DONATION_CONTEXT.search(question) and DONATION_TOTAL.search(question)
        if not (staff or total):
            return None
        with self.lock:
            assets = self.open_mail_workbooks.get(turn.conversation, ())
        if not assets:
            return None
        stage("reading_saved_workbooks")
        books = []
        try:
            for path, item in assets:
                if turn.scope.stop.is_set():
                    raise Interrupted("Request was stopped")
                if (path.resolve() != path or not path.is_relative_to(self.mail_files)
                        or not path.is_file() or path.stat().st_size != item["bytes"]):
                    raise InputError("A saved attachment is unavailable.")
                raw = checked_read(path)
                if sha(raw) != item["sha256"]:
                    raise InputError("A saved attachment did not match its checksum.")
                books.append((item["name"], raw))
            explicit = [(name, raw) for name, raw in books if f" {heading(Path(name).stem)} " in f" {heading(question)} "]
            books = explicit or books
            distinct = {sha(raw): (name, raw) for name, raw in books}
            if any(not name.casefold().endswith(".xlsx") for name, _ in distinct.values()):
                raise InputError("I need an .xlsx copy to inspect a legacy attachment.")
            if staff:
                return self._mail_staff_reply(turn, question, distinct.values())
            return self._mail_total_reply(turn, distinct.values())
        except (OSError, ParseError, ValueError, KeyError, zipfile.BadZipFile) as exc:
            return Answers._empty("blocked", f"I couldn’t inspect the saved Excel attachments. {response_error(exc)}")

    def _mail_total_reply(self, turn, books):
        tables = [table for name, raw in books for table in donation_tables(name, raw, turn.scope.stop) if table.entries]
        if not tables:
            return Answers._empty("unknown", "I couldn’t verify a numeric assistance or donation table in the selected workbooks.")
        entries = [entry for table in tables for entry in table.entries]
        unassigned = [entry for entry in entries if not entry.name]
        total = sum_amounts(entries)
        amount = display_amount(total)
        result = Answers._empty("answered", f"The recorded assistance total was {amount} across {len(entries)} numeric entries.")
        if unassigned:
            result["answer"] += f" That includes {display_amount(sum_amounts(unassigned))} without a named recipient."
        controls = []
        for table in tables:
            expected = sum_amounts(table.entries)
            first, last = table.entries[0], table.entries[-1]
            locator = f"{table.sheet}!{first.amount_cell}:{last.amount_cell}"
            detail = f"Sum of {len(table.entries)} recorded amounts, including unnamed entries: {display_amount(expected)}."
            record = supplied_record("", table.workbook, detail, kind="computed")
            record.update(locator=locator, digest=table.digest)
            result["evidence"].append(self._web_citation(turn.scope, record, detail))
            if len(table.total_cells) == 1:
                control = table.total_cells[0]
                value = decimal_amount(control)
                if value is not None:
                    controls.append({"sheet":table.sheet,"cell":control.ref,"agrees":value == expected})
                    result["evidence"].append(self._observed_citation(
                        turn.scope, table.workbook, f"{table.sheet}!{control.ref}",
                        f"{control.ref}={control.value}" + (f" [formula: ={control.formula}]" if control.formula else ""),
                        table.digest))
        if controls and all(item["agrees"] for item in controls):
            result["answer"] += " The workbook’s stated total agrees with the calculation."
        elif controls:
            result["answer"] += " At least one stated total differs from the numeric entries."
        result["mail_workbook_query"] = {"kind":"donation_total", "calculated_total":str(total), "numeric_rows":len(entries),
                                         "unassigned_rows":len(unassigned), "control_totals":controls}
        return result

    def _mail_staff_reply(self, turn, question, books):
        sheets = [sheet for name, raw in books for sheet in staff_sheets(name, raw, turn.scope.stop)]
        if not sheets:
            return Answers._empty("unknown", "I couldn’t find a staff or personnel sheet in the selected workbooks.")
        if not (match := NAMED_STAFF.search(question)):
            if re.search(r"\b(?:named|called)\b", question, re.I):
                return Answers._empty("clarification", "Which staff member should I look up? Give me their full name.")
            names = list(dict.fromkeys(sheet.sheet for sheet in sheets))
            result = Answers._empty("answered", "The staff workbook contains " + " and ".join(names) + ".")
            for sheet in sheets[:6]:
                fields = [cell.value for cell in sheet.headers][:6]
                detail = "Sheet: " + sheet.sheet + (f". Fields include {', '.join(fields)}." if fields else ".")
                locator = f"{sheet.sheet}!{sheet.headers[0].ref}:{sheet.headers[-1].ref}" if fields else sheet.sheet
                if fields:
                    result["answer"] += " " + detail
                result["evidence"].append(self._observed_citation(turn.scope, sheet.workbook, locator, detail, sheet.digest))
            result["mail_workbook_query"] = {"kind":"staff_overview", "sheet_names":names}
            return result
        requested = re.split(r"\s+(?:in|from)\s+(?:the|my)\s+", match[1].strip(), maxsplit=1, flags=re.I)[0]
        matches = staff_matches(requested, sheets)
        if not matches:
            return Answers._empty("unknown", "I couldn’t find that name in the staff sheets. What full name is written in the workbook?")
        if len(matches) != 1:
            return Answers._empty("clarification", "Several staff rows match that name. Which full name should I use?")
        sheet, name, cells = matches[0]
        fields = [cell for cell in sheet.headers if excel_column(cell.ref) != excel_column(name.ref)]
        values = {excel_column(cell.ref):cell for cell in cells if cell.value.strip()}
        populated = [(header, values[excel_column(header.ref)]) for header in fields if excel_column(header.ref) in values]
        result = Answers._empty("answered", f"The {sheet.sheet} lists the name as {name.value}.")
        result["evidence"].append(self._observed_citation(
            turn.scope, sheet.workbook, f"{sheet.sheet}!{name.ref}", f"{name.ref}={name.value}", sheet.digest))
        if populated:
            result["answer"] += " Fields filled in on that row include " + ", ".join(header.value for header, _ in populated[:8]) + "."
            for header, cell in populated[:8]:
                detail = f"{header.value} is filled in at {cell.ref}."
                result["evidence"].append(self._observed_citation(turn.scope, sheet.workbook,
                    f"{sheet.sheet}!{cell.ref}", detail, sheet.digest))
        elif fields:
            row = name.ref[len(excel_column(name.ref)):]
            extent = f"{excel_column(fields[0].ref)}{row}:{excel_column(fields[-1].ref)}{row}"
            result["answer"] += " The other checklist fields on that row are blank."
            result["evidence"].append(self._observed_citation(turn.scope, sheet.workbook,
                f"{sheet.sheet}!{extent}", "The labeled checklist fields in this range have no recorded values.", sheet.digest))
        result["mail_workbook_query"] = {"kind":"staff_record","sheet":sheet.sheet,"name_cell":name.ref,
                                         "populated_fields":len(populated)}
        return result

    def mail_file(self, identity, index, conversation):
        turn = self.get_job(identity, conversation)
        if turn.stage != "completed" or not 0 <= index < len(turn.mail_assets):
            raise InputError("This Gmail attachment is unavailable.")
        path, item = turn.mail_assets[index]
        if (path.resolve() != path or not path.is_relative_to(self.mail_files)
                or not path.is_file() or path.stat().st_size != item["bytes"]):
            raise InputError("This Gmail attachment is unavailable.")
        return path, item["name"]

    def mail_preview(self, identity, index, key):
        with self.lock:
            turn = self.jobs.get(identity)
            if turn is None or turn.stage != "completed" or not 0 <= index < len(turn.mail_assets):
                raise InputError("This menu preview is unavailable.")
            _, item = turn.mail_assets[index]
            expected = item.get("preview_key")
            if not expected or not key.isascii() or not secrets.compare_digest(expected, key):
                raise InputError("This menu preview is unavailable.")
        path, _ = self.mail_file(identity, index, turn.conversation)
        return path

    def _requested_archive(self, turn, stage, identity):
        question, scope = turn.question, turn.scope
        if not requested_zip(question):
            return None
        from_gmail = requests_gmail(question)
        links = [link.rstrip(".,;)]}") for link in mail.HTTPS_LINK.findall(question)]
        use_full = requires_full(question)
        if use_full and not from_gmail and not links:
            with self.lock:
                last = self.open_archives.get(turn.conversation)
            last = last or saved_archive(self.archives, question)
            if last:
                links = [last["url"]]
        if not from_gmail and not links:
            return None
        if not scope.allow_web:
            return Answers._empty("blocked", "Public downloads are disabled for this request.")
        if from_gmail:
            match = gmail_subject(question)
            if not match:
                return Answers._empty("clarification", "What is the exact Gmail subject for the message with the ZIP link?")
            subject = (match[1] or match[2]).strip()
            stage("locating_archive")
            try:
                mailbox = self.gmail if self.gmail.connected() else mail
                candidates = mailbox.search_subject(subject)
                candidates = [item for item in candidates if normalized(item["subject"]) == normalized(subject)]
                if not candidates:
                    return Answers._empty("blocked", f"I couldn’t find an inbox message with the subject {subject!r}.")
                if len(candidates) != 1:
                    return Answers._empty("clarification", "I found several emails with that subject. Can you paste the GitHub link you want me to use?")
                selected = candidates[0]
                message, _ = mailbox.get_message(selected["uid"], selected["uid_validity"])
                links = mail.public_links(message)
                if "github" in question.casefold():
                    links = [link for link in links if urlsplit(link).hostname in {"github.com", "raw.githubusercontent.com"}]
                elif not links and any(name.lower().endswith(".zip") for name, _ in mail.attachments(message)):
                    return None
            except (InputError, OSError) as exc:
                return Answers._empty("blocked", f"I couldn’t read the Gmail message for the ZIP. {response_error(exc)}")
        candidates = [link for link in links if is_zip_url(link) or urlsplit(link).hostname == "github.com"]
        if not candidates:
            return Answers._empty("clarification", "Which public ZIP or GitHub repository link should I use?")
        direct = [link for link in candidates if is_zip_url(link)]
        candidates = direct or candidates
        if len(candidates) > 1:
            return Answers._empty("clarification", "I found several possible ZIP sources. Which link should I use?")
        stage("reading_archive")
        try:
            if use_full:
                records, receipt, assets = full_zip(candidates[0], question, scope.stop, self.archives, stage)
                turn.archive_assets = tuple(assets)
                receipt["downloads"] = [dict(entry, url=f"/api/archive/{identity}/{index}")
                                        for index, (_, entry) in enumerate(assets)]
                if not re.search(r"\b(?:summari[sz]e|summary|analy[sz]e|compare|research|report|explain|what)\b", question, re.I):
                    records = []
                archive = records, receipt
            else:
                archive = read_zip(candidates[0], question, scope.stop)
        except (InputError, OSError, zipfile.BadZipFile) as exc:
            return Answers._empty("blocked", f"I couldn’t extract readable files from the requested ZIP. {response_error(exc)}")
        scope.archive_required = True
        return archive

    def archive_file(self, identity, index):
        with self.lock:
            turn = self.jobs.get(identity)
            files = turn.archive_assets if turn and turn.stage == "completed" else ()
        if not 0 <= index < len(files):
            raise InputError("This archive download is unavailable")
        path, entry = files[index]
        if (path.is_symlink() or path.resolve() != path or not path.is_relative_to(self.archives)
                or not path.is_file() or path.stat().st_size != entry["bytes"]):
            raise InputError("This archive download is unavailable")
        if turn.result.get("archive", {}).get("uploaded"):
            with path.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != entry["sha256"]:
                    raise InputError("This extracted file has changed")
        return path, Path(entry["name"]).name

    def mail_configured(self):
        return self.gmail.connected() or mail.configured()

    def _music_reply(self, turn, identity, action, title):
        if action in {"play", "list", "list_other"}:
            try:
                paths = self.music.match(title) if action == "play" else self.music.tracks()
            except InputError as exc:
                return Answers._empty("blocked", str(exc))
            if action == "list_other":
                with self.lock:
                    playing = self.current_music.get(turn.conversation)
                paths = [path for path in paths if path != playing]
            if not paths:
                detail = f"I couldn’t find {title!r} in the Pi’s music folder." if title else "The Pi’s music folder has no playable tracks."
                return Answers._empty("unknown", detail)
            if action in {"list", "list_other"}:
                names = ", ".join(path.stem for path in paths[:24])
                more = f" and {len(paths) - 24} more" if len(paths) > 24 else ""
                label = "other tracks" if action == "list_other" and playing else "tracks"
                return Answers._empty("local", f"The Pi’s music folder has {len(paths)} {label}. {names}{more}.")
            if len(paths) > 1:
                return Answers._empty("clarification", "I found more than one matching track. Which full title should I play?")
            path = self.music.verified_file(paths[0])
            turn.music_path = path
            result = Answers._empty("local", f"I found {path.stem}.")
            result["music"] = {"action": "play", "title": path.stem, "url": "/api/music/" + identity}
            return result
        result = Answers._empty("local", "Music playback control requested.")
        result["music"] = {"action": action}
        if action == "volume":
            if not 0 <= title <= 100:
                return Answers._empty("clarification", "What volume between 0 and 100 percent should I use?")
            result["music"]["percent"] = title
        return result

    def music_file(self, identity):
        with self.lock:
            turn = self.jobs.get(identity)
            if turn and turn.stage == "completed" and turn.music_path:
                return self.music.verified_file(turn.music_path)
        raise InputError("This track request is unavailable.")

    def _pdf_uploads(self, scope):
        return [(self.uploads / item["id"] / "input", Path(item["name"]).stem)
                for item in self.collections() if item["name"].lower().endswith(".pdf")
                and (not scope.collection or item["id"] == scope.collection)]

    def _open_presentation(self, turn, identity, title, stage, *, archive=None):
        if turn.scope.collection:
            return None
        stage("reading_document")
        try:
            if archive:
                directory, receipt, matches = archive
                if len(matches) > 1:
                    return Answers._empty("clarification", "I found several presentations in the ZIP. Which filename should I open?")
                entry = matches[0]
                path, raw = verified_member(directory, entry)
                permitted = (directory,)
                provenance = {"member": entry["name"], "url": receipt["url"]}
            else:
                paths = self.references.named(title, extensions={".pptx", ".ppt", ".odp"}, allow_spoken_variant=True)
                if not paths:
                    return None
                if len(paths) > 1:
                    return Answers._empty("clarification", "I found more than one matching presentation. Which filename should I open?")
                path = paths[0]
                permitted, provenance = self.references.roots, {}
                if path.resolve() != path or not any(path.is_relative_to(root) for root in permitted):
                    raise InputError("The presentation is outside the configured folders.")
                raw = checked_read(path, 12 * 1024 * 1024)
            parts = extract(path.name, raw, pdf_layout=False)
        except (InputError, OSError, ValueError, RuntimeError) as exc:
            return Answers._empty("blocked", f"I couldn’t open the presentation. {response_error(exc)}")
        digest = sha(raw)
        turn.presentation_source = (path, digest, permitted)
        title = re.sub(r"_[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$", "", path.stem, flags=re.I)
        slides = [{"label": part.locator, "text": part.text[:3500]} for part in parts[:50]]
        result = Answers._empty("local", f"I found {title}. The slide text is below, and you can download the original presentation.")
        if not slides:
            result["answer"] = f"I found {title}. Download the original presentation to view it."
        result["presentation"] = {"title": title, "slides": slides, "text_slides": len(parts)}
        result["artifacts"] = [{"name": path.name, "url": "/api/presentation/" + identity, "sha256": digest, "bytes": len(raw)}]
        if parts:
            result["evidence"] = [self._observed_citation(turn.scope, path.name, parts[0].locator, parts[0].text, digest, **provenance)]
        return result

    def presentation_file(self, identity):
        with self.lock:
            turn = self.jobs.get(identity)
            source = turn.presentation_source if turn and turn.stage == "completed" else None
        if source is None:
            raise InputError("This presentation is unavailable.")
        path, digest, permitted = source
        if path.resolve() != path or not any(path.is_relative_to(root) for root in permitted):
            raise InputError("This presentation is unavailable.")
        raw = checked_read(path, 12 * 1024 * 1024)
        if sha(raw) != digest:
            raise InputError("The presentation changed. Open it again.")
        return raw, path.name

    def _pdf_reply(self, turn, identity, action, title, number, sentence_count):
        with self.lock:
            active = self.open_pdfs.get(turn.conversation)
        if action == "close":
            answer = Answers._empty("local", "PDF closed." if active else "There is no open PDF.")
            answer["document"] = {"action": "close"}
            return answer
        if action == "list":
            available = self._pdf_uploads(turn.scope) + self.pdf.files()
            names = ", ".join(dict.fromkeys(title for _, title in available[:24]))
            return Answers._empty("local", f"Available PDFs include {names}." if names else "I couldn’t find any local PDFs.")
        passage, label = None, None
        if action == "paragraph":
            if not active:
                return Answers._empty("clarification", "Which PDF should I use for that numbered paragraph?")
            label = number
            try:
                passage = self.pdf.paragraph(active, label)
            except InputError as exc:
                return Answers._empty("unknown", str(exc))
            path, title, number = passage.path, passage.title, passage.number
        elif title:
            uploaded = self._pdf_uploads(turn.scope)
            folder = self.folders["Downloads"] if action == "locate_download" else None
            options = self.pdf.locate(title, uploaded, folder=folder)
            if not options:
                if action == "maybe_open":
                    return None
                place = "Downloads" if folder else "the Pi’s local PDFs or uploaded files"
                return Answers._empty("unknown", f"I couldn’t find {title!r} in {place}.")
            if len(options) > 1:
                return Answers._empty("clarification", "I found more than one matching PDF. Can you choose a more specific name or select the upload in Sources?")
            path, title = options[0]
            number = number or 1
        elif active:
            path, title = active.path, active.title
            if action == "navigate":
                number = active.number + number
            elif number is None:
                number = active.number
        else:
            return Answers._empty("clarification", "Which PDF would you like to open first?")
        try:
            page = self.pdf.page(path, title, number)
        except InputError as exc:
            return Answers._empty("blocked", str(exc))
        turn.pdf_page = page
        message = f"Page {number} of {page.count} in {page.title}."
        if action == "locate_download":
            message = f"I found {page.title} in the Pi’s Downloads folder. " + message
        excerpt = ""
        if action in {"read", "paragraph"}:
            if passage:
                excerpt = read_sentences(passage, sentence_count)
                message = f"Paragraph {label}, page {number}."
            elif sentence_count is not None and page.first_entry:
                excerpt = page.first_entry
                message += " This page lists headings. The first entry is"
            else:
                excerpt = read_sentences(page, sentence_count)
            if len(excerpt) > 1060:
                excerpt = excerpt[:1060].rsplit(" ", 1)[0]
                message = f"From page {number} of {page.title}. "
            message += " " + (excerpt or ("I couldn’t find that complete sentence on this page." if sentence_count is not None
                                           else "I couldn’t extract readable text from this page."))
        output = Answers._empty("local", message.strip())
        if excerpt:
            citation = supplied_record("", page.title, excerpt)
            output["evidence"] = [{**item, "quotes": [excerpt[:350]]} for item in turn.scope.add([
                {**citation, "locator": f"paragraph {label} · page {number}" if passage else f"page {number}", "digest": page.digest}
            ])]
        output["document"] = {"action": "view", "title": page.title, "page": number, "pages": page.count,
                              "image_url": "/api/pdf/" + identity,
                              "file_url": f"/api/pdf/{identity}/file#page={number}", "read": action in {"read", "paragraph"}}
        return output

    def pdf_page(self, identity):
        with self.lock:
            turn = self.jobs.get(identity)
            page = turn.pdf_page if turn and turn.stage == "completed" else None
        if page is None:
            raise InputError("This PDF page is unavailable.")
        return page

    def _reference_scope(self, turn):
        question, scope = turn.continued_question or turn.question, turn.scope
        if WEB.search(question) and not requests_local(question) and not re.search(r"\b(?:compare|contrast|against|cross-check)\b", question, re.I):
            return False
        with self.lock:
            open_page = self.open_pdfs.get(turn.conversation)
            archive = self.open_archives.get(turn.conversation)
        archive = archive or saved_archive(self.archives, question)
        from_archive = bool(archive and ARCHIVE_SOURCE.search(question))
        if from_archive:
            turn.archive_focus = archive
        selected = [] if from_archive else self.references.discover(question)
        if open_page and ACTIVE_DOCUMENT.search(question):
            selected.insert(0, open_page.path)
        candidates = [(path, None, "") for path in dict.fromkeys(selected)]
        if archive and archive.get("extracted_files") and not scope.collection:
            directory = self.archives / archive["sha256"] / "files"
            candidates.extend((directory / entry["name"], directory, archive["url"])
                              for entry in archive["extracted_files"]
                              if Path(entry["name"]).suffix.lower() in SUPPORTED and entry["bytes"] <= 12 * 1024**2)
        consumed = 0
        wanted = set(tokens(question)) - STOP
        for path, directory, url in candidates[:20]:
            if scope.stop.is_set():
                raise Interrupted("Request was stopped")
            try:
                consumed += path.stat().st_size
                if consumed > 56 * 1024**2:
                    break
                collection, name = self.references.index(path, archive_dir=directory)
            except (InputError, OSError, ValueError, RuntimeError):
                continue
            file_terms = set(tokens(re.sub(r"[_-]", " ", Path(name).stem))) - STOP
            scope.references[collection] = {"name": name, "url": url, "priority": min(4, len(wanted & file_terms))}
        scope.reference_only = bool((scope.references or open_page and open_page.path in selected) and not scope.collection
                                    and not re.search(r"\bupload(?:ed|s)?\b", question, re.I)
                                    and (from_archive or requests_local(question) or open_page and open_page.path in selected))
        scope.compare_archive_results = bool(from_archive and scope.reference_only and
                                             re.search(r"\b(?:compare|contrast|cross-check)\b", question, re.I) and
                                             re.search(r"\b(?:paper|pdf)\b", question, re.I) and re.search(r"\bcsv\b", question, re.I))
        return bool(WEB.search(question) and re.search(r"\b(?:compare|contrast|against|cross-check|verify|check)\b", question, re.I)
                    and (requests_local(question) or scope.references or scope.collection))

    def _compare_archive_results(self, turn, stage):
        scope = turn.scope
        paper = self.search(scope, turn.question, 4, archive_extension=".pdf")
        tables = self.search(scope, turn.question, 5, archive_extension=".csv")
        if paper and tables:
            records = paper + tables
            for question in (turn.question, turn.question + " Give two separate observations, one from each file type."):
                try:
                    result = self.answers.answer(question, scope, records=records, on_event=stage, deadline_seconds=50)
                except Interrupted:
                    raise
                except InvalidModelOutput:
                    continue
                except BackendError:
                    break
                cited = {Path(item.get("archive_member", "")).suffix.lower() for item in result["evidence"]}
                if {".pdf", ".csv"} <= cited:
                    return result
            paper = sorted(paper, key=lambda item: "final" not in Path(item["archive_member"]).stem.casefold())
            sources = []
            for candidates, separators in ((paper, r"(?<=[.!?])\s+(?=[A-Z])|\n+"), (tables, r"\n+")):
                record = candidates[0]
                excerpts = [" ".join(fragment.split()) for fragment in re.split(separators, record["text"]) if fragment.strip()]
                if not excerpts:
                    break
                relevant = [excerpt for excerpt in excerpts if re.search(r"evaluat|\brul\b|\berror\b|performance|\bmae\b", excerpt, re.I)]
                excerpt = next((item for item in (relevant or excerpts) if len(item) >= 25), excerpts[0])
                if len(excerpt) > 216:
                    excerpt = excerpt[:216].rsplit(" ", 1)[0]
                item = scope.add([record])[0]
                sources.append({**public_evidence(item["evidence_id"], record), "quotes": [excerpt]})
            if len(sources) == 2:
                message = f"Here are verified excerpts from the two sources. The paper says, “{sources[0]['quotes'][0]}”. "
                message += f"The CSV records, “{sources[1]['quotes'][0]}”."
                result = Answers._empty("answered", message)
                result["evidence"] = sources
                result["comparison_fallback"] = True
                return result
        return Answers._empty("unknown", "I couldn’t verify a comparison using both the archived paper and the CSV results.")

    def search(self, scope: Scope, query: str, limit: int, alternatives=(), *, archive_extension=""):
        collections = [] if scope.reference_only or archive_extension else ([scope.collection] if scope.collection else
                       [item["id"] for item in self.library.collections("interactive")][-20:])
        results = []
        for collection in collections:
            for record in self.library.search(collection, query, limit, alternatives):
                results.append({**record, "collection": collection})
        for collection, ref in scope.references.items():
            if archive_extension and (not ref["url"] or Path(ref["name"]).suffix.lower() != archive_extension):
                continue
            for record in self.references.library.search(collection, query, min(limit, 3), alternatives):
                result = self.reference_provenance(collection, ref, record)
                result["score"] += 0.23 * ref["priority"]
                results.append(result)
        return sorted(results, key=lambda result: -result["score"])[:limit]

    @staticmethod
    def reference_provenance(collection, ref, record):
        value = {**record, "collection": collection}
        if ref["url"]:
            value.update(url=ref["url"], archive_member=ref["name"])
        return value

    def _lookup(self, scope, collection, page, offset):
        if collection in scope.references:
            ref = scope.references[collection]
            return self.reference_provenance(collection, ref, self.references.library.read(collection, page, offset))
        if scope.reference_only:
            raise InputError("Collection is outside the requested local references")
        if scope.collection and scope.collection != collection:
            raise InputError("Collection is outside the selected source")
        self.library.require(collection, "interactive")
        return self.library.read(collection, page, offset)

    def _write_artifact(self, scope, name, content):
        name = string(name, "artifact name", 104)
        value = string(content, "artifact content", 48_000)
        if not FILE_NAME.fullmatch(name) or Path(name).suffix.lower() not in ARTIFACT_TYPES:
            raise InputError("Artifact filename or extension is unsupported")
        raw = (value + "\n").encode()
        meta = self._store_artifact(scope, name, raw, generated=True)
        output = dict(meta)
        output["evidence"] = scope.add([supplied_record(
            "", name, f"Created and read back {name}; sha256 {meta['sha256']}; {meta['bytes']} bytes",
            kind="computed",
        )])
        return output

    def _store_artifact(self, scope, name, raw, *, generated=False):
        if not FILE_NAME.fullmatch(name):
            raise InputError("Artifact filename is unsupported")
        identity = identifier()
        target = self.artifacts / identity
        target.mkdir(mode=0o700)
        (target / name).write_bytes(raw)
        if (target / name).read_bytes() != raw:
            raise InputError("Artifact readback failed")
        meta = {"id": identity, "name": name, "sha256": sha(raw), "bytes": len(raw),
                "url": "/api/artifacts/" + identity + "/" + quote(name)}
        if generated:
            meta["generated"] = True
        with scope.lock:
            scope.artifacts[identity] = meta
        return meta

    def artifact(self, identity, name):
        if not FILE_NAME.fullmatch(name) or len(identity) != 32 or not all(
            character in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_" for character in identity
        ):
            raise InputError("Artifact is unavailable")
        path = self.artifacts / identity / name
        if not path.is_file() or path.is_symlink():
            raise InputError("Artifact is unavailable")
        return path

    def _inspect_visual(self, scope, collection, source, page, question, *, retry=False):
        directory = self.uploads / collection
        manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
        raw, extension = source_bytes(directory / "input", manifest["name"], source)
        material = images(raw, extension, page)
        def observe(views):
            labels = [f"E{n + 1}" for n in range(len(views))]
            visual_question = question
            if retry:
                visual_question += ("\nUse only clearly legible labels and visible connections. Provide at most six "
                                    "brief observations, written as readable sentences. Omit words that are blurred "
                                    "or cropped. Keep unrelated components in separate observations.")
            value = object_result(self.hermes.ask(
                VISION_POLICY, json.dumps({"question": visual_question, "image_ids": labels}, ensure_ascii=False),
                timeout=26, stop=scope.stop, images=views,
            ))
            return value, labels
        try:
            value, labels = observe(material)
        except Interrupted:
            raise
        except BackendError:
            if not retry:
                raise
            # In a large raster the first image is the overview, followed by detail crops.
            value, labels = observe(material[1:2] if len(material) > 1 else material)
        items = value.get("observations")
        if not isinstance(items, list):
            raise InputError("Visual inspection did not return observations")
        records = []
        digest = sha(raw)
        for item in items:
            if isinstance(item, dict) and item.get("id") in labels and isinstance(item.get("text"), str):
                body = item["text"].strip()
                if body:
                    record = supplied_record("", source, body[:2200])
                    records.append({**record, "locator": f"original image inspection · position {page} · {item['id']}",
                                    "digest": digest, "collection": collection})
        return records

    def tool(self, grant: str, name: str, args: dict):
        with self.lock:
            turn = self.grants.get(grant)
        if not turn or turn.scope.stop.is_set() or time.monotonic() - turn.started > 110:
            raise InputError("This tool requires an active VoicePi request scope")
        scope = turn.scope
        if name == "available_sources":
            collections = [] if scope.reference_only else [item for item in self.collections()
                           if not scope.collection or item["id"] == scope.collection]
            return {
                "uploads": [{**item, "sources": self.library.sources(item["id"])}
                            for item in collections[-20:]],
                "public_web": scope.allow_web,
                "local_references": [{"collection": identity, "name": ref["name"]}
                                     for identity, ref in scope.references.items()],
                "web_search_backend": "Brave Search" if os.getenv("VOICEPI_BRAVE_KEY") else "Wikipedia",
                "public_github": scope.allow_web,
                "gmail": scope.allow_mail and self.mail_configured(),
                "python": scope.allow_python and bool(shutil.which("bwrap")),
                "sqlite": bool(os.getenv("VOICEPI_SQLITE_DATABASE")),
                "ocr": self.ocr_available, "calculator": True,
                "semantic_search": bool(self.library.embeddings),
            }
        if name == "search_sources":
            query = string(args.get("query"), "search query", 750)
            alternatives = args.get("alternative_queries") or []
            if not isinstance(alternatives, list) or len(alternatives) > 3:
                raise InputError("Use at most three alternative queries")
            alternatives = [string(item, "alternative query", 240) for item in alternatives]
            hits = self.search(scope, query, 8, alternatives)
            evidence = scope.add(hits)
            return {"evidence": evidence, "hits": [
                {"collection": hit["collection"], "id": hit["id"], "source": hit["source"],
                 "locator": hit["locator"]} for hit in hits
            ]}
        if name == "read_source":
            offset = args.get("offset", 0)
            if type(offset) is not int or not 0 <= offset <= 2_000_000:
                raise InputError("Invalid passage offset")
            record = self._lookup(scope, args.get("collection"), args.get("page_id"), offset)
            return {"evidence": scope.add([record]), "next_offset": record["next_offset"]}
        if name == "inspect_visual":
            collection = args.get("collection")
            if scope.collection and scope.collection != collection:
                raise InputError("Collection is outside the selected source")
            self.library.require(collection, "interactive")
            source = string(args.get("source"), "source name", 600)
            page = args.get("page", 1)
            if type(page) is not int or not 1 <= page <= 750:
                raise InputError("Invalid page, slide, or embedded image number")
            question = string(args.get("question") or turn.question, "image question", 4200)
            return {"evidence": scope.add(self._inspect_visual(scope, collection, source, page, question))}
        if name == "calculate":
            expr = string(args.get("expression"), "expression", 280)
            result = calculate(expr)
            return {"value": result, "evidence": scope.add([evidence_for_calculation(expr, result)])}
        if name == "search_public":
            if not scope.allow_web:
                raise InputError("Public web is outside the current request scope")
            return {"results": web_search(string(args.get("query"), "query", 400)),
                    "note": "Open a result to obtain citable source evidence"}
        if name == "open_public_url":
            if not scope.allow_web:
                raise InputError("Public web is outside the current request scope")
            url = string(args.get("url"), "URL", 2500)
            query = string(args.get("question") or turn.question, "question", 4200)
            return {"evidence": scope.add(evidence_for_public_page(url, query))}
        if name == "inspect_github":
            if not scope.allow_web:
                raise InputError("GitHub is outside the current request scope")
            repo = string(args.get("repository"), "repository", 210)
            path = string(args.get("path", ""), "file path", 900, empty=True)
            revision = string(args.get("revision", ""), "Git revision", 170, empty=True)
            result = github_source(repo, path, revision)
            if "raw" not in result:
                return result
            raw = result.pop("raw")
            records = external_file(Path(path).name, raw, result["url"], turn.question)
            for record in records:
                record["locator"] += " · commit " + result["commit"]
            return {**result, "evidence": scope.add(records)}
        if name == "run_python":
            if not scope.allow_python:
                raise InputError("Isolated Python is outside the current request scope")
            code = string(args.get("code"), "Python source", 24_000)
            input_path = self.uploads / scope.collection if scope.collection else self.data / ".no-input"
            result = python_result(code, input_path)
            manifest = input_path / "manifest.json"
            input_digest = json.loads(manifest.read_text(encoding="utf-8"))["sha256"] if manifest.is_file() else ""
            return {**result, "evidence": scope.add([evidence_for_python(code, result, input_digest)])}
        if name == "query_sqlite":
            database = os.getenv("VOICEPI_SQLITE_DATABASE")
            if not database:
                raise InputError("No read-only database is configured")
            statement = string(args.get("select"), "SQL", 5000)
            result = query_database(Path(database), statement)
            body = json.dumps({"select": statement, **result}, ensure_ascii=False)[:7000]
            return {**result, "evidence": scope.add([
                supplied_record("", Path(database).name, body, kind="computed"),
            ])}
        if name in {"search_gmail", "read_gmail", "read_gmail_attachment"}:
            if not scope.allow_mail:
                raise InputError("Gmail is outside the current request scope")
            mailbox = self.gmail if self.gmail.connected() else mail
            if name == "search_gmail":
                subject = string(args.get("subject"), "Gmail subject", 160)
                found = mailbox.search_subject(subject)
                public = []
                with scope.lock:
                    for message in found[:6]:
                        selected = identifier()
                        scope.selected_mail[selected] = message
                        public.append({field: message[field] for field in ("subject", "from", "date")}
                                      | {"selected_message": selected})
                return {"messages": public}
            selection = string(args.get("selected_message"), "selected message", 80)
            with scope.lock:
                selected = scope.selected_mail.get(selection)
            if selected is None:
                raise InputError("Select a Gmail message from this turn's results")
            message, raw = mailbox.get_message(selected["uid"], selected["uid_validity"])
            source = f"Gmail · {selected['subject']}"
            records = []
            if name == "read_gmail":
                body = f"From: {selected['from']}\nDate: {selected['date']}\n" + mail.contents(message)
                record = supplied_record("", source, focused_text(body, turn.question), kind="external")
                records.append({**record, "locator": selected["message-id"] or "message body", "digest": sha(raw)})
                return {"evidence": scope.add(records), "attachments": [item[0] for item in mail.attachments(message)]}
            filename = string(args.get("filename"), "attachment filename", 250)
            if "/" in filename or "\\" in filename:
                raise InputError("Expected a single attachment name")
            raw_attachment = next((part.get_payload(decode=True) for name_, part in mail.attachments(message)
                                   if name_ == filename), None)
            if not isinstance(raw_attachment, bytes):
                raise InputError("Selected attachment is unavailable")
            passages, issues = collection_archive(filename, raw_attachment)
            for passage in passages[:14]:
                record = supplied_record("", f"{source}/{passage.source}", passage.text, kind="external")
                records.append({**record, "locator": passage.locator, "digest": passage.digest})
            return {"evidence": scope.add(records), "issues": issues}
        if name == "create_artifact":
            return self._write_artifact(scope, args.get("name"), args.get("content"))
        raise InputError("Tool is unavailable")
