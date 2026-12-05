"""Turn-local routing for public information and timestamped data sources."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
from urllib.parse import parse_qs, quote, unquote, urlencode, urlsplit
from xml.etree import ElementTree
from zoneinfo import TZPATH, ZoneInfo

from .capabilities import fetch_public, web_search
from .extract import InputError, normalized, text
from .index import STOP, tokens
from .web_context import title_key, web_action


PRIVATE = re.compile(r"\b(?:BM25|uploaded|attached|my|our|inbox|Gmail|Raspberry Pi|selected|the ZIP|"
                     r"these files|the workbook|the folder|local (?:files?|documents?|folders?|copy)|"
                     r"(?:this|that|these|the provided) (?:file|document|paper|report|curriculum|results|findings))\b", re.I)
FRESH = re.compile(r"\b(?:latest|today|current|recent|right now|breaking news)\b", re.I)
CLOCK = re.compile(r"^(?:(?:what(?:'s| is)|tell me)\s+)?(?:the )?(?:current )?(?:local )?time in (.+?)[.?!]*$", re.I)
OFFICE = re.compile(r"^who (?:is|serves as) (?:the )?(?:current )?(?:president|prime minister|governor|mayor)\b", re.I)
EVENTS = re.compile(r"\bearthquakes?\s+(?:near|in|around)\s+(.+?)[.?!]*$", re.I)
WEATHER = re.compile(r"\b(?:weather(?:\s+(?:forecast|report|outlook))?|forecast|will it rain)\s+"
                     r"(?:like\s+)?(?:for|in|at|around)\s+(.+?)(?=[.!?]|\s+(?:today|tomorrow|right now|this evening|this afternoon)\b|$)", re.I)
NEWS_EVENT = re.compile(r"\b(?:deadly|fatal|breaking|reported)\s+(?:explosion|blast|fire|crash|accident|incident)\b", re.I)
EVERGREEN = re.compile(r"^(?:what(?:'s| is) (?:the )?(?:plot|story|synopsis) of|tell me about|"
                       r"(?:please )?(?:find|give(?: me)?|show(?: me)?) (?:some |a |brief |basic )*information (?:about|on))\s+", re.I)
PONTIFF = re.compile(r"^(?:(?:who is|tell me about)\s+)?pope\s+"
                      r"(?P<name>[A-Za-z]+(?:\s+[A-Za-z]+)?(?:\s+(?:[IVXLCDM]+|the (?:Great|First)))?)$", re.I)
PONTIFF_DIRECTORY = "https://www.vatican.va/content/vatican/en/holy-father.html"
ORDINAL_WORDS = ("first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth "
                 "thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth twentieth").split()
DATE = re.compile(r"\b(?:20\d\d-\d{2}-\d{2}|\d{1,2}[ -]+[a-z]{3,9}[ -]+20\d\d|"
                  r"[a-z]{3,9} +\d{1,2},? +20\d\d)\b", re.I)
PUBLICATION_INDEXES = {
    "opus dei": "https://opusdei.org/en/category/prelate-of-opus-dei/fernando-ocariz/pastoral-letters-and-messages",
}
OFFICIAL_SITES = {
    "the holy see": ("https://www.vatican.va/content/vatican/en.html", "https://www.doctrinafidei.va/en/documenti.html"),
    "opus dei": ("https://opusdei.org/en/", "https://opusdei.org/en-us/article/pastoral-letters-prelate-fernando-ocariz-collected/"),
}
SITE_NAMES = dict.fromkeys(("vatican", "vatican va", "vatican vow", "holy see", "the vatican"), "the holy see")
SITE_NAMES["opus day"] = "opus dei"
PLANNER = """Plan source retrieval for a voice assistant. Return one JSON object and use no tools.
Interpret the user's new request using the active public source only when it refers to that source or its subject.
Choose an action from fact, open, download, or none. Use fact for summaries and questions about public topics.
Choose none for private/local document work, greetings, or tasks requiring writing, publication, mail, or code.
For a site followed by a request for a document, use download and name the site separately.
Return {"action":"fact|open|download|none","subject":"short entity or exact named title",
"queries":["concise standalone search query", "alternative search terms if warranted"],
"use_active_source":false,"site":"publisher or institution named by the user, or empty","current":false}.
For current legal or legislative questions, select sources about the present status and do not assume the user's premise.
For an uncertain spoken title, keep the words in the user's request in subject. Use alternative queries only to find
candidate matches, and do not silently replace the title. Do not give answers, URLs, citations, or action receipts."""


@dataclass(frozen=True)
class Lookup:
    kind: str
    subject: str
    fresh: bool = False
    queries: tuple[str, ...] = ()
    site: str = ""
    source_url: str = ""
    day_offset: int = 0
    require_pdf: bool = False


def pontiff_subject(question):
    if not re.search(r"\b(?:biography|profile|information|who is|tell me about)\b", question, re.I):
        return ""
    match = re.search(r"\bpope\s+([^.!?\n]+?)(?=\s+(?:and\s+(?:cite|link|give|include|provide)\b|please\b)|[.!?\n]|$)", question, re.I)
    if not match:
        return ""
    name = match[1].strip()
    ordinal = re.search(r"(?:\s+the)?\s+(" + "|".join(ORDINAL_WORDS) + r"|\d{1,2}(?:st|nd|rd|th))$", name, re.I)
    if ordinal:
        value = ordinal[1].casefold()
        number = ORDINAL_WORDS.index(value) + 1 if value in ORDINAL_WORDS else int(value[:-2])
        roman = ""
        for size, numeral in ((90, "XC"), (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
            whole, number = divmod(number, size)
            roman += numeral * whole
        name = name[:ordinal.start()] + " " + roman
    subject = "Pope " + name.strip()
    return subject if PONTIFF.fullmatch(subject) else ""


def requested(question):
    if PRIVATE.search(question) or re.search(r"https?://", question):
        return None
    question = question.strip()
    if match := CLOCK.fullmatch(question):
        return Lookup("clock", match[1])
    fresh = bool(FRESH.search(question))
    if match := WEATHER.search(question):
        site = "AccuWeather" if re.search(r"\baccu\s*weather\b", question, re.I) else ""
        return Lookup("weather", match[1].strip(" ,"), fresh, site=site,
                      day_offset=int(bool(re.search(r"\btomorrow\b", question, re.I))))
    if re.search(r"\bexchange rate\b", question, re.I):
        return Lookup("exchange", question, fresh)
    if fresh and (match := EVENTS.search(question)):
        return Lookup("earthquakes", match[1], fresh)
    action = web_action(question)
    if subject := pontiff_subject(question):
        return Lookup("pontiff", subject, site="the holy see")
    if match := re.match(r"^(?:finally[, ]+|please\s+)?(?:(?:find|give me|tell me)\s+)?"
                         r"(?:(?:the|this|an)\s+)?(?:(?:latest|new|recent)\s+)?update\s+(?:on|about)\s+([^.!?\n]+)", question, re.I):
        return Lookup("fact", match[1].strip(), True)
    require_pdf = bool(re.search(r"\b(?:give me the pdf|as (?:a |the )?pdf|download (?:a |the )?pdf|encyclical)\b", question, re.I))
    if action == "open" and (site := re.search(r"\b(?:website|web site|homepage|official site)\b", question, re.I)):
        lead = re.sub(r"^(?:please )?(?:open|show|view|visit|go to|navigate to)\s+(?:me )?(?:the )?(?:official )?", "", question[:site.start()], flags=re.I).strip()
        tail = re.sub(r"^\s*(?:of|for)\s+", "", question[site.end():], flags=re.I).strip(" .?!")
        if download := re.search(r"\b(?:download|save)\s+(.+?)(?=[.!?](?:\s|$)|\n|$)", tail, re.I):
            site_name = lead or re.split(r"\s+(?:so that|so you|then|and)\b", tail[:download.start()], maxsplit=1, flags=re.I)[0].strip()
            return Lookup("download", download[1], site=site_name, require_pdf=require_pdf)
        return Lookup("open", lead or tail)
    if action == "download" and re.search(r"\bencyclical\b", question, re.I):
        subject = re.sub(r"^(?:please )?(?:download|save)\s+(?:the )?", "", question, flags=re.I)
        subject = re.split(r"[.!?](?=\s|$)", subject, maxsplit=1)[0]
        return Lookup("download", subject.strip(" .?!"), site="the holy see", require_pdf=True)
    if action == "download" and fresh and re.search(r"\b(?:letter|report|bulletin|statement|release|publication)\b", question, re.I):
        subject = re.sub(r"^(?:please )?(?:download|save)\s+(?:the )?", "", question, flags=re.I)
        return Lookup("download", subject.strip(" .?!"), fresh)
    if OFFICE.search(question):
        return Lookup("official", question, True)
    if NEWS_EVENT.search(question):
        subject = re.sub(r"^(?:please )?(?:tell me about|explain|what (?:happened|do we know) (?:in|about))\s+", "", question, flags=re.I)
        return Lookup("fact", subject.strip(" .?!"), True)
    if action in {"question", "summary"} and fresh:
        if match := re.match(r"^(?:what(?:'s| is)|tell me)\s+(?:the )?(?:latest|recent|current)\s+news\s+(?:on|about)\s+(.+?)[.?!]*$",
                             question, re.I):
            return Lookup("fact", match[1].strip(), True)
        return Lookup("fact", question, True)
    if (match := EVERGREEN.match(question)) and not re.match(r"(?:it|this|that)\b", question[match.end():], re.I):
        subject = re.split(r"[?!.](?:\s|$)", question[match.end():], maxsplit=1)[0]
        film = bool(re.match(r"(?:the )?(?:movie|film)\s+", subject, re.I))
        subject = re.sub(r"^(?:the )?(?:movie|film|group|band)\s+", "", subject, flags=re.I)
        if PONTIFF.fullmatch(subject):
            return Lookup("pontiff", subject, site="the holy see")
        kind = "plot" if re.search(r"\b(?:plot|story|synopsis)\b", match[0], re.I) else "fact"
        return Lookup(kind, subject.strip(" .?!") + (" film" if film else ""))
    if re.match(r"^who is pope\s", question, re.I) and PONTIFF.fullmatch(question.rstrip(" .?!")):
        return Lookup("pontiff", question.rstrip(" .?!"), site="the holy see")
    return None


def planned(payload, active):
    if not isinstance(payload, dict) or payload.get("action") not in {"fact", "open", "download"}:
        return None
    subject, site, queries = payload.get("subject"), payload.get("site"), payload.get("queries")
    if not isinstance(subject, str) or not subject.strip() or len(subject) > 200 or "https://" in subject:
        return None
    queries = tuple(dict.fromkeys(query.strip() for query in queries[:3]
                                  if isinstance(query, str) and 3 <= len(query.strip()) <= 200
                                  and not re.search(r"https?://", query))) if isinstance(queries, list) else ()
    return Lookup(payload["action"], subject.strip(), payload.get("current") is True, queries,
                  site.strip()[:120] if isinstance(site, str) else "", active.url if active and payload.get("use_active_source") is True else "")


def site_roots(name):
    key = normalized(name).strip(" .!?")
    return OFFICIAL_SITES.get(SITE_NAMES.get(key, key), ())


def title_terms(title):
    words = set(tokens(unquote(title))) - STOP
    return {word for word in words if len(word) > 2 and not word.isdecimal()} - {
        "download", "save", "letter", "document", "original", "pdf", "article", "webpage", "website",
    }


def publication_terms(lookup):
    return title_terms(" ".join(publication_title(lookup)))


def publication_title(lookup):
    subject = lookup.subject
    if site_roots(lookup.site) and (topic := re.search(r"\b(?:letter|report|paper|document|statement)\s+(?:on|about)\s+(.+)$", subject, re.I)):
        subject = topic[1]
    key = title_key(subject)
    key = re.sub(r"^(?:(?:the|a|latest|recent|new|original|encyclical|letter|document|pdf)\s+)+", "", key)
    return [word for word in key.removesuffix(" pdf").split() if len(word) > 2]


def close_publication_title(lookup, title):
    """Require an exact adjacent word and a single-character insertion or omission."""
    asked = publication_title(lookup)
    if len(asked) < 2:
        return False
    words = title_key(title).split()
    for offset in range(len(words) - len(asked) + 1):
        pairs = zip(asked, words[offset:offset + len(asked)])
        different = [tuple(sorted((left, right), key=len)) for left, right in pairs if left != right]
        if len(different) == 1:
            short, long = different[0]
            if len(short) >= 5 and len(long) == len(short) + 1 and any(
                    short == long[:i] + long[i + 1:] for i in range(len(long))):
                return True
    return False


def news_candidates(subject, *, stop=None):
    url = "https://www.bing.com/news/search?" + urlencode({"q": subject, "format": "rss"})
    raw, _, _ = fetch_public(url, limit=1024 * 1024, stop=stop)
    records = []
    for item in ElementTree.fromstring(raw).findall(".//item")[:12]:
        destination = item.findtext("link", "")
        parsed = urlsplit(destination)
        if parsed.hostname == "www.bing.com" and parsed.path == "/news/apiclick.aspx":
            destination = parse_qs(parsed.query).get("url", [""])[0]
        if not destination.startswith("https://"):
            continue
        title = item.findtext("title", "").strip()
        date = item.findtext("pubDate", "")
        if title and date:
            try:
                published = parsedate_to_datetime(date)
            except (TypeError, ValueError):
                continue
            if published.tzinfo and published <= datetime.now(timezone.utc) + timedelta(hours=1):
                records.append({"title": title, "url": destination, "published_at": published.isoformat()})
    return records


def news_lead(prose, subject):
    wanted = title_terms(subject) - {"news", "about", "tell", "latest", "report", "today", "current"}
    candidates = []
    event = re.compile(r"\b(?:was|were|has|have|is|are|will|said|announced|reported|died|killed|injured|"
                       r"sentenced|pleaded|voted|approved|resigned|won|lost|confirmed|struck|occurred|began|ended)\b", re.I)
    outcome = re.compile(r"\b(?:injured|deaths?|killed|fatalities|evacuated|rescued|sentenced|pleaded|approved|confirmed)\b", re.I)
    for paragraph in prose.split("\n\n")[:12]:
        for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z])", paragraph):
            sentence = re.sub(r"^[A-Z][A-Z ,]{2,30}\s*(?:[—–]|--)\s+", "", sentence)
            if len(wanted & title_terms(sentence)) < min(3, len(wanted)):
                continue
            spans = [sentence] if re.search(r"[.!?][\"’”']?$", sentence) else []
            spans += [sentence[:marker.start()] for marker in re.finditer(r"[,;:]\s+", sentence)]
            for excerpt in spans:
                if not (8 <= len(excerpt.split()) <= 45 and event.search(excerpt)):
                    continue
                matches = len(wanted & title_terms(excerpt))
                if matches >= min(2, len(wanted)):
                    candidates.append((bool(outcome.search(excerpt)), matches,
                                       excerpt == sentence, -len(excerpt.split()), excerpt))
    if not candidates:
        return ""
    return max(candidates, key=lambda item: item[:-1])[-1]


def pontiff_links(markup, name):
    key = title_key(name)
    return list(dict.fromkeys(url for url, _, label in markup.anchors
                             if title_key(label) == key and urlsplit(url).hostname == "www.vatican.va"
                             and "/en/holy-father/" in urlsplit(url).path))


def sitemap_candidates(source_url, lookup):
    source = urlsplit(source_url)
    if source.scheme != "https" or not source.hostname:
        return []
    words = title_terms(" ".join((lookup.subject, *lookup.queries))) - title_terms(source.hostname) - {
        "what", "when", "where", "which", "current", "latest", "official", "named", "title", "name", "from",
    }
    words = {word for word in words if len(word) >= 4}
    if not words:
        return []
    raw, _, final = fetch_public(f"https://{source.hostname}/sitemap.xml", limit=1024 * 1024)
    if urlsplit(final).hostname != source.hostname:
        return []
    sitemap = ElementTree.fromstring(raw)
    ranked = []
    base_parts = source.path.strip("/").split("/")
    language = base_parts[0] if base_parts and re.fullmatch(r"[a-z]{2}", base_parts[0]) else ""
    for item in sitemap.iter():
        if item.tag.rsplit("}", 1)[-1] != "loc" or not item.text:
            continue
        url = item.text.strip()
        path = urlsplit(url)
        if path.scheme != "https" or path.hostname != source.hostname:
            continue
        if language and not path.path.startswith(f"/{language}/"):
            continue
        slug = unquote(path.path.rstrip("/").rsplit("/", 1)[-1])
        common = {word for word in words if word in slug.casefold()}
        if common:
            ranked.append((-len(common), len(slug), url, slug))
    return [{"title": slug, "url": url} for _, _, url, slug in sorted(set(ranked))[:3]]


class SearchResults(HTMLParser):
    def __init__(self, raw):
        super().__init__(convert_charrefs=True)
        self.url = ""
        self.heading = None
        self.results = []
        self.feed(text(raw))

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            href = dict(attrs).get("href") or ""
            if urlsplit(href).hostname == "r.search.yahoo.com":
                href = unquote(href.split("/RU=", 1)[-1].split("/RK=", 1)[0]) if "/RU=" in href else ""
            self.url = href if href.startswith("https://") else ""
        if tag == "h3":
            self.heading = []

    def handle_data(self, data):
        if self.heading is not None:
            self.heading.append(data)

    def handle_endtag(self, tag):
        if tag == "h3" and self.heading is not None:
            title = " ".join("".join(self.heading).split())
            if title and self.url:
                self.results.append({"title": title, "url": self.url, "snippet": ""})
            self.heading = None
        elif tag == "a":
            self.url = ""


def discover(lookup, *, stop=None):
    subject = lookup.subject
    if lookup.kind == "open":
        subject = "official " + subject
    elif lookup.kind == "official":
        subject = re.sub(r"^who (?:is|serves as) (?:the )?(?:current )?", "", subject, flags=re.I).rstrip(" .?!")
    elif lookup.kind == "download":
        subject = re.sub(r"\blatest\b\s*", "", subject, flags=re.I)
    broad = lookup.fresh or lookup.kind == "open"
    records = []
    if lookup.fresh and lookup.kind == "fact" and not (stop and stop.is_set()):
        try:
            records = news_candidates((lookup.queries or (subject,))[0], stop=stop)
        except (InputError, OSError, ValueError, ElementTree.ParseError):
            pass
    if broad and not records and not (stop and stop.is_set()):
        try:
            url = "https://search.yahoo.com/search?" + urlencode({"p": subject})
            raw, _, _ = fetch_public(url, headers={"Accept": "text/html"}, limit=1024 * 1024)
            records = SearchResults(raw).results[:12]
        except (InputError, OSError, ValueError):
            pass
    for query in (lookup.queries or (re.sub(r"^official ", "", subject, flags=re.I),))[:3]:
        if stop and stop.is_set():
            break
        try:
            url = "https://en.wikipedia.org/w/rest.php/v1/search/page?" + urlencode({"q": query, "limit": 5})
            raw, _, _ = fetch_public(url)
            records.extend({"title": hit["title"], "url": "https://en.wikipedia.org/wiki/" + quote(hit["key"], safe="()_"),
                            "snippet": hit.get("description") or ""} for hit in json.loads(raw)["pages"])
        except (InputError, OSError, ValueError, KeyError):
            if not records:
                records = web_search(query)
    words = {word for word in tokens(lookup.subject) if len(word) > 2} - STOP - {
        "official", "incumbent", "latest", "website", "current", "news", "group", "movie", "film", "are", "they", "famous",
    }
    matches = {}
    for item in records:
        url = item["url"]
        host = urlsplit(url).hostname or ""
        if not url.startswith("https://") or not host or host.endswith(".search.yahoo.com"):
            continue
        found = set(tokens(item["title"] + " " + item.get("snippet", "") + " " + host))
        if words and not (found & words):
            continue
        matches.setdefault(url, item)
    return list(matches.values())


def date_in(value):
    for match in DATE.finditer(value):
        candidate = " ".join(match[0].replace(",", "").split())
        formats = ("%Y-%m-%d",) if candidate[:4].isdigit() else (
            "%d %B %Y", "%d %b %Y", "%d-%B-%Y", "%d-%b-%Y", "%B %d %Y", "%b %d %Y",
        )
        for fmt in formats:
            try:
                return datetime.strptime(candidate, fmt).date()
            except ValueError:
                continue
    return None


def plot_passages(markup):
    found = False
    for tag, value in markup.parts:
        if tag.startswith("h"):
            if found:
                return
            found = value.strip().casefold() in {"plot", "synopsis", "story", "plot summary"}
        elif found and tag == "p" and len(value) >= 65:
            yield value


def dated_pdf_links(markup, title):
    urls = markup.pdf_links()
    words = set(tokens(title)) - STOP
    labels = {url: label for url, _, label in markup.anchors if url in urls and label}

    def rank(url):
        return (len(words & set(tokens(labels.get(url, "")))),
                len(words & set(tokens(unquote(urlsplit(url).path)))))

    return sorted(urls, key=rank, reverse=True)


def clock(place, *, now=None, roots=TZPATH):
    key = place.casefold().strip().replace(" ", "_")
    now = now or datetime.now(timezone.utc)
    for directory in roots:
        root = Path(directory)
        if not all((root / name).is_file() for name in ("iso3166.tab", "zone.tab")):
            continue
        countries = dict(line.strip().split("\t", 1) for line in (root / "iso3166.tab").read_text(encoding="utf-8").splitlines()
                         if line and not line.startswith("#"))
        zones = set()
        for line in (root / "zone.tab").read_text(encoding="utf-8").splitlines():
            if not line or line.startswith("#"):
                continue
            country, _, zone, *_ = line.split("\t")
            if key in {countries.get(country, "").casefold().replace(" ", "_"), zone.casefold(), zone.split("/")[-1].casefold()}:
                zones.add(zone)
        if zones:
            if len(zones) > 1:
                return None, sorted(zones)
            zone = zones.pop()
            with (root / zone).open("rb") as source:
                return now.astimezone(ZoneInfo.from_file(source, key=zone)), [zone]
    return None, []


def exchange(question):
    endpoint = "https://api.frankfurter.dev/v1/"
    if re.search(r"\b(?:historical|yesterday|last (?:week|month|year)|\d{4}-\d{2}-\d{2})\b", question, re.I):
        return None
    names = {"us dollar": "USD", "u.s. dollar": "USD", "american dollar": "USD", "philippine peso": "PHP",
             "korean won": "KRW", "south korean won": "KRW",
             "euro": "EUR", "japanese yen": "JPY", "british pound": "GBP", "pound sterling": "GBP",
             "australian dollar": "AUD", "canadian dollar": "CAD", "swiss franc": "CHF"}

    def recognize():
        pattern = "|".join(map(re.escape, sorted(names, key=len, reverse=True)))
        return list(dict.fromkeys(names[item[1].casefold()] for item in re.finditer(rf"\b({pattern})s?\b", question, re.I)))

    names.update({code.casefold(): code for code in set(names.values())})
    codes = recognize()
    if len(codes) != 2:
        directory = json.loads(fetch_public(endpoint + "currencies")[0])
        names.update({label.casefold(): code for code, label in directory.items()})
        names.update({code.casefold(): code for code in directory})
        codes = recognize()
        if len(codes) != 2:
            return None
    base, target = codes
    url = endpoint + "latest?" + urlencode({"base": base, "symbols": target})
    try:
        raw, _, url = fetch_public(url)
        quote = json.loads(raw)
        date = datetime.fromisoformat(quote["date"]).date()
        value = quote["rates"][target]
        if quote["base"] != base or type(value) not in (int, float) or not 0 < value < 1e9:
            raise InputError("The rate provider did not return a valid quote for this currency pair")
        return base, target, value, date, url, "Frankfurter"
    except (InputError, OSError, ValueError, KeyError):
        url = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"
        raw, _, url = fetch_public(url)
        try:
            cube = next(element for element in ElementTree.fromstring(raw).iter() if "time" in element.attrib)
            date = datetime.fromisoformat(cube.attrib["time"]).date()
            rates = {element.attrib["currency"]: float(element.attrib["rate"]) for element in cube}
            rates["EUR"] = 1.0
            value = rates[target] / rates[base]
        except (ElementTree.ParseError, ValueError, KeyError, StopIteration, ZeroDivisionError) as exc:
            raise InputError("The European Central Bank feed did not contain this currency pair") from exc
        if not 0 < value < 1e9:
            raise InputError("The European Central Bank returned an invalid reference rate")
        return base, target, float(f"{value:.6g}"), date, url, "calculated from European Central Bank rates"


def weather_forecast(lookup, stop):
    place = lookup.subject
    name, _, qualifier = place.partition(",")
    label = "Open-Meteo"
    fallback = ""
    links = []
    if lookup.site == "AccuWeather":
        search = "https://www.accuweather.com/en/search-locations?" + urlencode({"query": place})
        links.append({"title": f"Find {place} on AccuWeather", "url": search})
        key = os.getenv("VOICEPI_ACCUWEATHER_KEY", "")
        if key:
            try:
                return accu_forecast(name, qualifier.strip(), lookup.day_offset, key, stop), "", links
            except (InputError, OSError, ValueError, KeyError, IndexError, TypeError):
                fallback = "I couldn’t verify AccuWeather’s forecast. "
        else:
            fallback = "AccuWeather’s forecast feed requires a configured API key. "
    query = {"name": name.strip(), "count": 10, "language": "en", "format": "json"}
    if len(qualifier.strip()) == 2 and qualifier.strip().isalpha():
        query["countryCode"] = qualifier.strip().upper()
    def read_weather(url):
        try:
            return fetch_public(url, stop=stop)
        except OSError:
            return fetch_public(url, stop=stop)

    body, _, _ = read_weather("https://geocoding-api.open-meteo.com/v1/search?" + urlencode(query))
    matches = [item for item in json.loads(body).get("results", []) if item.get("name", "").casefold() == name.strip().casefold()]
    if qualifier:
        target = normalized(qualifier)
        matches = [item for item in matches if target in {normalized(str(item.get(field, "")))
                   for field in ("admin1", "admin2", "country", "country_code")}]
    keys = {(item.get("admin1"), item.get("country_code")) for item in matches}
    if len(keys) != 1:
        return None, fallback, links
    location = max(matches, key=lambda item: item.get("population", 0))
    url = "https://api.open-meteo.com/v1/forecast?" + urlencode({
        "latitude": location["latitude"], "longitude": location["longitude"], "timezone": location["timezone"],
        "daily": "temperature_2m_min,temperature_2m_max,precipitation_probability_max,weather_code",
        "forecast_days": lookup.day_offset + 1,
    })
    raw, _, url = read_weather(url)
    data = json.loads(raw)
    daily, offset = data["daily"], lookup.day_offset
    date = datetime.fromisoformat(daily["time"][offset]).date()
    city = ", ".join(item for item in (location["name"], location.get("admin1"), location.get("country")) if item)
    code = daily["weather_code"][offset]
    conditions = {0: "Clear skies", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast", 45: "Fog", 48: "Fog"}
    for codes, condition in (((51, 53, 55, 56, 57), "Drizzle"), ((61, 63, 65, 66, 67), "Rain"),
                             ((71, 73, 75, 77, 85, 86), "Snow"), ((80, 81, 82), "Rain showers"),
                             ((95, 96, 99), "Thunderstorms")):
        conditions.update(dict.fromkeys(codes, condition))
    return {"city": city, "date": date, "provider": label, "url": url,
            "condition": conditions.get(code, ""), "low": daily["temperature_2m_min"][offset],
            "high": daily["temperature_2m_max"][offset], "rain": daily["precipitation_probability_max"][offset]}, fallback, links


def accu_forecast(name, qualifier, offset, key, stop):
    host = "https://dataservice.accuweather.com"
    headers = {"Authorization": "Bearer " + key}
    raw, _, _ = fetch_public(host + "/locations/v1/cities/search?" + urlencode({"q": name.strip()}), headers, stop=stop)
    cities = [item for item in json.loads(raw) if normalized(item.get("LocalizedName", "")) == normalized(name)]
    if qualifier:
        cities = [item for item in cities if normalized(qualifier) in {
            normalized(item["Country"].get("LocalizedName", "")), normalized(item["Country"].get("ID", "")),
            normalized(item["AdministrativeArea"].get("LocalizedName", "")),
        }]
    if len(cities) != 1 or not re.fullmatch(r"[0-9A-Za-z_-]{1,25}", cities[0]["Key"]):
        raise InputError("The AccuWeather location was ambiguous")
    city = cities[0]
    period = "5day" if offset else "1day"
    raw, _, url = fetch_public(f"{host}/forecasts/v1/daily/{period}/{city['Key']}?metric=true&details=true", headers, stop=stop)
    forecast = json.loads(raw)["DailyForecasts"][offset]
    public_url = forecast.get("Link", "").replace("http://", "https://", 1)
    return {"city": f"{city['LocalizedName']}, {city['Country']['LocalizedName']}",
            "date": datetime.fromisoformat(forecast["Date"]).date(), "provider": "AccuWeather",
            "url": public_url if urlsplit(public_url).hostname == "www.accuweather.com" else url,
            "condition": forecast["Day"].get("IconPhrase", ""), "low": forecast["Temperature"]["Minimum"]["Value"],
            "high": forecast["Temperature"]["Maximum"]["Value"], "rain": forecast["Day"].get("PrecipitationProbability")}


def earthquakes(place):
    raw, _, _ = fetch_public("https://geocoding-api.open-meteo.com/v1/search?" + urlencode({
        "name": place, "count": 5, "language": "en", "format": "json",
    }))
    matches = [item for item in json.loads(raw).get("results", []) if item["name"].casefold() == place.casefold()]
    if not matches:
        return None
    location = max(matches, key=lambda item: item.get("population", 0))
    now = datetime.now(timezone.utc)
    start = now - timedelta(days=7)
    url = "https://earthquake.usgs.gov/fdsnws/event/1/query?" + urlencode({
        "format": "geojson", "starttime": start.isoformat(timespec="seconds"),
        "endtime": now.isoformat(timespec="seconds"), "latitude": location["latitude"],
        "longitude": location["longitude"], "maxradiuskm": 100, "minmagnitude": 2.5,
        "eventtype": "earthquake", "orderby": "time", "limit": 5,
    })
    raw, _, url = fetch_public(url)
    rows = []
    for entry in json.loads(raw)["features"]:
        event = entry["properties"]
        if isinstance(event.get("mag"), (int, float)) and event.get("place") and event.get("time"):
            observed = datetime.fromtimestamp(event["time"] / 1000, timezone.utc)
            rows.append((f"M{event['mag']:.2f} · {event['place']} · {observed:%Y-%m-%d %H:%M UTC}", event.get("url", "")))
    label = ", ".join(value for value in (location["name"], location.get("admin1"), location.get("country")) if value)
    return label, start, now, rows, url
