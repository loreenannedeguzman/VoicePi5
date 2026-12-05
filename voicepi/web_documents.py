"""Prepare public documents for a cited overview or a browser download."""
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from html.parser import HTMLParser
from io import BytesIO
from pathlib import PurePosixPath
import re
from urllib.parse import parse_qs, unquote, urlencode, urljoin, urlsplit
from pypdf.errors import PyPdfError

from .answer import checked_quote, supplied_record
from .capabilities import MAX_HTTP, fetch_public
from .extract import InputError, extract, line_parts, normalized, pdf_parts, sha, text, visible_html
from .index import STOP, tokens


FORMATS = {".csv", ".tsv", ".docx", ".xlsx", ".pptx", ".json", ".md", ".pdf", ".txt"}
MEDIA_SUFFIX = {"application/pdf": ".pdf", "text/csv": ".csv", "text/tab-separated-values": ".tsv",
                "text/plain": ".txt", "application/json": ".json", "text/markdown": ".md",
                **{"application/vnd.openxmlformats-officedocument." + mime: suffix for mime, suffix in
                   [("wordprocessingml.document", ".docx"), ("spreadsheetml.sheet", ".xlsx"),
                    ("presentationml.presentation", ".pptx")]}}
RELATED_KINDS = {"essay", "paper", "article", "pdf", "report", "document"}
REFERENCE_LINE = re.compile(r"^(?:references|external links|see also|further reading|bibliography)\b", re.I)


class PublicMarkup(HTMLParser):
    excluded = {"aside", "footer", "header", "nav", "script", "style", "svg", "template", "head"}

    def __init__(self, raw, base=""):
        super().__init__(convert_charrefs=True)
        self.base = base
        self.ignored = []
        self.block = None
        self.parts = []
        self.title = ""
        self.citation_title = ""
        self.citation_authors = []
        self.published_at = ""
        self.pdf_urls = []
        self.anchors = []
        self.anchor = None
        self.feed(text(raw))
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = set((attrs.get("class") or "").split())
        if tag == "meta":
            value = attrs.get("content", "")
            field = attrs.get("name", "").casefold().removeprefix("bepress_")
            time_field = (attrs.get("property") or attrs.get("itemprop") or field).casefold()
            if value and not self.published_at and time_field in {"article:published_time", "datepublished", "parsely-pub-date"}:
                self.published_at = value.strip()
            if value and field == "citation_title":
                self.citation_title = value
            elif value and field == "citation_pdf_url":
                self.pdf_urls.append(urljoin(self.base, value))
            elif value and field == "citation_author":
                self.citation_authors.append(" ".join(value.split()))
        if tag == "a" and (href := attrs.get("href")):
            self.anchor = href, classes, []
        if tag == "title":
            self.block = tag, []
        elif self.ignored or tag in self.excluded or classes & {"hatnote", "infobox", "toc", "reflist", "mw-references-wrap"}:
            if tag not in {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}:
                self.ignored.append(tag)
        elif tag in {"p", "h1", "h2", "h3", "h4"}:
            self.block = tag, []

    def handle_data(self, data):
        if self.anchor:
            self.anchor[2].append(data)
        if self.block:
            self.block[1].append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.anchor:
            href, classes, parts = self.anchor
            self.anchors.append((urljoin(self.base, href), classes, " ".join("".join(parts).split())))
            self.anchor = None
        if self.block and self.block[0] == tag:
            value = " ".join("".join(self.block[1]).split())
            if tag == "title":
                self.title = value
            elif not self.ignored:
                self.parts.append((tag, value))
            self.block = None
        if self.ignored and self.ignored[-1] == tag:
            self.ignored.pop()

    def prose(self):
        parts = []
        for tag, value in self.parts:
            if tag.startswith("h") and REFERENCE_LINE.search(value):
                break
            if tag == "p" and len(value) >= 65:
                parts.append(value)
        return "\n\n".join(parts)

    def pdf_links(self):
        links = self.pdf_urls + [url for url, _, label in self.anchors
                                 if urlsplit(url).path.lower().endswith(".pdf") or
                                 re.search(r"\b(?:download|full text|view)\s+pdf\b", label, re.I)]
        return list(dict.fromkeys(link for link in links if link.startswith("https://")))

    def abstract(self):
        paragraphs = []
        found = False
        for tag, value in self.parts:
            if tag.startswith("h"):
                if found:
                    break
                found = value.strip(" :").casefold() == "abstract"
            elif found and tag == "p":
                paragraphs.append(value)
        return "\n\n".join(paragraphs).strip()


