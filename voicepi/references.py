"""Discover local references and index observed files for a turn."""
from __future__ import annotations

import os
import re
import json
from dataclasses import replace
from difflib import SequenceMatcher
from pathlib import Path

from .extract import SUPPORTED, InputError, checked_read, extract, sha
from .index import STOP, tokens

LOCAL = re.compile(r"\b(?:local (?:files|documents|pdfs)|my (?:files|documents|pdfs|downloads)|downloads folder|documents folder|on (?:the |this |my )?pi(?:5)?)\b", re.I)
ANALYSIS = re.compile(r"\b(?:compare|contrast|different|summarize|summary|analy[sz]e|research|review|what|find|explain|search)\b", re.I)
WEB = re.compile(r"\b(?:web|online|internet|website|external sources?)\b|https://", re.I)
SUMMARY = re.compile(r"\b(?:summari[sz]e|summary|overview|recap|resumen)\b", re.I)
ACTIVE_DOCUMENT = re.compile(r"\b(?:this|the|open|current|that) (?:entire |whole |full |current |open )?(?:pdf|document|file|paper)\b", re.I)
ARCHIVE_SOURCE = re.compile(r"\b(?:extracted|saved (?:archive|zip)|(?:the|this|that) (?:archive|zip))\b", re.I)
DATASET_SIZE = re.compile(
    r"\b(?:how (?:big|large)|how many bytes|(?:file )?size)\b[^?!.]*"
    r"\b(?:data\s*set|hdf5)\b", re.I,
)
DATASET_TYPES = {".h5", ".hdf5", ".parquet", ".npz", ".npy"}


def dataset_members(question, entries):
    """Identify an explicitly named dataset by its own filename or directory."""
    match = DATASET_SIZE.search(question)
    if not match:
        return [], ""
    subject = re.split(
        r"\b(?:in|inside|from)\s+(?:the |this |that )?(?:(?:selected|saved|uploaded) )?(?:zip|archive)\b",
        question[match.start():], maxsplit=1, flags=re.I,
    )[0]
    ignored = {"how", "big", "large", "many", "bytes", "size", "file", "is", "of", "the", "a", "this", "that",
               "our", "my", "dataset", "data", "set", "hdf5", "raw", "on", "disk", "extracted"}
    requested = [word for word in tokens(subject) if word not in ignored]
    candidates = [entry for entry in entries if Path(entry["name"]).suffix.casefold() in DATASET_TYPES]
    if not requested:
        return candidates, ""

    key = "".join(requested)
    matches = []
    for entry in candidates:
        path = Path(entry["name"])
        for component in (*path.parts[:-1], path.stem):
            words = tokens(component)
            if any("".join(words[:length]) == key for length in range(1, len(words) + 1)):
                matches.append(entry)
                break
    return matches, " ".join(requested)


def local_private_file(name):
    name = name.casefold()
    return name.startswith("client_secret") and name.endswith(".json")


def document_titles(question):
    name = re.sub(r"^(?:please |could you |can you )+", "", question, flags=re.I).strip(" .?!")
    if match := re.fullmatch(r"(?:what(?:['’]s| is) (?:in|on)|show me the contents of) my (.+)", name, re.I):
        if not re.search(r"\b(?:folder|directory|repository)\b", match[1], re.I):
            return "read", (match[1],)
    if match := re.fullmatch(r"read (?:me )?(?:my |the )?(.+?)(?: (?:for me|out loud|aloud))?", name, re.I):
        if not re.match(r"(?:from|page|abstract|summary|first|last|sentence|this|that)\b", match[1], re.I):
            return "read", (match[1],)
    match = re.fullmatch(r"(?:compare |(?:what (?:is|are) )?(?:the )?differences? between )(.+?)"
                         r"(?:\s*,\s*(?:and\s+)?|\s+(?:and|with|against|versus)\s+)(.+?)"
                         r"(?: in terms of (?:their )?contents?| side by side)?", name, re.I)
    if match:
        return "compare", (match[1], match[2])
    return "", ()


def title_words(name):
    numbers = dict(zip("zero one two three four five six seven eight nine ten".split(), map(str, range(11))))
    words = re.findall(r"[^\W\d_]+|\d+", name.casefold())
    return [numbers.get(word, word) for word in words if word not in {"the", "my", "file", "document"}]


