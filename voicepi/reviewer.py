"""Discover and package teaching material from a public GitHub catalog."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from difflib import SequenceMatcher
from html import escape
from io import BytesIO
import json
from pathlib import PurePosixPath
import re
from urllib.parse import quote, urlencode, urljoin, urlsplit, unquote
import zipfile

from pypdf import PdfReader
from pypdf.errors import PyPdfError

from .capabilities import PUBLIC_REPO, fetch_public, github_source
from .extract import InputError, normalized, sha, text
from .hermes import Interrupted
from .review_topics import TOPICS


GITHUB_HEADERS = {"Accept": "application/vnd.github+json"}
REPO_LINK = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)", re.I)
OWNER = re.compile(r"\b(?:GitHub\s+(?:of|for)\s+|GitHub user\s+)([\w .'-]{1,70}?)(?=\s+(?:in order to|to|and|for|where|then)\b|[,.;!?]|$)", re.I)
OWNER_POSSESSIVE = re.compile(r"\b([\w.-]+(?:\s+[\w.-]+){0,3})[’']s\s+GitHub\b", re.I)
REPEAT_REQUEST = re.compile(r"(?:(?:okay|ok)[, ]+)?(?:i(?: will|['’]ll| am going to)|let me) "
                            r"(?:repeat|rephrase|say (?:it|that) again)(?: (?:it|that|the (?:request|question)))?[.!]*", re.I)
REPOSITORY_SLUG = re.compile(r"(?:the repository is )?([a-z0-9-]{1,39}/[a-z0-9_.-]{1,100})", re.I)
LINK = re.compile(r"\[([^\]\n]+)\]\(([^\s)]+)\)")
ALLOWED_REPO_PATH = {".pdf", ".md", ".txt", ".ipynb", ".py", ".r", ".jl", ".js", ".ts", ".cpp", ".java"}
ASSET_MAX = 16 * 1024 * 1024
BUNDLE_MAX = 60 * 1024 * 1024


@dataclass(frozen=True)
class ReviewRequest:
    repository: str
    owner: str
    topics: tuple[str, ...]
    open_result: bool
    repository_title: str = ""


@dataclass(frozen=True)
class ReviewSource:
    name: str
    url: str
    raw: bytes
    label: str
    detail: str
    reading_cues: tuple[tuple[int, str], ...] = ()


def topic_names(value):
    choices = [name for name, (pattern, *_) in TOPICS.items() if re.search(pattern, value, re.I)]
    if "Variational autoencoders" in choices and "Autoencoders" in choices and re.search(r"\bvariational\s+autoencoders?\b", value, re.I):
        choices.remove("Autoencoders")
    return choices


def reviewer_request(question):
    if not (re.search(r"\bgithub\b", question, re.I)
            and re.search(r"\b(?:reviewer|study guide|exam review|revision guide)\b", question, re.I)
            and re.search(r"\b(?:generat\w*|creat\w*|make|write|prepar\w*|build)\b", question, re.I)):
        return None
    repo = REPO_LINK.search(question)
    owner = OWNER.search(question) or OWNER_POSSESSIVE.search(question)
    listed = re.search(r"\b(?:notes and code (?:on|for)|materials (?:on|for)|covering|topics? (?:on|include))\s+([^.!?]{3,720})", question, re.I)
    topics = []
    if listed:
        for part in re.split(r"\s*,\s*|\s+and\s+|\s*;\s*", listed[1], flags=re.I):
            topic = part.strip(" .")
            if 2 <= len(topic) <= 108:
                topics.extend(topic_names(topic) or [topic])
    return ReviewRequest(repo[1].removesuffix(".git") if repo else "", owner[1].strip() if owner else "",
                         tuple(dict.fromkeys(topics))[:8], bool(re.search(r"\bopen\b", question, re.I)))


def refine_review_request(request, question):
    value = question.strip().rstrip(".!?")
    if len(value) > 145:
        return None
    direct = re.sub(r"^(?:the (?:repository|link) is|use|try)\s+", "", value, flags=re.I)
    if link := REPO_LINK.fullmatch(direct.rstrip("/")):
        return replace(request, repository=link[1].removesuffix(".git"), repository_title="")
    if slug := REPOSITORY_SLUG.fullmatch(direct):
        return replace(request, repository=slug[1].removesuffix(".git"), repository_title="")
    owner = OWNER.search(value) or OWNER_POSSESSIVE.search(value)
    if not owner:
        if request.owner and similar_owner(request.owner, value):
            return replace(request, owner=value, repository="")
        title = re.fullmatch(r"(?:the repository is )?([\w .-]{2,90}) repository", value, re.I)
        if title and request.owner:
            return replace(request, repository="", repository_title=title[1].strip())
        return None
    if owner.end() != len(value):
        return None
    named = owner[1].strip()
    title = request.repository_title
    suffix = " repository"
    if named.casefold().endswith(suffix):
        owner_words = len(request.owner.split()) or 2
        words = named[:-len(suffix)].split()
        if len(words) > owner_words:
            named, title = " ".join(words[:owner_words]), " ".join(words[owner_words:])
    if len(named.split()) > 4 or not named:
        return None
    return replace(request, owner=named, repository="", repository_title=title)


def similar_owner(requested, public_name):
    wanted, found = normalized(requested).split(), normalized(public_name).split()
    if wanted == found:
        return bool(wanted)
    if len(wanted) < 2 or wanted[1:] != found[1:]:
        return False
    first, other = wanted[0], found[0]
    if min(len(first), len(other)) < 3 or first[0] != other[0] or abs(len(first) - len(other)) > 2:
        return False
    # Keep every family name token exact. Allow vowel and repeated-letter differences in the given name.
    def consonants(value):
        return re.sub(r"(.)\1+", r"\1", re.sub(r"[aeiou]w|[aeiou]", "", value))

    sounds_like = consonants(first)
    return (len(sounds_like) >= 2 and sounds_like == consonants(other)
            or SequenceMatcher(None, first, other).ratio() >= .83)


def api(endpoint, **params):
    url = "https://api.github.com/" + endpoint
    if params:
        url += "?" + urlencode(params)
    raw, _, _ = fetch_public(url, GITHUB_HEADERS)
    return json.loads(raw)


def matching_accounts(owner, users, *, allow_variants):
    logins = list(dict.fromkeys(user["login"] for user in users
                               if re.fullmatch(r"[A-Za-z0-9-]{1,39}", user.get("login", ""))))
    matches = {}
    for login in logins[:6]:
        profile = api("users/" + login)
        name = profile.get("name") or ""
        if normalized(name) == normalized(owner) or (allow_variants and similar_owner(owner, name)):
            matches[login] = name
    exact = [login for login, name in matches.items() if normalized(name) == normalized(owner)]
    return exact or list(matches)


def owner_login(owner):
    if re.fullmatch(r"[A-Za-z0-9-]{1,39}", owner):
        return owner
    words = normalized(owner).split()
    if len(words) < 2:
        return ""
    users = api("search/users", q=owner + " in:fullname", per_page=4).get("items", [])
    matches = matching_accounts(owner, users, allow_variants=False)
    if not matches:
        users = api("search/users", q=words[-1] + " in:fullname", per_page=20).get("items", [])
        # Prefer likely surname-bearing handles before requesting a bounded number of public profiles.
        users = sorted(users, key=lambda user: words[-1] not in user.get("login", "").casefold())
        matches = matching_accounts(owner, users, allow_variants=True)
    return matches[0] if len(matches) == 1 else ""


def repo_candidates(request):
    if request.repository:
        return [request.repository]
    if not request.owner:
        return []
    login = owner_login(request.owner)
    if not login:
        return []
    if request.repository_title:
        title = " ".join(re.findall(r"[a-z0-9]+", request.repository_title.casefold()))
        if not title:
            return []
        found = api("search/repositories", q=f'user:{login} "{title}" in:name', per_page=5).get("items", [])
        return [item["full_name"] for item in found
                if item.get("full_name", "").casefold().startswith(login.casefold() + "/")
                and " ".join(re.findall(r"[a-z0-9]+", item["full_name"].split("/", 1)[1].casefold())) == title]
    topic = request.topics[0] if request.topics else "lecture"
    term = TOPICS[topic][1] if topic in TOPICS else topic
    term = '"' + term.replace('"', "") + '"' if " " in term else term
    found = api("search/repositories", q=f"user:{login} {term} in:readme", per_page=5).get("items", [])
    repositories = [item.get("full_name", "") for item in found]
    if not repositories:
        repositories = [item.get("full_name", "") for item in api(f"users/{login}/repos", sort="updated", per_page=5)]
    return [name for name in repositories if name.casefold().startswith(login.casefold() + "/")][:5]


def catalog_rows(raw, index_url, topics):
    rows = {name: [] for name in topics}
    for line in text(raw).splitlines():
        if "|" not in line or "](" not in line:
            continue
        label = line.strip().lstrip("|").split("|", 1)[0].strip()
        links = LINK.findall(line)
        for topic in topics:
            match = topic in topic_names(label) if topic in TOPICS else normalized(topic) in normalized(label)
            if match:
                rows[topic].extend((ref_label, urljoin(index_url, url)) for ref_label, url in links)
    return rows


def github_access_limited(error):
    return str(error) in {"Public source returned HTTP 403", "Public source returned HTTP 429"}


def lookup(request):
    best = None
    restricted = None
    for repository in repo_candidates(request):
        try:
            index = github_source(repository, "README.md", "")
        except InputError as exc:
            if github_access_limited(exc):
                restricted = exc
            continue
        except (OSError, ValueError, KeyError):
            continue
        rows = catalog_rows(index["raw"], index["url"], request.topics)
        coverage = sum(bool(refs) for refs in rows.values())
        if coverage and (best is None or coverage > best[0]):
            best = coverage, repository, index, rows
        if coverage == len(request.topics):
            break
    if best is None and restricted is not None:
        raise restricted
    return best


def verified_catalog(request, receipts):
    """Recover a checked public pin when GitHub's discovery endpoints are unavailable."""
    choices = {}
    for receipt in receipts:
        study = receipt.get("study_review") or {}
        repo = study.get("repository", "")
        commit = study.get("commit", "")
        if receipt.get("status") != "answered" or not PUBLIC_REPO.fullmatch(repo) or not re.fullmatch(r"[a-f0-9]{40}", commit):
            continue
        login, slug = repo.split("/")
        if request.repository:
            if repo.casefold() != request.repository.casefold():
                continue
        else:
            prior = reviewer_request(receipt.get("question", ""))
            if not (request.owner.casefold() == login.casefold() or
                    prior and prior.owner and similar_owner(request.owner, prior.owner)):
                continue
            if request.repository_title and re.findall(r"[a-z0-9]+", slug.casefold()) != re.findall(
                    r"[a-z0-9]+", request.repository_title.casefold()):
                continue
        expected = f"https://github.com/{repo}/blob/{commit}/README.md"
        digest = next((item.get("digest", "") for item in receipt.get("evidence", [])
                       if item.get("url") == expected and item.get("locator") == "pinned README and source bundle manifest"), "")
        if re.fullmatch(r"[a-f0-9]{64}", digest):
            choices.setdefault(repo.casefold(), (repo, commit, digest))
    if len(choices) != 1:
        return None
    repo, commit, digest = next(iter(choices.values()))
    index = github_source(repo, "README.md", commit)
    if sha(index["raw"]) != digest:
        raise InputError("The pinned GitHub catalog did not match its verified checksum.")
    rows = catalog_rows(index["raw"], index["url"], request.topics)
    coverage = sum(bool(refs) for refs in rows.values())
    return (coverage, repo, index, rows) if coverage else None


