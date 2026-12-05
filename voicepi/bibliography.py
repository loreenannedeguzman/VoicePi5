"""Read numbered citations and locate their public originals."""
from dataclasses import dataclass
from difflib import SequenceMatcher
from html import unescape
from io import BytesIO
import json
import re
import time
from urllib.parse import quote, urlencode, urlsplit

from .capabilities import fetch_public
from .extract import InputError, Passage
from .index import STOP, tokens
from .web_context import web_action
from .web_documents import PublicDocument, matches_document_title, related_documents


REFERENCE = re.compile(r"\b(?:references?|bibliography|citations|works cited)\b", re.I)
ORDINALS = "first second third fourth fifth sixth seventh eighth ninth tenth".split()
NUMBER = r"(?:\d{1,3}(?:st|nd|rd|th)?|last|" + "|".join(ORDINALS) + r")"
ITEM = r"(?:reference|citation|paper|article|source|one)"
PICK = re.compile(rf"\b({NUMBER})\s+{ITEM}\b|\b{ITEM}\s*(?:number\s+|#\s*)?({NUMBER})\b", re.I)
COUNT_WORDS = "one two three four five six seven eight nine ten".split()
HEADER = r"(?im)^[ \t]*(?:(?:[IVXL]+|\d+)\.?\s+)?(?:references|bibliography|works cited)[ \t]*$"
ENTRY = re.compile(r"(?m)^[ \t]*(?:\[(\d{1,3})\]|(\d{1,3})[.)])\s+")


@dataclass(frozen=True)
class Citation:
    number: int
    text: str
    part: Passage

    @property
    def title(self):
        title = re.search(r"[“\"]([^”\"]+)[”\"]", self.text)
        return title[1].strip(" ,.") if title else ""

    @property
    def url(self):
        # PDF extraction sometimes separates a URL path from its host by a line break.
        match = re.search(r"https://[^\s<>]+", re.sub(r"(https://[^\s]+/)\s+(?=[\w-]+/)", r"\1", self.text))
        if match:
            return match[0].rstrip(".,;)”")
        doi = re.search(r"\b10\.\d{4,9}/[-.()/_;A-Z0-9]+", self.text, re.I)
        return "https://doi.org/" + quote(doi[0].rstrip(".,"), safe="/") if doi else ""


@dataclass(frozen=True)
class Bibliography:
    collection: str
    member: str
    entries: tuple[Citation, ...]
    active: Citation | None = None


def citations(parts):
    entries = []
    in_bibliography = False
    for part in parts:
        header = re.search(HEADER, part.text)
        if header:
            in_bibliography = True
        if not in_bibliography:
            continue
        body = part.text[header.end():] if header else part.text
        body = re.split(r"(?im)^[ \t]*(?:appendix|acknowledg\w*)\b", body, maxsplit=1)
        markers = list(ENTRY.finditer(body[0]))
        for index, marker in enumerate(markers):
            end = markers[index + 1].start() if index + 1 < len(markers) else len(body[0])
            number = int(marker[1] or marker[2])
            if entries and number <= entries[-1].number:
                continue
            entries.append(Citation(number, " ".join(body[0][marker.start():end].split()), part))
        if len(body) > 1:
            break
    return tuple(entries)


def requested_number(question):
    match = PICK.search(question)
    if not match:
        return None
    value = (match[1] or match[2]).lower()
    if value == "last":
        return -1
    if value in ORDINALS:
        return ORDINALS.index(value) + 1
    return int(re.match(r"\d+", value)[0])


def list_size(question, *, default=5):
    match = re.search(rf"\b({'|'.join(COUNT_WORDS)}|\d+)\s+references?\b", question, re.I)
    value = match[1].lower() if match else str(default)
    return max(1, min(20, int(value) if value.isdecimal() else COUNT_WORDS.index(value) + 1))


def named_citation(question, context):
    words = f" {' '.join(tokens(question))} "
    matches = [entry for entry in context.entries if len(tokens(entry.title)) >= 4
               and f" {' '.join(tokens(entry.title))} " in words]
    if matches:
        return matches[0] if len(matches) == 1 else None
    title = requested_paper_title(question)
    if not title:
        return None
    ranked = sorted(((title_similarity(title, entry.title), entry) for entry in context.entries),
                    key=lambda pair: pair[0], reverse=True)
    if ranked and ranked[0][0] >= .80 and (len(ranked) == 1 or ranked[0][0] >= ranked[1][0] + .12):
        return ranked[0][1]
    return None


