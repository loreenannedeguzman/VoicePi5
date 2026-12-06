"""Resolve named sources in configured Pi folders and retain the rest of a request."""

import os
import re
from dataclasses import dataclass
from pathlib import Path

from .curriculum import CODE, codes
from .extract import InputError
from .hermes import Interrupted
from .index import bm25_identifier, tokens


LOCATE = re.compile(
    r"^(?:please\s+)?(?:search|look|check|find)\b[^.!?\n]*?\b"
    r"(?P<root>home|documents|downloads|workspace|bookshelf)\b[^.!?\n]*?\bfor\s+"
    r"(?:the\s+)?[\"']?(?P<name>[^\"'\n!?]{1,155}?(?:\.zip|\s+(?:folder|directory)))\b[\"']?",
    re.I,
)
LOCATE_TARGET_FIRST = re.compile(
    r"^(?:(?:you|ou|um|uh|okay)[,\s]+)?(?:please\s+)?(?:locate|find|look for|search for|open)\s+(?:the\s+)?[\"']?"
    r"(?P<name>[^\"'\n!?]{1,155}?(?:\.zip|\s+(?:folder|directory)))\b[\"']?\s+"
    r"(?:(?:in|under|from|within)\s+(?:the\s+)?(?:Raspberry\s+)?(?:Pi\s*5?(?:’s|'s)?\s+)?"
    r"(?P<root>home|documents|downloads|workspace|bookshelf|files|directories)\b(?:\s+(?:folder|directory))?"
    r"|on\s+(?:the\s+)?(?:Raspberry\s+)?Pi(?:\s*5)?\b)",
    re.I,
)
LOCATE_IN_FOLDER = re.compile(
    r"^(?:please\s+)?(?:find|locate|read|use|look for)\s+[^.!?\n]{2,120}?\s+"
    r"(?:in|inside|within)\s+(?:the\s+)?[\"']?(?P<name>[^\"'\n!?.]{1,100}?\s+(?:folder|directory))\b[\"']?"
    r"\s+on\s+(?:the\s+)?(?:Raspberry\s+)?Pi(?:\s*5)?\b", re.I,
)
STEP = re.compile(r"(?<=[.!?])\s*(?=(?:where else|compare\b(?!\s+(?:it|that|them)\b)|"
                  r"search|look up|assess|validate|is|are|summari[sz]e|analy[sz]e|explain|identify)\b)", re.I)
BM25_QUERY = re.compile(r"^\s*(?:\d+[.)]\s+|[-*]\s+)?`?(?P<file>[^`\r\n]+?\.[a-z][a-z0-9]{1,5})`?\s*"
                        r"(?:\s+[—–-]\s+|::\s*)\s*(?P<question>\S.*)$", re.I | re.M)


DEFINITION_QUERY = re.compile(r"\bwhat (?:do|does) (?:an? |the )?(.{2,90}?)\s+"
                              r"(?:mean|represent|denote|indicate|signify)\s*[?.!]*$", re.I)


@dataclass(frozen=True)
class Request:
    root: str
    name: str
    archive: bool
    steps: tuple[str, ...]
    exact_location: bool = False


def requested(question):
    match = LOCATE.match(question) or LOCATE_IN_FOLDER.match(question) or LOCATE_TARGET_FIRST.match(question)
    if not match:
        return None
    target = match["name"].strip()
    archive = target.casefold().endswith(".zip")
    if not archive:
        target = re.sub(r"\s+(?:folder|directory)$", "", target, flags=re.I).strip()
    if Path(target).name != target or target in {".", ".."} or target.startswith("."):
        raise InputError("Give me the name of the ZIP or folder to find.")
    remainder = question[match.end():].lstrip(" .,!?:\n")
    remainder = re.sub(r"^and\s+(?=(?:list|show|report|tell)\b)", "", remainder, flags=re.I)
    steps = [fragment.strip() for fragment in STEP.split(remainder) if fragment.strip()]
    if steps and re.fullmatch(r"(?:(?:please )?(?:give me|tell me|show me|list|report)\s+"
                              r"(?:the |its |me )?(?:full path|path|files|contents)(?:\b[^.!?]*)?[.!?]*"
                              r"|use (?:it|the files|the local copy)(?: directly)?[.!?]*)", steps[0], re.I):
        steps.pop(0)
    exact_location = bool(re.search(r"\b(?:only\s+(?:look |search )?(?:in|under|within|the \w+ (?:folder|directory))|"
                                   r"(?:in|under|within)\s+[^.!?\n]{1,90}\s+only)\b", question[:match.end() + 12], re.I))
    place = (match.groupdict().get("root") or "home").casefold()
    root = "Home" if place in {"files", "directories"} else place.capitalize()
    return Request(root, target, archive, tuple(steps), exact_location)