def inventory_request(question):
    words = " ".join(re.sub(r"[^\w\s'’]", " ", question.casefold()).split())
    words = re.sub(r"^(?:please |(?:can|could|would) you )+", "", words)
    for folder, alternatives in (("Downloads", "downloads|descargas"), ("Documents", "documents?|documentos?"),
                                 ("Workspace", "workspace|espacio de trabajo"), ("Bookshelf", "book ?shelf")):
        place = rf"(?:(?:my|the|mi|mis|pi['’]s)\s+)*(?:{alternatives})(?:\s+folder)?"
        verb = r"(?:list|show|check|display|tell)\s+(?:me\s+)?"
        entries = r"(?:all\s+)?(?:the\s+)?(?:files|folders|subfolders|contents|archivos)(?:\s+and\s+(?:files|folders|subfolders))?"
        inside = r"(?:in|inside|of|from|en)"
        ask = r"(?:what|which)\s+(?:(?:is|are)\s+)?"
        if re.fullmatch(rf"(?:{verb}(?:{ask})?|{ask}){entries}(?:\s+(?:are|is))?\s+{inside}\s+{place}(?:\s+(?:please|on the pi))?"
                        rf"|(?:what(?:['’]s| is)|qué hay)\s+(?:in|inside|en)\s+{place}"
                        rf"|{verb}{place}|(?:in|inside)\s+{place}\s+(?:check\s+)?{ask}{entries}(?:\s+inside)?", words):
            return folder
    return ""


def inventory(folder, limit=150):
    if not folder.is_dir():
        raise InputError("That folder is unavailable on the Pi.")
    files, folders = [], []
    inspected = 0
    with os.scandir(folder) as entries:
        for entry in entries:
            if entry.name.startswith(".") or entry.is_symlink() or local_private_file(entry.name):
                continue
            if inspected >= 4000:
                break
            inspected += 1
            if entry.is_file(follow_symlinks=False):
                files.append(entry.name)
            elif entry.is_dir(follow_symlinks=False):
                folders.append(entry.name)
    return {"files": sorted(files, key=str.casefold)[:limit], "folders": sorted(folders, key=str.casefold)[:limit],
            "file_count": len(files), "folder_count": len(folders), "truncated": inspected >= 4000 or len(files) > limit or len(folders) > limit}


def saved_archive(root, question):
    if not ARCHIVE_SOURCE.search(question) or not root.is_dir():
        return None
    wanted = set(tokens(question)) - STOP
    matches = []
    for directory in list(root.iterdir())[:100]:
        if not re.fullmatch(r"[a-f0-9]{64}", directory.name) or directory.is_symlink():
            continue
        path = directory / "manifest.json"
        try:
            if path.is_symlink() or path.stat().st_size > 2_000_000:
                continue
            manifest = json.loads(path.read_text(encoding="utf-8"))
            if manifest["sha256"] != directory.name or not manifest.get("extracted_files"):
                continue
            names = manifest["filename"] + " " + " ".join(entry["name"] for entry in manifest["extracted_files"][:100])
            score = len(wanted.intersection(tokens(re.sub(r"[_-]", " ", names))))
            matches.append((score, path.stat().st_mtime, manifest))
        except (OSError, KeyError, TypeError, ValueError):
            continue
    if not matches:
        return None
    matches.sort(key=lambda item: (item[0], item[1]), reverse=True)
    if len(matches) > 1 and matches[0][0] == matches[1][0] and matches[0][0] == 0:
        return None
    return matches[0][2]


def requests_local(question):
    return bool(LOCAL.search(question))