def requested_paper_title(question):
    reference = re.search(r"\b(?:the )?(?:paper|article|preprint)\s+(?:titled\s+|named\s+|called\s+)?(.+)",
                          question.strip(" .?!"), re.I)
    if not reference:
        return ""
    title = re.split(r"\b(?:published in|and then|(?:and|then) (?:download|save|compare)|from online)\b", reference[1],
                     maxsplit=1, flags=re.I)[0].strip(" .!?\"“”")
    if len(tokens(title)) >= 5 and not re.match(r"(?:that|which|similar|i\b)", title, re.I):
        return title[:240]
    return ""


def title_similarity(proposed, observed):
    def terms(value):
        return [token[:-2] if len(token) > 7 and token.endswith("tional") else token
                for token in tokens(value) if token not in STOP]

    reference, title = terms(proposed), terms(observed)
    if reference == title and reference:
        return 1.0
    if min(len(reference), len(title)) < 6 or re.findall(r"\d+", proposed) != re.findall(r"\d+", observed):
        return 0.0
    return SequenceMatcher(None, reference, title, autojunk=False).ratio()


def action_for_reference(question):
    action = web_action(question)
    if action in {"download", "open"}:
        return action
    if re.match(r"^(?:(?:please|can you|could you|would you)\s+)*"
                r"(?:find|look up|look for|locate|search(?:\s+(?:the\s+)?(?:internet|web|online))?\s+for)\b",
                question, re.I):
        return "download" if re.search(r"\b(?:download|save)\b", question, re.I) else "find"
    return "cite"


def crossref_match(title, citation, stop, deadline):
    query = title or citation
    endpoint = "https://api.crossref.org/works?" + urlencode({
        "query.bibliographic": query[:450], "rows": 12, "select": "DOI,title,link",
    })
    output = BytesIO()
    fetch_public(endpoint, {"Accept": "application/json"}, output=output, stop=stop, deadline=deadline)
    expected_title = tokens(title)
    citation_text = " " + " ".join(tokens(citation)) + " "
    choices = []
    for item in json.loads(output.getvalue()).get("message", {}).get("items", []):
        name = next(iter(item.get("title", [])), "")
        title_words = tokens(name)
        if not expected_title and (len(title_words) < 3 or f" {' '.join(title_words)} " not in citation_text):
            continue
        doi = item.get("DOI", "")
        if re.fullmatch(r"10\.\d{4,9}/[^\s]{1,180}", doi):
            links = [obj.get("URL", "") for obj in item.get("link", []) if obj.get("content-type") == "application/pdf"]
            score = title_similarity(title, name) if expected_title else 1.0
            choices.append((score, name, "https://doi.org/" + quote(doi, safe="/"), links))
    choices.sort(key=lambda item: item[0], reverse=True)
    if choices and choices[0][0] >= .80 and (choices[0][0] == 1 or len(choices) == 1 or choices[0][0] >= choices[1][0] + .12):
        return choices[0][1:]
    return "", "", []


def public_citation(entry, *, download, stop, deadline):
    """Return a matching PDF or a verified landing page and record URL."""
    return public_paper(entry.title, entry.text, entry.url, download=download, stop=stop, deadline=deadline)


def public_paper(title, citation="", source="", *, download, stop, deadline):
    page, landing, candidates = None, "", []
    if re.fullmatch(r"https://doi\.org/10\.\d{4,9}/[^\s?#]{1,180}", source):
        landing = source
    if source:
        try:
            supplied = PublicDocument.fetch(source, stop=stop, deadline=deadline)
            if supplied.suffix == ".pdf" and (not title or matches_document_title(supplied, title)):
                return title or supplied.label, supplied, supplied.url
            if supplied.markup and (not title or page_matches_title(supplied, title)):
                page = supplied
        except (InputError, OSError, ValueError):
            pass
    if page and not download:
        return title or page.label, page, page.url
    if not page and not title and landing:
        record = doi_record(landing.removeprefix("https://doi.org/"), stop, deadline)
        title = next(iter(record.get("title", ())), "")
    elif not page:
        try:
            found_title, doi, candidates = crossref_match(title, citation, stop, deadline)
            title, landing = found_title or title, doi or landing
        except (InputError, OSError, ValueError):
            pass
    if download and title:
        direct = (page.markup.pdf_links()[:3] if page else []) + candidates + ([landing] if landing and landing != source else [])
        for url in list(dict.fromkeys(direct))[:4]:
            if urlsplit(url).scheme != "https":
                continue
            document = fetch_cited_pdf(url, title, stop, deadline)
            if document:
                return title, document, document.url
        if landing.startswith("https://doi.org/"):
            doi = landing.removeprefix("https://doi.org/")
            possible = publisher_pdf_links(doi, title, stop, deadline)
            for url in possible:
                if url not in direct and (document := fetch_cited_pdf(url, title, stop, deadline)):
                    return title, document, document.url
            copies = repository_copies(doi, title, stop, deadline)
            for url in copies[:3]:
                document = fetch_cited_pdf(url, title, stop, deadline)
                if document:
                    return title, document, document.url
            if copies and not page:
                repository_link = copies[0]
            else:
                repository_link = ""
        else:
            repository_link = ""
        candidates = related_documents(title, "paper", page, stop=stop, deadline=deadline, include_pages=True)
        for url in candidates:
            if url in direct:
                continue
            document = fetch_cited_pdf(url, title, stop, deadline)
            if document:
                return title, document, document.url
        landing = repository_link or landing
    return title, page, page.url if page else landing


