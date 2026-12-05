"""Read complete course tables and preserve the pages that support each fact."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

from .answer import supplied_record
from .extract import normalized, pdf_parts, sha
from .hermes import Interrupted
from .index import STOP, tokens


CODE = re.compile(r"\b([A-Z]{2,5})\s*([1-9]\d{0,3})\b", re.I)
TERM = re.compile(r"^(.+? YEAR)\s*[-–]\s*(.+? SEMESTER)\s*\((\d+) UNITS?\)", re.I)
COLUMNS = re.compile(r"\s{2,}")
ORDINALS = {"first": "1", "second": "2", "third": "3", "fourth": "4", "fifth": "5", "sixth": "6"}


def codes(value):
    return [f"{match[1].upper()} {match[2]}" for match in CODE.finditer(value)]


@dataclass(frozen=True)
class Page:
    source: str
    locator: str
    digest: str
    body: str

    def record(self, collection):
        return {**supplied_record("", self.source, self.body), "locator": self.locator,
                "digest": self.digest, "collection": collection}


@dataclass
class Course:
    code: str
    title: str
    units: int
    requires: str
    term: tuple[str, str]
    page: Page
    description: str = ""
    description_page: Page | None = None

    @property
    def label(self):
        return f"{self.code} — {self.title}"

    def pages(self):
        return [self.page] + ([self.description_page] if self.description_page else [])


@dataclass
class Catalog:
    courses: dict[str, Course] = field(default_factory=dict)
    terms: dict[tuple[str, str], tuple[str, int]] = field(default_factory=dict)
    categories: dict[str, tuple[str, int, int]] = field(default_factory=dict)
    title: str = ""
    units: int | None = None
    overview: str = ""
    objectives: list[str] = field(default_factory=list)
    overview_page: Page | None = None
    policies: list[Page] = field(default_factory=list)
    flow: list[Page] = field(default_factory=list)
    sample: bool = False

    def dependencies(self, code, *, reverse=False, recursive=False):
        edges = {key: [parent for parent in codes(course.requires) if parent in self.courses]
                 for key, course in self.courses.items()}
        if reverse:
            edges = {key: [child for child, parents in edges.items() if key in parents] for key in edges}
        found = {}
        pending = [code]
        while pending:
            current = pending.pop(0)
            if current in found:
                continue
            found[current] = edges[current]
            if recursive:
                pending.extend(edges[current])
        return found


def read_catalog(documents, stop=None):
    catalog = Catalog()
    descriptions = {}
    for source, raw in documents:
        digest = sha(raw)
        term = None
        for locator, body in pdf_parts(raw, max_pages=80, ocr=False):
            if stop and stop.is_set():
                raise Interrupted("Request was stopped")
            page = Page(source, locator, digest, body)
            folded = normalized(body)
            if ("course flow" in folded and "semester" in folded
                    or "prerequisite flow" in folded and "graph" in folded):
                catalog.flow.append(page)
            description_table = "course description" in folded and bool(re.search(
                r"course code\s{2,}units\s{2,}course description", body, re.I))
            semester_table = bool(re.search(r"course code\s{2,}(?:descriptive title|course title)\s{2,}units", body, re.I))
            for line in body.splitlines():
                line = line.strip()
                cells = COLUMNS.split(line)
                if match := TERM.match(line):
                    term = tuple(ORDINALS.get(part.split()[0].lower(), part.split()[0]) for part in match.groups()[:2])
                    if semester_table:
                        catalog.terms[term] = (f"{match[1].title()} — {match[2].title()}", int(match[3]))
                if (semester_table and term and len(cells) == 4
                        and CODE.fullmatch(cells[0]) and cells[2].isdecimal()):
                    code = codes(cells[0])[0]
                    catalog.courses.setdefault(code, Course(code, cells[1], int(cells[2]), cells[3], term, page))
                if description_table and len(cells) == 3 and CODE.fullmatch(cells[0]) and cells[1].isdecimal():
                    descriptions[codes(cells[0])[0]] = (cells[2], page)
                if len(cells) == 5 and re.fullmatch(r"[A-Z]{2,5}", cells[1]) and all(
                        value.isdecimal() for value in cells[2:4]):
                    catalog.categories[cells[1]] = (cells[0], int(cells[2]), int(cells[3]))
                elif len(cells) == 2 and cells[0].casefold() in {"degree awarded", "program title", "programme title"}:
                    catalog.title = cells[1]
                elif len(cells) == 2 and cells[0].casefold() in {"total units", "total credits", "credit requirement"}:
                    if match := re.match(r"(\d+)\b", cells[1]):
                        catalog.units = int(match[1])
                        catalog.overview_page = page
            if match := re.search(r"\bProgram Overview\s+(.+?)(?:Program graduates will be able to|Summary of Units)", folded, re.I):
                catalog.overview = re.sub(r"\s+", " ", _original(body, match[1])).strip()
                catalog.overview_page = page
            if match := re.search(r"(?:Program graduates will be able to|Learning objectives)\s*:\s*(.*?)\s*Summary of Units",
                                  body, re.S | re.I):
                parts = re.split(r"\(\d+\)", " ".join(match[1].split()))
                catalog.objectives = [re.sub(r";\s+and$", "", part.strip(" .;")) for part in parts if part.strip()]
                catalog.overview_page = page
            if "retention:" in folded or ("graduation:" in folded and "gwa" in folded):
                catalog.policies.append(page)
            if catalog.overview_page == page and re.search(r"\b(?:hypothetical|illustration only)\b", folded):
                catalog.sample = True
    for code, (description, page) in descriptions.items():
        if code in catalog.courses:
            catalog.courses[code].description = description
            catalog.courses[code].description_page = page
    return catalog if len(catalog.courses) >= 3 else None


def _original(body, phrase):
    compact = " ".join(body.split())
    start = compact.casefold().find(phrase)
    return compact[start:start + len(phrase)] if start >= 0 else phrase


def curriculum_intent(question):
    value = normalized(question)
    if (re.search(r"\b(?:prerequisites?|pre requisite|requirements?|depends?|dependent)\b", value)
            or re.search(r"\b(?:which|what)\b[^.?!]*\b(?:subjects|courses)\b[^.?!]*\brequires?\b", value)):
        if CODE.search(question):
            return "dependency"
    if re.search(r"\b(?:subjects|courses)\b", value) and re.search(r"\byear\b", value) and "semester" in value:
        return "term"
    if re.search(r"\b(?:books?|textbooks?|reading list|book references)\b", value):
        return "books"
    if re.search(r"\b(?:powerpoint|pptx|slide deck|teaching slides)\b", value) and re.search(
            r"\b(?:create|generate|prepare|make|build|export)\b", value):
        return "slides"
    if re.search(r"\b(?:syllabus|(?:course|sample|teaching|lesson) outline)\b", value):
        return "syllabus"
    if re.search(r"\b(?:(?:teaching|instructional) materials|materials.*teach(?:ing)?)\b", value):
        return "materials"
    if re.search(r"\b(?:validate|assess|evaluate|align|achieve|meet|support|how well)\b", value) and re.search(
            r"\b(?:objectives|outcomes|goals)\b", value):
        return "alignment"
    if re.search(r"\b(?:objectives|outcomes)\b", value) and re.search(r"\b(?:program|curriculum|degree)\b", value):
        return "objectives"
    if re.search(r"\bcapstone\b", value) and re.search(r"\b(?:what|explain|describe)\b", value):
        return "capstone"
    if re.search(r"\b(?:grade|gwa|gpa|retention|graduation)\b", value) and re.search(
            r"\b(?:requirement|requirements|required|minimum|what)\b", value):
        return "policy"
    if re.search(r"\b(?:how many|total)\s+(?:credit )?(?:units|credits)\b", value):
        return "units"
    if re.search(r"\b(?:course categories|categories of courses|course classifications)\b", value):
        return "categories"
    if re.search(r"\b(?:what|which|give|list|show|name)\b", value) and re.search(r"\b(?:subjects|courses)\b", value):
        return "subjects"
    if re.search(r"\b(?:explain|describe|overview|summari[sz]e)\b", value) and re.search(
            r"\b(?:curriculum|course flowchart|content of the course|degree program|program structure|"
            r"(?:program|programme) is (?:organized|organised|structured)|(?:students|learners) learn)\b", value):
        return "overview"
    return ""


def curriculum_requests(question):
    parts = re.split(r"\s+(?:and|also)\s+(?=(?:what|which|how|list|explain|describe|assess)\b)", question, maxsplit=2, flags=re.I)
    requests = [(part, curriculum_intent(part)) for part in parts]
    intents = {intent for _, intent in requests}
    if len(intents) == len(parts) > 1 and intents <= {
            "subjects", "term", "units", "categories", "policy", "capstone", "objectives", "alignment", "overview", "dependency"}:
        return requests
    return [(question, curriculum_intent(question))]


def course_selection(catalog, question, previous=""):
    mentioned = list(dict.fromkeys(codes(question)))
    if mentioned:
        exact = [code for code in mentioned if code in catalog.courses]
        if exact:
            return exact
        if len(mentioned) == 1:
            return [code for code in catalog.courses if code.startswith(mentioned[0])]
        return []
    value = normalized(question)
    named = [code for code, course in catalog.courses.items() if normalized(course.title) in value]
    return named or ([previous] if previous in catalog.courses else [])


def rows(courses):
    return [[course.code, course.title, str(course.units), course.requires] for course in courses]


def group_pages(courses):
    return list(dict.fromkeys(course.page for course in courses))


def concept_terms(value):
    def root(word):
        return re.sub(r"(?:ments?|ing|ions?|s)$", "", word) if len(word) > 5 else word
    return {root(word) for word in tokens(value)
            if word.isalpha() and len(word) > 3 and word not in STOP and word not in
            {"intelligence", "intelligent", "system", "systems", "able", "practical", "about",
             "apply", "implement", "train", "reason", "model", "manage"}}


def category_prefix(catalog, question):
    value = normalized(question)
    for prefix, (name, _, _) in catalog.categories.items():
        if normalized(name) in value or re.search(r"\b" + prefix.lower() + r"\s+(?:subjects|courses)\b", value):
            return prefix
    return ""


def category_counts(catalog, prefix=""):
    actual = Counter(code.split()[0] for code in catalog.courses)
    return [(name, expected, actual[key]) for key, (name, expected, _) in catalog.categories.items()
            if (not prefix or prefix == key) and expected != actual[key]]


def term_selection(question):
    value = re.sub(r"\b(" + "|".join(ORDINALS) + r")\b", lambda m: ORDINALS[m[1]], normalized(question))
    def number(label):
        after = re.search(rf"\b{label}\s*([1-6])\b", value)
        before = re.search(rf"\b([1-6])\s*{label}\b", value)
        return (after or before)[1] if after or before else ""
    return number("year"), number("semester")