def asset_request(repository, index, url):
    parsed = urlsplit(url)
    if parsed.scheme != "https":
        return None
    if parsed.hostname == "drive.google.com" and (match := re.match(r"/file/d/([\w-]{10,120})(?:/|$)", parsed.path)):
        key = match[1]
        return f"https://drive.usercontent.google.com/download?{urlencode({'id': key, 'export': 'download'})}", url, ".pdf"
    if parsed.hostname in {"github.com", "raw.githubusercontent.com"}:
        prefix = "/" + repository + "/"
        if not parsed.path.casefold().startswith(prefix.casefold()):
            return None
        tail = parsed.path[len(prefix):]
        pieces = tail.split("/", 2 if parsed.hostname == "github.com" else 1)
        if (parsed.hostname == "github.com" and (len(pieces) != 3 or pieces[0] != "blob")) or len(pieces) < 2:
            return None
        path = PurePosixPath(unquote(pieces[-1]))
        if path.is_absolute() or ".." in path.parts or path.suffix.lower() not in ALLOWED_REPO_PATH:
            return None
        suffix = path.suffix.lower()
        pinned = quote(str(path), safe="/")
        return (f"https://raw.githubusercontent.com/{repository}/{index['commit']}/{pinned}",
                f"https://github.com/{repository}/blob/{index['commit']}/{pinned}", suffix)
    return (url, url, ".pdf") if parsed.path.lower().endswith(".pdf") else None