def doi_record(doi, stop, deadline):
    if stop.is_set() or time.monotonic() >= deadline:
        return {}
    output = BytesIO()
    endpoint = "https://api.crossref.org/works/" + quote(doi, safe="/")
    try:
        fetch_public(endpoint, {"Accept": "application/json"}, output=output, stop=stop, deadline=deadline)
        return json.loads(output.getvalue()).get("message", {})
    except (InputError, OSError, ValueError):
        return {}


def publisher_pdf_links(doi, title, stop, deadline):
    """Resolve registered links and the publisher's open static-file paths."""
    record = doi_record(doi, stop, deadline)
    if not any(tokens(candidate) == tokens(title) for candidate in record.get("title", [])):
        return []
    links = [unescape(item.get("URL", "")) for item in record.get("link", [])[:3]]
    if doi.startswith("10.3390/") and str(record.get("publisher")).startswith("MDPI"):
        slug = re.match(r"[a-z]+", doi.split("/", 1)[1])
        resource = (record.get("resource") or {}).get("primary", {}).get("URL", "")
        page = re.fullmatch(r"/[\d-]+/(\d{1,4})/\d{1,4}/(\d{1,6})/?", urlsplit(resource).path)
        if slug and page and urlsplit(resource).hostname == "www.mdpi.com":
            stem = f"{slug[0]}-{int(page[1]):02d}-{int(page[2]):05d}"
            root = f"https://mdpi-res.com/d_attachment/{slug[0]}/{stem}/article_deploy/{stem}"
            links = [root + ".pdf", root + "-v2.pdf", *links]
    return [link for link in dict.fromkeys(links) if link.startswith("https://")]


def repository_copies(doi, title, stop, deadline):
    """Find public repository copies for a verified DOI."""
    endpoint = "https://api.openaire.eu/graph/v4/research-products?" + urlencode({
        "filter": "ids.doi:" + doi, "select": "mainTitle,instances", "page_size": 2,
    })
    output = BytesIO()
    try:
        fetch_public(endpoint, {"Accept": "application/json"}, output=output, stop=stop, deadline=deadline)
        results = json.loads(output.getvalue()).get("results", [])
    except (InputError, OSError, ValueError):
        return []
    return list(dict.fromkeys(url for result in results if tokens(result.get("mainTitle", "")) == tokens(title)
                             for item in result.get("instances", []) for url in item.get("urls", [])
                             if isinstance(url, str) and urlsplit(url).scheme == "https"
                             and urlsplit(url).path.casefold().endswith(".pdf")))


def fetch_cited_pdf(url, title, stop, deadline):
    if (stop is not None and stop.is_set()) or (deadline is not None and time.monotonic() >= deadline):
        return None
    parsed = urlsplit(url)
    if parsed.hostname == "github.com":
        match = re.fullmatch(r"/([^/]+/[^/]+)/blob/(.+)", parsed.path)
        if match:
            url = f"https://raw.githubusercontent.com/{match[1]}/{match[2]}"
    try:
        document = PublicDocument.fetch(url, stop=stop, deadline=deadline)
    except (InputError, OSError, ValueError):
        return None
    if matches_document_title(document, title):
        return document
    if not document.markup or not page_matches_title(document, title):
        return None
    for link in document.markup.pdf_links()[:3]:
        try:
            pdf = PublicDocument.fetch(link, stop=stop, deadline=deadline)
        except (InputError, OSError, ValueError):
            continue
        if matches_document_title(pdf, title):
            return pdf
    return None


def page_matches_title(document, title):
    observed = " ".join((document.markup.citation_title, document.label,
                         *(value for tag, value in document.markup.parts if tag.startswith("h"))))
    return f" {' '.join(tokens(title))} " in f" {' '.join(tokens(observed))} "
