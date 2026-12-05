"""Retrieve recent, topic-matched preprint metadata from arXiv."""
from datetime import datetime, timezone
from difflib import SequenceMatcher
import re
import threading
import time
from urllib.parse import urlencode, urlsplit
from xml.etree import ElementTree

from .capabilities import fetch_public
from .extract import InputError
from .hermes import Interrupted
from .index import STOP, tokens

ATOM = "{http://www.w3.org/2005/Atom}"
API = "https://export.arxiv.org/api/query"
_feed_lock = threading.Lock()
_last_feed_request = 0.0
PAPERS = re.compile(r"\b(?:papers?|preprints?|articles?|publications?|research(?:es)?|studies)\b", re.I)
ARXIV_ID = r"(?:\d{4}\.\d{4,5}|[a-z-]+(?:\.[a-z]{2})?/\d{7})(?:v[1-9]\d*)?"
ARXIV_HOSTS = {"arxiv.org", "www.arxiv.org", "export.arxiv.org"}
SPOKEN_ARCHIVE = re.compile(r"\b(?:in|on|from)\s+archive\s*[.!?]*\s+(?:on|about|for|regarding)\b", re.I)
ARXIV_SOURCE = re.compile(r"\barxiv\b", re.I)
TITLE_WORDS = STOP | {"paper", "preprint", "article", "arxiv", "model", "models", "pdf"}
SUMMARY_TAIL = re.compile(r"(?:[.,]?\s+(?:and|then)\s+(?:please\s+)?|[.!?]+\s*)"
                          r"(?:summari[sz]e(?:\s+(?:it|the paper))?|give me (?:a |the )?summary)\b", re.I)


def normalize_source(question):
    if (PAPERS.search(question) and not re.search(r"\b(?:zip|local|uploaded|selected)\b", question, re.I)
            and re.search(r"\b(?:search|find|look|latest|current|recent|newest)\b", question, re.I)):
        return SPOKEN_ARCHIVE.sub(lambda match: re.sub(r"\barchive[\s.!?]+", "arXiv ", match[0], flags=re.I), question)
    return question


def arxiv_request(question):
    question = normalize_source(question)
    if not PAPERS.search(question) or not ARXIV_SOURCE.search(question):
        return None
    question = re.sub(r"\s+\b(?:on|from|via)\s+(?:the\s+)?(?:web|internet)\b", "", question, flags=re.I)
    match = re.search(r"\barxiv\s*[.!?]*\s+(?:on|about|for|regarding)\s+([^.!?]+)", question, re.I)
    if match:
        subject = match[1].strip()
        if not PAPERS.search(subject):
            return subject[:160]
    match = re.search(r"\b(?:papers?|preprints?|articles?|publications?|research(?:es)?|studies)"
                      r"\s+(?:on|about|regarding)\s+([^.!?]+)", question, re.I)
    return re.sub(r"\s+(?:in|on|from) arxiv\b.*$", "", match[1], flags=re.I).strip()[:160] if match else ""


def arxiv_pdf_url(url):
    parsed = urlsplit(url)
    match = re.fullmatch(rf"/(?:abs|pdf)/({ARXIV_ID})(?:\.pdf)?/?", parsed.path, re.I)
    if parsed.scheme == "https" and parsed.hostname in ARXIV_HOSTS and match:
        return "https://arxiv.org/pdf/" + match[1]
    return ""


def paper_title_request(question):
    title = SUMMARY_TAIL.split(question, maxsplit=1)[0]
    title = re.sub(r"^(?:please\s+|can you\s+|could you\s+)*(?:download|save|open|show|summari[sz]e|"
                   r"(?:give(?: me)?|what is|what's) (?:a |the )?summary (?:of|for))\s+", "", title, count=1, flags=re.I)
    title = re.sub(r"^(?:(?:the|this|that)\s+)?(?:arxiv\s+)?(?:paper|preprint|article|pdf)\s+(?:titled\s+)?", "", title, flags=re.I)
    title = re.sub(r"\s+(?:paper|preprint|article|pdf)[.!?]*$", "", title, flags=re.I)
    return re.sub(r"^(?:the|a)\s+", "", title, flags=re.I).strip(" .!?\"“”")[:180]


def paper_title_terms(title):
    return {word for word in tokens(title) if word not in TITLE_WORDS and len(word) > 2}


def spoken_title_fragment(wanted, observed):
    compact = "".join(wanted)
    if len(compact) < 5:
        return False
    # Match whole title words even when speech joins letters or splits an acronym.
    boundaries = {0}
    offset = 0
    for word in observed:
        offset += len(word)
        boundaries.add(offset)
    title = "".join(observed)
    return any(start + len(compact) in boundaries and title.startswith(compact, start) for start in boundaries)


def title_matches(title, candidates):
    wanted = tokens(title)
    if not wanted:
        return []
    exact = []
    fragments = []
    similar = []
    words = paper_title_terms(title)
    for source in candidates:
        observed = tokens(source.title)
        if observed == wanted or (len(wanted) >= 2 and observed[:len(wanted)] == wanted):
            exact.append(source)
            continue
        if words and spoken_title_fragment(wanted, observed):
            fragments.append(source)
            continue
        useful = paper_title_terms(source.title)
        overlap = words & useful
        if len(overlap) >= 3 and len(overlap) >= .72 * min(len(words), len(useful)):
            run = SequenceMatcher(None, wanted, observed, autojunk=False).find_longest_match().size
            if run >= 4:
                similar.append((run, source))
    if exact:
        return exact
    if fragments:
        return fragments
    similar.sort(key=lambda match: match[0], reverse=True)
    if len(similar) > 1 and similar[0][0] >= similar[1][0] + 2:
        return [similar[0][1]]
    return [source for _, source in similar]