def bm25_queries(question):
    separated = re.sub(r"(?<!\n)\s+(?=\d+[.)]\s+`?[^\r\n:?]{1,170}?\.[a-z][a-z0-9]{1,5}`?\s*::)",
                       "\n", question, flags=re.I)
    return [(match["file"].strip(), match["question"].strip()) for match in BM25_QUERY.finditer(separated)]


def fact_queries(question):
    match = re.fullmatch(r"(what\s+.+?)\s+(for\s+(?:(?:the\s+)?(?:sku|store|branch)(?:\s+code)?\s+)?[\w&-]+)[?.!]*",
                         question, re.I)
    if not match or not bm25_identifier(match[2]):
        return question_parts(question)
    return tuple(f"{part.strip()} {match[2]}" for part in re.split(r"\s+and\s+", match[1], flags=re.I))


def question_parts(question):
    return tuple(part.strip() for part in re.split(
        r"\s+(?:and|then)\s+(?=(?:what|which|where|who|when|how|why)\b)", question, flags=re.I,
    ) if part.strip())


def find(root, name, *, archive, stop, recursive=True):
    root = root.resolve()
    matches = []
    inspected = 0
    for location, folders, files in os.walk(root, followlinks=False):
        if stop.is_set():
            raise Interrupted("Request was stopped")
        parent = Path(location)
        folders[:] = sorted(folder for folder in folders if not folder.startswith(".")
                            and not (parent / folder).is_symlink())
        for item in files if archive else folders:
            path = parent / item
            if item.casefold() == name.casefold() and not path.is_symlink() and not item.startswith("."):
                matches.append(path)
        inspected += 1 + len(files) + len(folders)
        if inspected >= 4000:
            raise InputError("The folder search reached its limit. Give me a narrower folder to search.")
        if not recursive:
            break
    return sorted(matches)


def workbook_value(records, question):
    """Resolve a named row and column inside passages returned by BM25."""
    identifier = bm25_identifier(question)
    if not identifier:
        return None

    def fields(line):
        return {match[1]: (match[0], match[2]) for part in re.split(r" \| (?=[A-Z]+\d+=)", line)
                if (match := re.fullmatch(r"([A-Z]+)\d+=(.*)", part))}

    def words(value):
        value = re.sub(r"\bqty\b", "quantity", value, flags=re.I)
        return set(tokens(re.sub(r"\b(?:selling|retail|unit)\s+(?=price\b)", "", value, flags=re.I)))

    requested = words(question)
    for record in records:
        if Path(record["source"]).suffix.casefold() != ".xlsx":
            continue
        rows = [fields(line) for line in record["text"].splitlines()]
        header = next((row for row in rows if any(label.casefold() == "sku" for _, label in row.values())), {})
        if not header:
            continue
        sku = next(column for column, (_, label) in header.items() if label.casefold() == "sku")
        labels = [(column, words(re.sub(r"\([^)]*\)", "", label))) for column, (_, label) in header.items() if column != sku]
        match = [(column, len(terms)) for column, terms in labels if terms and terms <= requested]
        if not match:
            continue
        strength = max(length for _, length in match)
        columns = [column for column, length in match if length == strength]
        rows = [row for row in rows if row.get(sku, ("", ""))[1].casefold() == identifier.casefold()]
        if len(columns) != 1 or len(rows) != 1 or columns[0] not in rows[0]:
            continue
        column = columns[0]
        header_quote, label = header[column]
        value_quote, value = rows[0][column]
        if not re.fullmatch(r"-?\d+(?:\.\d+)?", value) or "[formula:" in value_quote:
            continue
        ref = value_quote.split("=", 1)[0]
        return record, f"{label} for {identifier} is {value} ({ref}).", [header_quote, rows[0][sku][0], value_quote]
    return None


def labelled_record_value(records, question):
    """Read a labelled field under a matching identifier in a BM25 passage."""
    identifier = bm25_identifier(question)
    if not identifier:
        return None
    requested = set(tokens(question))
    name_requested = {"name", "branch"} <= requested or {"name", "store"} <= requested
    candidates = []
    for record in records:
        if Path(record["source"]).suffix.casefold() not in {".docx", ".md", ".txt"}:
            continue
        lines = record["text"].splitlines()
        for start, heading in enumerate(lines):
            if f"[{identifier}]".casefold() not in heading.casefold():
                continue
            if name_requested and (name := re.fullmatch(
                    rf"\s*\d+\s*·\s*(.+?)\s*\[{re.escape(identifier)}\]\s*", heading, re.I)):
                candidates.append((2, record, "Branch name", name[1].strip(), [heading.strip()]))
            for line in lines[start + 1:]:
                if re.search(r"\[[\w]+(?:-[\w]+)+\]\s*$", line):
                    break
                for field in map(str.strip, line.split("·")):
                    match = re.fullmatch(r"([A-Za-z][A-Za-z /_-]{1,48})\s*:\s*(.{1,200})", field)
                    if not match:
                        match = re.fullmatch(r"([A-Za-z][A-Za-z /_-]{1,34}?)\s+(\d.{0,40})", field)
                    if not match:
                        continue
                    label, value = match.groups()
                    terms = set(tokens(label))
                    if terms and terms <= requested:
                        candidates.append((len(terms), record, label, value.strip(), [heading.strip(), field]))
    if not candidates:
        return None
    strength = max(item[0] for item in candidates)
    strongest = [item for item in candidates if item[0] == strength]
    if len({(item[2].casefold(), item[3].casefold()) for item in strongest}) != 1:
        return None
    _, record, label, value, quotes = strongest[0]
    return record, f"{label} for {identifier} is {value}.", quotes