@dataclass(frozen=True)
class PublicDocument:
    url: str
    content_type: str
    raw: bytes
    suffix: str
    label: str
    prose: str
    markup: PublicMarkup | None

    @classmethod
    def fetch(cls, url, *, stop=None, deadline=None, limit=MAX_HTTP):
        if deadline is None:
            raw, media, canonical = fetch_public(url, limit=limit)
        else:
            output = BytesIO()
            _, media, canonical = fetch_public(url, output=output, limit=limit, stop=stop, deadline=deadline)
            raw = output.getvalue()
        media = media.partition(";")[0].strip().lower()
        suffix = PurePosixPath(urlsplit(canonical).path).suffix.lower()
        markup = PublicMarkup(raw, canonical) if media in {"text/html", "application/xhtml+xml"} else None
        if markup:
            return cls(canonical, media, raw, ".html", markup.title,
                       markup.prose() or visible_html(raw), markup)
        if raw.startswith(b"%PDF-"):
            suffix = ".pdf"
        elif media in MEDIA_SUFFIX:
            suffix = MEDIA_SUFFIX[media]
        if suffix not in FORMATS or not raw:
            raise InputError("This link did not return a supported public document.")
        if suffix == ".pdf" and not raw.startswith(b"%PDF-"):
            raise InputError("The public link did not return PDF bytes.")
        if suffix in {".docx", ".xlsx", ".pptx"} and not raw.startswith(b"PK\x03\x04"):
            raise InputError("The public link did not return an Office document.")
        name = PurePosixPath(unquote(urlsplit(canonical).path)).stem
        return cls(canonical, media, raw, suffix, name, "", None)

    def sections(self):
        if self.markup:
            return list(line_parts(self.prose, "web text"))
        return [(part.locator, part.text) for part in extract("source" + self.suffix, self.raw, pdf_layout=False)
                if part.kind != "visual"]

    def attachment(self, title):
        if self.markup:
            if len(self.prose.strip()) < 65:
                raise InputError("The public page did not contain enough readable text to save.")
            raw = (title + "\nSource: " + self.url + "\n\n" + self.prose + "\n").encode()
            suffix = ".txt"
        else:
            raw, suffix = self.raw, self.suffix
        stem = re.sub(r"[^a-zA-Z0-9 ._-]+", " ", title).strip(" ._-")
        stem = re.sub(r"\s+", " ", stem)[:85].rstrip(" ._-")
        stem = re.sub(r"\.(?:pdf|txt|md|csv|tsv|docx|pptx|xlsx|json|html?)$", "", stem, flags=re.I)
        return (stem or "Public document") + suffix, raw


def overview_records(document, title, *, pdf_page_limit=None):
    stamp = datetime.now(timezone.utc).isoformat()
    digest = sha(document.raw)
    if pdf_page_limit is not None and document.suffix == ".pdf":
        sections = [(locator, body) for locator, body in pdf_parts(document.raw, layout=False, max_pages=pdf_page_limit, ocr=False)
                    if body.strip()]
    else:
        sections = document.sections()
    return [{**supplied_record("", title, body, kind="external", url=document.url),
             "locator": locator, "digest": digest, "retrieved_at": stamp, "web_title": title}
            for locator, body in sections], len(sections)