def paper_reference(title, candidates, active=None):
    """Resolve a named result, with a narrow spoken fallback to the selected paper."""
    requested = paper_title_request(title)
    matches = title_matches(requested, candidates)
    if matches:
        return matches
    words = tokens(requested)
    if active not in candidates or not active or len(words) != 1 or not 5 <= len(words[0]) <= 12:
        return []
    prefix = tokens(active.title.partition(":")[0])
    if len(prefix) != 1 or abs(len(prefix[0]) - len(words[0])) > 1:
        return []
    if not re.fullmatch(r"[a-z]+", words[0]) or not re.fullmatch(r"[a-z]+", prefix[0]):
        return []
    consonants = re.sub(r"[aeiou]", "", words[0])
    if len(consonants) < 3 or consonants != re.sub(r"[aeiou]", "", prefix[0]):
        return []
    alternatives = [source for source in candidates if (head := tokens(source.title.partition(":")[0]))
                    and len(head) == 1 and re.sub(r"[aeiou]", "", head[0]) == consonants]
    return [active] if alternatives == [active] else []


def latest_papers(topic, count=5):
    phrase = " ".join(re.findall(r"[A-Za-z0-9]+(?:[-+][A-Za-z0-9]+)*", topic))
    if not phrase:
        raise InputError("Which topic should I search on arXiv?")
    variants = [phrase]
    if phrase.lower().endswith(" models"):
        variants.append(phrase[:-1])
    focus = {word.casefold() for word in re.findall(r"[A-Za-z0-9]+", phrase)
             if len(word) > 2 and word.casefold() not in {"the", "and", "model", "models", "method", "methods", "study", "studies"}}
    exact = " OR ".join(f'{field}:"{variant}"' for variant in variants for field in ("ti", "abs"))
    title_filter = " OR ".join("ti:" + word for word in sorted(focus))
    query = f"({exact}) AND ({title_filter})" if focus else exact
    papers, checked_at = atom_papers({
        "search_query": query, "sortBy": "submittedDate",
        "sortOrder": "descending", "max_results": count * 3,
    })
    matching = []
    for item in papers:
        if focus and not focus.intersection(re.findall(r"[a-z0-9]+", item["title"].casefold())):
            continue
        whole = " ".join(re.findall(r"[a-z0-9]+", (item["title"] + " " + item["abstract"]).casefold()))
        if any(re.search(r"\b" + re.escape(" ".join(re.findall(r"[a-z0-9]+", wording.casefold()))) + r"\b", whole)
               for wording in variants):
            matching.append(item)
    return sorted(matching, key=lambda item: item["date"], reverse=True)[:count], checked_at


def find_paper_titles(title):
    words = tokens(title)
    if len(paper_title_terms(title)) < 3:
        return []
    # The end of a spoken title often retains its descriptive subtitle when the acronym is misheard.
    phrase = " ".join(words[-4:])
    papers, _ = atom_papers({"search_query": f'ti:"{phrase}"', "max_results": 10})
    return papers


def paper_metadata(url):
    pdf = arxiv_pdf_url(url)
    if not pdf:
        return {}
    identity = pdf.removeprefix("https://arxiv.org/pdf/")
    papers, _ = atom_papers({"id_list": identity, "max_results": 1})
    exact = next((item for item in papers if arxiv_pdf_url(item["url"]) == pdf), None)
    if exact or re.search(r"v\d+$", identity):
        return exact or {}
    return next((item for item in papers if re.sub(r"v\d+$", "", arxiv_pdf_url(item["url"])) == pdf), {})


def atom_papers(parameters, *, stop=None):
    global _last_feed_request
    with _feed_lock:
        delay = max(0.0, _last_feed_request + 3.0 - time.monotonic())
        if stop is not None:
            if stop.wait(delay):
                raise Interrupted("Request was stopped")
        elif delay:
            time.sleep(delay)
        _last_feed_request = time.monotonic()
        response, _, _ = fetch_public(API + "?" + urlencode(parameters), {"Accept": "application/atom+xml"}, stop=stop)
    try:
        root = ElementTree.fromstring(response)
    except ElementTree.ParseError as exc:
        raise InputError("arXiv did not return a readable results feed.") from exc
    retrieved = datetime.now(timezone.utc)
    papers = {}
    for entry in root.findall(ATOM + "entry"):
        title = " ".join(entry.findtext(ATOM + "title", "").split())
        published = entry.findtext(ATOM + "published", "")
        abstract = " ".join(entry.findtext(ATOM + "summary", "").split())
        address = entry.findtext(ATOM + "id", "")
        url = urlsplit(address)
        try:
            stamp = datetime.fromisoformat(published.replace("Z", "+00:00"))
        except ValueError:
            continue
        # Atom IDs may use HTTP. Always emit the versioned HTTPS landing page.
        canonical = "https://arxiv.org" + url.path
        if (not title or stamp.tzinfo is None or stamp > retrieved or url.hostname not in ARXIV_HOSTS
                or not arxiv_pdf_url(canonical) or not url.path.startswith("/abs/")):
            continue
        paper_id = re.sub(r"v\d+$", "", url.path)
        authors = tuple(name for author in entry.findall(ATOM + "author")
                        if (name := " ".join(author.findtext(ATOM + "name", "").split())))
        papers.setdefault(paper_id, {"title":title, "date":stamp.date().isoformat(),
                                     "url":canonical, "abstract":abstract[:1800], "authors":authors})
    return list(papers.values()), retrieved.isoformat()