def inspect_asset(target, label, url, suffix, stop):
    if stop.is_set():
        raise Interrupted("Request was stopped")
    raw, media, _ = fetch_public(target, limit=ASSET_MAX)
    if stop.is_set():
        raise Interrupted("Request was stopped")
    cues = ()
    if suffix == ".pdf":
        if not raw.startswith(b"%PDF-"):
            raise InputError("The lecture link did not return PDF bytes.")
        pages = PdfReader(BytesIO(raw)).pages
        if len(pages) > 250:
            raise InputError("The lecture PDF exceeds the page limit.")
        page_text = [page.extract_text() or "" for page in pages]
        characters = sum(map(len, page_text))
        detail = f"{len(pages)} pages. Extracted {characters:,} text characters."
        if not characters:
            detail += " The slides need visual inspection for readable text."
        options = []
        for index, page in enumerate(page_text, 1):
            for line in page.splitlines()[:5]:
                line = " ".join(line.split())
                if (3 <= len(line.split()) <= 7 and 13 <= len(line) <= 60 and line[0].isalpha()
                        and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ()&+/-]+", line)):
                    options.append((index, line))
                    break
        if options:
            cues = tuple(options[i] for i in dict.fromkeys((0, len(options) // 2, len(options) - 1)))
    elif suffix == ".ipynb":
        cells = json.loads(raw).get("cells", [])
        code = ["".join(cell.get("source", "")) for cell in cells if cell.get("cell_type") == "code"]
        if not code:
            raise InputError("The notebook had no code cells.")
        symbols = list(dict.fromkeys(re.findall(r"^\s*(?:class|def) ([A-Za-z_]\w*)", "\n".join(code), re.M)))[:7]
        detail = f"{len(code)} code cells." + (" Definitions include " + ", ".join(symbols) + "." if symbols else "")
    else:
        if "html" in media.lower() or not raw or raw.startswith(b"version https://git-lfs.github.com/spec/v1"):
            raise InputError("The link did not return the expected source file.")
        detail = f"{len(text(raw).splitlines()):,} source lines."
    stem = re.sub(r"[^a-zA-Z0-9_-]+", "-", label).strip("-")[:72] or "source"
    return ReviewSource(stem + suffix, url, raw, label, detail, cues)


def acquire(repository, index, rows, stop):
    lookup_by_topic = {topic: [] for topic in rows}
    pending = {}
    faults = {topic: [] for topic in rows}
    with ThreadPoolExecutor(max_workers=4) as pool:
        for topic, links in rows.items():
            for label, url in list(dict.fromkeys(links))[:5]:
                if stop.is_set():
                    raise Interrupted("Request was stopped")
                request = asset_request(repository, index, url)
                if not request:
                    faults[topic].append(label)
                    continue
                target, provenance, suffix = request
                if provenance not in pending:
                    pending[provenance] = pool.submit(inspect_asset, target, label, provenance, suffix, stop)
                lookup_by_topic[topic].append((provenance, label))
        observed, gathered = {}, {}
        count = len(index["raw"])
        for topic, links in lookup_by_topic.items():
            gathered[topic] = []
            for url, label in links:
                try:
                    item = pending[url].result()
                except Interrupted:
                    raise
                except (InputError, OSError, ValueError, PyPdfError, TypeError, KeyError):
                    faults[topic].append(label)
                    continue
                if url not in observed and count + len(item.raw) > BUNDLE_MAX:
                    faults[topic].append(label)
                    continue
                if url not in observed:
                    count += len(item.raw)
                    observed[url] = item
                gathered[topic].append(item)
    return gathered, faults


def bundle_sources(index, gathered):
    buffer = BytesIO()
    manifest = []
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("README.md", index["raw"])
        manifest.append({"path":"README.md", "url":index["url"], "sha256":sha(index["raw"]), "bytes":len(index["raw"])})
        written = {}
        for items in gathered.values():
            for item in items:
                if item.url in written:
                    continue
                name = f"sources/{len(written) + 1:02d}-{item.name}"
                archive.writestr(name, item.raw)
                receipt = {"path":name, "url":item.url, "sha256":sha(item.raw), "bytes":len(item.raw), "topics":[]}
                manifest.append(receipt)
                written[item.url] = receipt
        for topic, items in gathered.items():
            for url in dict.fromkeys(item.url for item in items):
                written[url]["topics"].append(topic)
        archive.writestr("sources.json", json.dumps({"commit":index["commit"], "files":manifest}, ensure_ascii=False, indent=2))
    return buffer.getvalue(), manifest


def render_reviewer(repository, index, gathered, faults):
    sections = []
    for ordinal, (topic, items) in enumerate(gathered.items(), 1):
        pieces = [f'<section id="topic-{ordinal}"><h2>{escape(topic)}</h2>']
        if items:
            links = "".join(f'<li><a href="{escape(item.url, quote=True)}" target="_blank" rel="noopener">{escape(item.label)}</a> · {escape(item.detail)}</li>' for item in items)
            pieces.append("<h3>Course notes and code</h3><ul>" + links + "</ul>")
            for item in items:
                if item.reading_cues:
                    cues = " · ".join(f"page {page} “{escape(title)}”" for page, title in item.reading_cues)
                    pieces.append(f'<p>PDF reading cues from the extracted text. {cues}.</p>')
        else:
            pieces.append("<p>No matching course file was verified for this topic.</p>")
        if faults[topic]:
            pieces.append("<p>Could not retrieve " + escape(", ".join(faults[topic])) + ".</p>")
        if topic in TOPICS:
            _, _, reading, blocks, practice = TOPICS[topic]
            pieces.append("<h3>Worked derivations</h3>")
            for heading, formula, derivation in blocks:
                pieces.append(f"<h4>{escape(heading)}</h4><pre>{escape(formula)}</pre><p>{escape(derivation)}</p>")
            pieces.append(f'<h3>Exam check</h3><p>{escape(practice)}</p><p><a href="{escape(reading, quote=True)}" target="_blank" rel="noopener">Primary reading for the derivations</a></p>')
        else:
            pieces.append("<p>The review for this topic consists of the verified course materials listed above. Worked derivations are unavailable for this topic.</p>")
        pieces.append("</section>")
        sections.extend(pieces)
    toc = "".join(f'<li><a href="#topic-{number}">{escape(topic)}</a></li>' for number, topic in enumerate(gathered, 1))
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Study reviewer</title><style>
body{{margin:0;background:#f3f6f3;color:#192e27;font:16px/1.55 system-ui,sans-serif}}
main{{max-width:52rem;margin:auto;padding:2rem 1.25rem 4rem}}h1{{font-size:2.5rem;margin-bottom:.2em}}
section{{border-top:1px solid #bccdc3;margin-top:2rem;padding-top:.4rem}}nav ul{{padding-left:1.25rem}}
h3,h4{{margin-bottom:.35rem}}p{{margin-top:.4rem}}a{{color:#136548;overflow-wrap:anywhere}}
pre{{white-space:pre-wrap;background:#e0ebe3;border-radius:.45rem;padding:.8rem;font:inherit;overflow-wrap:anywhere}}
</style></head><body><main><h1>Study reviewer</h1><p>Course catalog <a href="{escape(index['url'], quote=True)}" target="_blank" rel="noopener">{escape(repository)}</a></p>
<p>Worked derivations are original study explanations. The course entries identify the downloaded lecture PDFs and notebooks. Notebooks were inspected as source.</p>
<nav aria-label="Topics"><ul>{toc}</ul></nav>{''.join(sections)}</main></body></html>"""