class References:
    def __init__(self, library, roots):
        self.library = library
        self.roots = tuple(Path(root).expanduser().resolve() for root in roots)

    def discover(self, question):
        if not ANALYSIS.search(question) and not requests_local(question):
            return []
        explicit = requests_local(question)
        wanted = set(tokens(question)) - STOP
        ranked = []
        inspected = 0
        for root in self.roots:
            for location, folders, names in os.walk(root, followlinks=False):
                folders[:] = sorted(name for name in folders if not name.startswith(".")
                                    and not (Path(location) / name).is_symlink())
                for name in sorted(names):
                    inspected += 1
                    if inspected > 4000:
                        break
                    path = Path(location) / name
                    if name.startswith(".") or local_private_file(name) or path.suffix.lower() not in SUPPORTED or path.is_symlink() or not path.is_file():
                        continue
                    hits = len(wanted & set(tokens(path.stem)))
                    if explicit or hits >= 2:
                        ranked.append((hits, path))
                if inspected > 4000:
                    break
        return [path for _, path in sorted(ranked, key=lambda entry: (-entry[0], str(entry[1])))[:12]]

    def named(self, title, *, extensions=None, allow_spoken_variant=False):
        desired = title_words(Path(title).stem)
        if not desired:
            return []
        compact = "".join(desired)
        numbered = re.fullmatch(r"([^\W\d_]{6,})(\d{1,3})", compact)
        exact, nearby, variants = set(), set(), set()
        supported = SUPPORTED | {""} if extensions is None else extensions
        series = {}
        inspected = 0
        for root in self.roots:
            for location, folders, names in os.walk(root, followlinks=False):
                folders[:] = sorted(name for name in folders if not name.startswith(".")
                                    and not (Path(location) / name).is_symlink())
                for name in names:
                    inspected += 1
                    if inspected > 4000:
                        break
                    path = Path(location) / name
                    if name.startswith(".") or local_private_file(name) or path.is_symlink() or not path.is_file() or path.suffix.lower() not in supported:
                        continue
                    stem = path.stem
                    if allow_spoken_variant:
                        stem = re.sub(r"_[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$", "", stem, flags=re.I)
                    words = title_words(stem)
                    candidate = "".join(words)
                    if compact == candidate:
                        exact.add(path)
                    else:
                        matching = set(words) | {"list" for word in words if word == "checklist"}
                        if len(desired) >= 2 and set(desired) <= matching:
                            nearby.add(path)
                        if allow_spoken_variant and len(desired) >= 4 and len(words) == len(desired):
                            changed = [(a, b) for a, b in zip(desired, words) if a != b]
                            if len(changed) == 1:
                                original, candidate_word = changed[0]
                                if min(len(original), len(candidate_word)) >= 5 and SequenceMatcher(None, original, candidate_word).ratio() >= .66:
                                    variants.add(path)
                    if numbered and (match := re.fullmatch(r"([^\W\d_]{6,})(\d{1,3})", candidate)):
                        prefix, number = match.groups()
                        if prefix[:4] == numbered[1][:4] and SequenceMatcher(None, prefix, numbered[1]).ratio() >= .56:
                            series.setdefault((path.parent, prefix, path.suffix.lower()), {}).setdefault(number, set()).add(path)
                if inspected > 4000:
                    break
            if inspected > 4000:
                break
        if exact or nearby or variants or not numbered:
            return sorted(exact or nearby or variants)
        # Resolve a spoken variation only when the local directory contains a numbered series.
        return sorted({path for members in series.values() if len(members) > 1 for path in members.get(numbered[2], ())})

    def read_file(self, path):
        if local_private_file(path.name) or path.is_symlink() or path.resolve() != path or not any(path.is_relative_to(root) for root in self.roots):
            raise InputError("The reference is outside the allowed folders")
        raw = checked_read(path, 12 * 1024 * 1024)
        if path.suffix:
            return extract(path.name, raw, pdf_layout=False)
        try:
            body = raw.decode("utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig")
        except UnicodeError:
            raise InputError("The file has no extension and is not readable text") from None
        if not body.strip() or any(ord(char) < 32 and char not in "\r\n\t" for char in body):
            raise InputError("The file has no extension and is not readable text")
        return [replace(part, source=path.name) for part in extract(path.name + ".txt", raw)]

    def index(self, path, *, archive_dir=None):
        if (archive_dir is None and local_private_file(path.name)) or path.is_symlink() or path.resolve() != path or not any(path.is_relative_to(root)
                for root in (self.roots if archive_dir is None else (archive_dir,))):
            raise InputError("The reference is outside the allowed folders")
        size = path.stat().st_size
        if size > 12 * 1024 * 1024:
            raise InputError("The reference exceeds the document reading limit")
        raw = path.read_bytes()
        if len(raw) != size:
            raise InputError("The local reference changed during read")
        name = path.name if archive_dir is None else path.relative_to(archive_dir).as_posix()
        digest = sha(raw)
        collection = "ref-" + sha((str(path) + "\0" + digest).encode())[:28]
        try:
            self.library.require(collection, "reference")
        except InputError:
            self.library.replace(collection, extract(name, raw, pdf_layout=False), scope="reference")
        return collection, name