def definition_value(records, question):
    """Return an unambiguous definition stated in the retrieved passages."""
    match = DEFINITION_QUERY.search(question)
    if not match:
        return None
    direction = re.fullmatch(r"arrow from (?:course |node )?([\w-]+) to (?:course |node )?([\w-]+)", match[1], re.I)
    term = tokens(match[1])
    if not term or len(term) > 8:
        return None
    label = r"[\s_-]+".join(re.escape(word) for word in term)
    if direction:
        label = rf"(?:{label}|arrow\s+{re.escape(direction[1])}\s*(?:->|→|⟶)\s*{re.escape(direction[2])})"
    elif term[-1].endswith(("x", "ch", "sh", "ss", "z")):
        label += "(?:es)?"
    elif not term[-1].endswith("s"):
        label += "s?"
    predicate = (r"(?:means?|represents?|denotes?|indicates?|signif(?:ies|y)|stands? for|shows?|marks?|signals?|"
                 r"corresponds? to|refers? to|connects?|links?|separates?|bypass(?:es)?|skips?|"
                 r"is defined as|is (?:an?|the)|are defined as)")
    start = re.compile(rf"^(?:an? |the )?{label}(?P<value>[ \t]*[:=–—][ \t]*.+|\s+{predicate}\b\s+.+)$", re.I)
    definitions = {}
    for record in records:
        if Path(record["source"]).suffix.casefold() in {".xlsx", ".csv", ".tsv", ".ods"}:
            continue
        for sentence in re.split(r"(?:\n+|(?<=[.!?;])\s+)", record["text"]):
            quote = sentence.strip()
            if len(quote) > 280 or not (definition := start.fullmatch(quote)):
                continue
            meaning = tuple(tokens(definition["value"]))
            if not meaning:
                continue
            definitions.setdefault(meaning, (record, quote))
    if len(definitions) == 1:
        record, quote = next(iter(definitions.values()))
        return record, quote, [quote]
    return None


def pdf_fact(records, question):
    """Read an explicitly labelled PDF table row or role from the retrieved pages."""
    title = re.fullmatch(r"who (?:is|serves as) (?:the )?(.+?)[?.!]*", question, re.I)
    course = codes(question) if re.search(r"\bprerequisites?\s+(?:for|of)\b", question, re.I) else []
    matches = {}
    for record in records:
        if Path(record["source"]).suffix.casefold() != ".pdf":
            continue
        lines = [line.strip() for line in record["text"].splitlines() if line.strip()]
        if len(course) == 1 and re.search(r"\bcourse code\s+(?:descriptive |course )?title\s+units\s+pre[ -]?requisites?\b",
                                          record["text"], re.I):
            for i, line in enumerate(lines[:-3]):
                if not CODE.fullmatch(line) or codes(line) != course:
                    continue
                name, units, requires = lines[i + 1:i + 4]
                if units.isdecimal() and re.search(r"[a-z]", name, re.I) and (codes(requires) or requires.casefold() == "none"):
                    detail = (f"{line} ({name}) has no listed prerequisite." if requires.casefold() == "none" else
                              f"{line} ({name}) requires {requires}.")
                    matches.setdefault(requires, (record, detail,
                                                   [" ".join((line, name, units, requires))]))
        if title:
            label = tokens(title[1])
            labels = [label]
            if qualifier := re.fullmatch(r"(.+?)\s+(?:of|at)\s+(?:the\s+)?(.+)", title[1], re.I):
                if " " + " ".join(tokens(qualifier[2])) + " " in " " + " ".join(tokens(record["text"])) + " ":
                    labels.append(tokens(qualifier[1]))
            if label[:1] == ["university"] and "university" in tokens(record["text"]):
                labels.append(label[1:])
            for line, following in zip(lines, lines[1:]):
                if tokens(line) not in labels:
                    continue
                name = re.split(r"\s+[—–|]\s+", following, maxsplit=1)[0]
                if re.fullmatch(r"(?:Dr|Prof|Mr|Ms|Mrs|Rev)\.\s+[\w .’'\-]{3,90}", name):
                    matches.setdefault(name, (record, f"{name} is the {line}.", [line, following]))
    return next(iter(matches.values())) if len(matches) == 1 else None