def overview_passages(records, *, focus=()):
    sentences = []
    for section, record in enumerate(records):
        split = re.split(r"^\s*(?:(?:[IVXL]+|\d+)\.\s+)?(?:references|bibliography|works cited)\s*$",
                         record["text"], maxsplit=1, flags=re.I | re.M)
        value = " ".join(split[0].split())
        for sentence in re.split(r"(?<=[.!?])\s+(?=[“\"A-Z0-9¿¡])", value):
            sentence = sentence.strip()
            if not (60 <= len(sentence) <= 240 and re.search(r"[.!?][”\"]?$", sentence)):
                continue
            if re.search(r"https?://|^\[|\b(?:ISBN|OCLC|jump to content|this article is about|for the .* see|in\s*proceedings)\b", sentence, re.I):
                continue
            words = set(tokens(sentence)) - STOP
            if len(words) >= 6 and checked_quote(sentence, record):
                sentences.append((section, record, sentence, words))
        if len(split) > 1:
            break
    if not sentences:
        return []
    terms = Counter(word for _, _, _, words in sentences for word in words)
    selected = []
    used = set()
    groups = min(4, len(sentences))
    for group in range(groups):
        candidates = sentences[len(sentences) * group // groups:len(sentences) * (group + 1) // groups]
        _, record, sentence, words = max(candidates, key=lambda item: (
            sum(min(terms[word], 8) for word in item[3] - used) / max(10, len(item[3])) +
            0.35 * len(item[3].intersection(focus)),
            -abs(len(item[2]) - 135),
        ))
        if sentence not in {quote for _, quote in selected}:
            selected.append((record, sentence))
            used.update(words)
    return selected


def paper_passages(records):
    """Prefer the authors' abstract and conclusions for a concise paper overview."""
    abstract = re.compile(r"^\s*abstract\b[ \t:—–-]*", re.I | re.M)
    conclusions = re.compile(r"^\s*(?:(?:\d+\.?|[IVXL]+\.)\s+)?conclusions?[^\n]{0,38}\n", re.I | re.M)
    next_heading = re.compile(r"^\s*(?:(?:\d+\.?|[IVXL]+\.)\s+)?(?:introduction|references|"
                              r"bibliography|acknowledg\w+|appendix|index terms|keywords)\b", re.I | re.M)
    excerpts = []
    for heading, candidates, count in ((abstract, records[:2], 3), (conclusions, records, 2)):
        for record in candidates:
            found = heading.search(record["text"])
            if not found:
                continue
            section = next_heading.split(record["text"][found.end():], maxsplit=1)[0][:3400]
            picks = overview_passages([{**record, "text": section}])
            excerpts.extend((record, quote) for _, quote in picks[:count] if checked_quote(quote, record))
            if picks:
                break
    if len(excerpts) >= 2:
        return list(dict((quote, (record, quote)) for record, quote in excerpts).values())
    return overview_passages(records)


def paper_results_passages(records):
    """Surface short source passages that report numeric evaluation results."""
    metric = re.compile(
        r"\b(?:RMSE|MAE|MAPE|MSE|F1(?:[ -]score)?|R\^?2|accuracy|precision|recall|AUC|decision cost)"
        r"\s*(?:(?:value of|of|was|is|=|:|≈)\s*|\s+)?[-−]?\d+(?:\.\d+)?", re.I)
    candidates = {}
    for record in records:
        body = re.split(r"(?im)^\s*(?:(?:[IVXL]+|\d+)\.\s*)?(?:references|bibliography|works cited)[ \t]*$",
                        record["text"], maxsplit=1)
        for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z“\"])", " ".join(body[0].split())):
            sentence = sentence.strip()
            metrics = metric.findall(sentence)
            if 35 <= len(sentence) <= 300 and metrics and checked_quote(sentence, record):
                score = (len(metrics), bool(re.search(r"\b(?:achiev\w*|perform\w*|recorded|outperform\w*)\b", sentence, re.I)))
                candidates.setdefault(sentence, (score, record))
        if len(body) > 1:
            break
    return [(record, sentence) for sentence, (_, record) in
            sorted(candidates.items(), key=lambda entry: entry[1][0], reverse=True)[:3]]


def related_documents(title, kind, document=None, *, stop=None, deadline=None, include_pages=False):
    """Find candidate originals by the observed title and the requested format."""
    if kind not in RELATED_KINDS:
        return []
    wanted = set(tokens(title)) - STOP
    if not wanted:
        return []
    query = '"' + title[:150].replace('"', '') + '" pdf'
    endpoint = "https://lite.duckduckgo.com/lite/?" + urlencode({"q": query})
    anchors = [(url, label) for url, _, label in document.markup.anchors] if document and document.markup else []
    try:
        if deadline is None:
            raw, _, canonical = fetch_public(endpoint)
        else:
            output = BytesIO()
            _, _, canonical = fetch_public(endpoint, output=output, stop=stop, deadline=deadline)
            raw = output.getvalue()
        anchors.extend((url, label) for url, classes, label in PublicMarkup(raw, canonical).anchors
                       if "result-link" in classes)
    except (InputError, OSError):
        pass
    ranked = {}
    title_words = tokens(title)
    for url, label in anchors:
        parsed = urlsplit(url)
        if parsed.hostname in {"duckduckgo.com", "www.duckduckgo.com", "lite.duckduckgo.com"} and parsed.path == "/l/":
            url = parse_qs(parsed.query).get("uddg", [""])[0]
            parsed = urlsplit(url)
        if parsed.scheme != "https" or not parsed.hostname:
            continue
        pdf = parsed.path.lower().endswith(".pdf")
        label_words = tokens(re.sub(r"^pdf\s+", "", label, flags=re.I))
        truncated_match = label.rstrip().endswith(("...", "…")) and len(label_words) >= 5 and (
            title_words[:len(label_words)] == label_words)
        if not pdf and not (include_pages and label_words == title_words):
            continue
        if not wanted <= set(tokens(label + " " + re.sub(r"[^\w]+|_", " ", unquote(parsed.path)))) and not truncated_match:
            continue
        exact_label = normalized(label).strip(" .\"“”") == normalized(title)
        ranked[url] = (parsed.hostname.endswith((".edu", ".gov", ".ac.uk")), pdf, exact_label)
    return sorted(ranked, key=ranked.get, reverse=True)[:5 if include_pages else 3]


def matches_document_title(document, title):
    wanted = set(tokens(title)) - STOP
    if document.suffix != ".pdf" or not wanted:
        return False
    try:
        _, first_page = next(pdf_parts(document.raw, layout=False, max_pages=1), ("", ""))
    except (PyPdfError, ValueError):
        return False
    phrase = " ".join(tokens(normalized(title)))
    opening = " " + " ".join(tokens(first_page)) + " "
    return len(first_page) >= 400 and (" " + phrase + " ") in opening
