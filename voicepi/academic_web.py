"""Find and read university pages for comparisons and program discovery."""

from concurrent.futures import ThreadPoolExecutor
from base64 import urlsafe_b64decode
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import parse_qs, urlencode, urlsplit
from xml.etree import ElementTree

from .capabilities import evidence_for_public_page, fetch_public
from .extract import InputError, text
from .hermes import Interrupted


LOCAL_ONLY = re.compile(r"\b(?:offline|(?:only|solely|exclusively) (?:from |using )?(?:the )?"
                        r"(?:local|attached|selected|uploaded) (?:documents?|files?|zip|sources?)|"
                        r"(?:without|do not|don't) (?:using |use |search |searching |browse |browsing )?(?:the )?(?:web|internet))\b", re.I)
INSTITUTION = re.compile(r"\b(?:universit(?:y|ies)|colleges?|schools?|institutions?|peer(?:s| institutions?)|benchmark(?:s|ing)?)\b", re.I)
COMPARE = re.compile(r"\b(?:compare|comparison|contrast|benchmark|stack up|overstaffed|understaffed)\b", re.I)
PROGRAM = re.compile(r"\b(?:where else (?:is|are|can|do)|(?:which|what|other) (?:universit(?:y|ies)|schools?|colleges?|institutions?)\b.*?\b(?:teach|offer|run)|"
                     r"(?:is|are)\b.*?\b(?:original|unique|first of its kind))\b", re.I)


class SearchLinks(HTMLParser):
    def __init__(self, *, duckduckgo=False):
        super().__init__(convert_charrefs=True)
        self.urls = []
        self.duckduckgo = duckduckgo

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag != "a" or self.duckduckgo and "result__a" not in attrs.get("class", "").split():
            return
        href = attrs.get("href", "")
        parsed = urlsplit(href)
        if parsed.hostname in {"duckduckgo.com", "html.duckduckgo.com"} and parsed.path == "/l/":
            href = parse_qs(parsed.query).get("uddg", [""])[0]
        elif parsed.hostname == "www.bing.com" and parsed.path == "/ck/a":
            wrapped = parse_qs(parsed.query).get("u", [""])[0]
            if wrapped.startswith("a1"):
                try:
                    href = urlsafe_b64decode(wrapped[2:] + "===").decode()
                except (ValueError, UnicodeError):
                    return
        if institution_domain(href):
            self.urls.append(href.split("#", 1)[0])


def institution_domain(url):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname:
        return ""
    match = re.search(r"(?:^|\.)([^.]+\.(?:edu|ac\.[a-z]{2}|edu\.[a-z]{2}))$", parsed.hostname)
    return match[1] if match else ""


def search(query):
    for base, duckduckgo in (("https://search.brave.com/search?", False), ("https://html.duckduckgo.com/html/?", True)):
        try:
            raw, _, _ = fetch_public(base + urlencode({"q": query}))
        except (InputError, OSError):
            continue
        parser = SearchLinks(duckduckgo=duckduckgo)
        parser.feed(text(raw))
        if parser.urls:
            return list(dict.fromkeys(parser.urls))
    raw, _, _ = fetch_public("https://www.bing.com/search?" + urlencode({"q": query + " site:edu"}))
    parser = SearchLinks()
    parser.feed(text(raw))
    if parser.urls:
        return list(dict.fromkeys(parser.urls))
    raw, _, _ = fetch_public("https://www.bing.com/search?" + urlencode({"q": query + " site:edu", "format": "rss"}))
    try:
        root = ElementTree.fromstring(raw)
    except ElementTree.ParseError:
        return []
    return [url for entry in root.findall(".//item") if (url := entry.findtext("link")) and institution_domain(url)]


def read_sources(queries, question, stop, *, staffing=False):
    def discover(query):
        try:
            return search(query)
        except (InputError, OSError, ValueError):
            return []

    candidates = {}
    for query in queries:
        if stop.is_set():
            raise Interrupted("Request was stopped")
        for url in discover(query):
            candidates.setdefault(institution_domain(url), url)
        if len(candidates) >= 5:
            break

    def read(url):
        if stop.is_set():
            raise Interrupted("Request was stopped")
        try:
            found = evidence_for_public_page(url, question)
        except (InputError, OSError, ValueError):
            return []
        topical = re.compile(r"\b(?:departments?|dean|provost|organizational chart)\b", re.I) if staffing else re.compile(
            r"\b(?:bachelor|undergraduate)\b", re.I)
        relevant = [record for record in found if institution_domain(record.get("url", "")) == institution_domain(url)
                    and urlsplit(record["url"]).path.strip("/") and topical.search(record["text"])]
        return relevant

    with ThreadPoolExecutor(max_workers=5) as pool:
        groups = [group for group in pool.map(read, list(candidates.values())[:7]) if group]
        if len(groups) < 3:
            seen = {institution_domain(group[0]["url"]) for group in groups}
            urls = [url for url in catalog_matches(queries, staffing=staffing) if institution_domain(url) not in seen]
            groups.extend(group for group in pool.map(read, urls[:4]) if group)
    return [record for group in groups[:5] for record in group[:2]]


def catalog_matches(queries, *, staffing):
    directory = Path(__file__).with_name("academic-sources.json")
    entries = json.loads(directory.read_text(encoding="utf-8"))
    wanted = set(re.findall(r"[a-z]+", " ".join(queries).casefold())) - {
        "a", "academic", "and", "university", "school", "college", "of", "degree", "departments", "department", "dean", "chairs",
        "leadership", "bachelor", "undergraduate",
    }
    matches = []
    for entry in entries:
        topics = set(entry["topics"].split())
        common = wanted & topics
        if len(common) >= 2 and ("departments" in topics) == staffing:
            matches.append((len(common), entry["url"]))
    return [url for _, url in sorted(matches, key=lambda item: -item[0])]


def degree_title(records, queries):
    subject = set(re.findall(r"[a-z]+", queries[0].casefold())) - {"bachelor", "university", "program", "degree"}
    for record in records:
        for line in record["text"].splitlines():
            words = set(re.findall(r"[a-z]+", line.casefold()))
            if "ai" in words:
                words.update({"artificial", "intelligence"})
            title = line.strip()
            if ((re.match(r"^(?:Bachelor\b|B\.?\s*S\.?\s+in\b)", title, re.I)
                 or re.search(r"[, ]+BS[A-Z]{2,7}(?:\)|\b)$", title)) and len(title) <= 130
                    and len(subject & words) >= min(2, len(subject))):
                return record, title
    return None


def leadership_roles(records):
    roles = {}
    pattern = re.compile(r"^(?:department chair(?:\s+of\s+|,\s*)|(?:associate|assistant) dean for\s+|"
                         r"(?:director|head)\s*(?:,|of)\s*|chief of staff\b)", re.I)
    for record in records:
        lines = [line.strip() for line in record["text"].splitlines() if line.strip()]
        for index, line in enumerate(lines):
            if not pattern.match(line) or len(line) > 120:
                continue
            quote = line
            if line.endswith(",") and index + 1 < len(lines) and len(lines[index + 1]) <= 70:
                quote = line + "\n" + lines[index + 1]
            label = " ".join(quote.split())
            if not label.endswith(","):
                roles.setdefault(label.casefold(), (label, record, quote))
    chair = [label for label in roles if label.casefold().startswith("department chair")]
    support = [label for label in roles if label not in chair]
    return [roles[label] for label in chair[:3] + support[:3]]
