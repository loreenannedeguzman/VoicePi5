"""Read labeled boxes and observed connectors in vector organization charts."""

from __future__ import annotations

import io
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import combinations

from pypdf import PdfReader

from .curriculum import Catalog, Page
from .extract import sha
from .index import STOP, tokens


ROLE = re.compile(r"^(?P<role>Vice Chancellor|Chancellor|Dean|(?:Department|Dept\.?) Chair)\b[ ,:–—-]*(?P<unit>.*)$", re.I)
PERSON = re.compile(r"^(?:(?:Dr|Prof|Mr|Ms|Mrs)\.\s+)?[^—–,:]{2,90}?\s*(?:[—–]|\s-\s)\s*(?:\S.*)?$")
SUBJECT = re.compile(r"\b(?:curricul\w*|course(?:s| titles)?|academic areas?|subjects?)\b", re.I)
ORG_CHART = re.compile(r"\b(?:org(?:ani[sz]ation(?:al)?)?[ _-]*(?:chart|structure)|reporting lines?|"
                       r"reporting relationship|department chairs?|vice chancellor|schools? report to)\b", re.I)
DIRECT_REPORTS = re.compile(r"^(?:please\s+)?who\s+reports?\s+(?:directly\s+)?to\s+(?:the\s+)?(.+?)[.?!]*$", re.I)
PROGRAM_OFFICE = re.compile(r"^(?:please\s+)?who\s+is\s+(?:the\s+)?"
                            r"(chancellor)\s+(?:of|for)\s+(?:the\s+)?[\w -]*\bprogram(?:me)?[.?!]*$", re.I)
TOLERANCE = 1.5


def requested(question):
    return bool((ORG_CHART.search(question) or DIRECT_REPORTS.fullmatch(question) or PROGRAM_OFFICE.fullmatch(question))
                and not re.search(
        r"^(?:please )?(?:make|create|generate|build|draw)\b", question, re.I))


@dataclass(frozen=True)
class Role:
    title: str
    unit: str
    name: str
    qualifications: str
    bounds: tuple[float, float, float, float]
    page: Page

    @property
    def label(self):
        separator = " " if self.unit.casefold().startswith("for ") else ", "
        return f"{self.title}{separator}{self.unit}" if self.unit else self.title


@dataclass
class Chart:
    nodes: list[Role]
    parent: dict[Role, Role]
    school: dict[Role, Role]
    fictional: bool

    def chain(self, node):
        chain = [node]
        while chain[0] in self.parent:
            chain.insert(0, self.parent[chain[0]])
        return chain


def _point(matrix, x, y):
    a, b, c, d, e, f = matrix
    return float(a * x + c * y + e), float(b * x + d * y + f)


def _compose(first, second):
    origin = _point(first, *second[4:])
    x = _point(first, second[0] + second[4], second[1] + second[5])
    y = _point(first, second[2] + second[4], second[3] + second[5])
    return (x[0] - origin[0], x[1] - origin[1], y[0] - origin[0], y[1] - origin[1], *origin)


def _bounds(points):
    xs, ys = zip(*points)
    return min(xs), min(ys), max(xs), max(ys)


def _geometry(operations):
    matrix = (1, 0, 0, 1, 0, 0)
    stack, shapes, segments, arrows = [], [], [], []
    path, points = [], []
    closed = False
    for args, op in operations:
        if op == b"q":
            stack.append(matrix)
        elif op == b"Q" and stack:
            matrix = stack.pop()
        elif op == b"cm":
            matrix = _compose(matrix, tuple(float(value) for value in args))
        elif op == b"h":
            closed = True
        elif op in {b"m", b"l", b"c", b"v", b"y", b"re"}:
            coords = list(map(float, args))
            if op == b"re":
                x, y, w, h = coords
                box = [_point(matrix, x, y), _point(matrix, x + w, y),
                       _point(matrix, x + w, y + h), _point(matrix, x, y + h)]
                points.extend(box)
                path.extend(zip(box, box[1:] + box[:1]))
                closed = True
            else:
                new = [_point(matrix, x, y) for x, y in zip(coords[::2], coords[1::2])]
                if op == b"l" and points:
                    path.append((points[-1], new[-1]))
                points.extend(new)
        elif op in {b"n", b"S", b"s", b"f", b"f*", b"B", b"B*", b"b", b"b*"}:
            box = False
            if points and op != b"n":
                bounds = _bounds(points)
                if ((closed or op not in {b"S", b"s"}) and len(points) >= 4
                        and bounds[2] - bounds[0] >= 40 and bounds[3] - bounds[1] >= 12):
                    shapes.append(bounds)
                    box = True
                elif (op not in {b"S", b"s"} and len(points) == 3
                      and 2 < bounds[2] - bounds[0] < 20 and 2 < bounds[3] - bounds[1] < 20):
                    tip, *base = sorted(points, key=lambda point: point[1])
                    if abs(base[0][1] - base[1][1]) <= TOLERANCE:
                        arrows.append((tip, ((base[0][0] + base[1][0]) / 2, base[0][1])))
            if not box and op in {b"S", b"s", b"B", b"B*", b"b", b"b*"}:
                segments.extend(path)
            path, points = [], []
            closed = False
    return list(dict.fromkeys(shapes)), list(dict.fromkeys(segments)), arrows


def _on(point, segment, tolerance=TOLERANCE):
    a, b = segment
    x, y = point
    left, bottom, right, top = _bounds(segment)
    if not (left - tolerance <= x <= right + tolerance and bottom - tolerance <= y <= top + tolerance):
        return False
    magnitude = max(abs(a[0] - b[0]), abs(a[1] - b[1]), 1)
    return abs((x - a[0]) * (b[1] - a[1]) - (y - a[1]) * (b[0] - a[0])) <= tolerance * magnitude


def _parents(nodes, segments, arrows):
    if len(segments) > 450:
        return {}
    links = defaultdict(set)
    for i, j in combinations(range(len(segments)), 2):
        if any(_on(point, segments[j]) for point in segments[i]) or any(
                _on(point, segments[i]) for point in segments[j]):
            links[i].add(j)
            links[j].add(i)
    found = defaultdict(list)
    for parent in nodes:
        left, bottom, right, _ = parent.bounds
        starts = [i for i, segment in enumerate(segments)
                  if any(left <= x <= right and abs(y - bottom) <= TOLERANCE for x, y in segment)
                  and min(point[1] for point in segment) < bottom - TOLERANCE]
        visited = set(starts)
        for i in starts:
            extensions = links[i] - visited
            starts.extend(extensions)
            visited.update(extensions)
        if not visited:
            continue
        reachable = [segments[i] for i in visited]
        for child in nodes:
            x1, _, x2, top = child.bounds
            if top >= bottom - TOLERANCE:
                continue
            direct = any(x1 + TOLERANCE < x < x2 - TOLERANCE and abs(y - top) <= TOLERANCE
                         and max(a[1] for a in segment) > top + TOLERANCE
                         for segment in reachable for x, y in segment)
            arrow = any(x1 <= tip[0] <= x2 and abs(tip[1] - top) <= TOLERANCE
                        and any(_on(base, segment, tolerance=2) for segment in reachable)
                        for tip, base in arrows)
            if direct or arrow:
                found[child].append(parent)
    return {node: parents[0] for node, parents in found.items() if len(parents) == 1}


def read_chart(source, raw):
    reader = PdfReader(io.BytesIO(raw))
    for number, pdf_page in enumerate(reader.pages[:8], 1):
        content = pdf_page.get_contents()
        if content is None or len(content.operations) > 15_000:
            continue
        lines = []
        def visit(body, cm, tm, font, size):
            if body.strip():
                point = _point(_compose(tuple(cm), tuple(tm)), 0, 0)
                lines.append((point, " ".join(body.strip().split())))
        body = pdf_page.extract_text(visitor_text=visit)
        if not ORG_CHART.search(body):
            continue
        boxes, segments, arrows = _geometry(content.operations)
        page = Page(source, f"page {number}", sha(raw), body)
        nodes = []
        for left, bottom, right, top in boxes:
            labels = [line for (x, y), line in sorted(lines, key=lambda item: (-item[0][1], item[0][0]))
                      if left <= x < right and bottom < y < top]
            role = ROLE.match(labels[0]) if labels else None
            if role is None:
                continue
            person = next((index for index, line in enumerate(labels[1:], 1) if PERSON.fullmatch(line)), None)
            if person is None:
                continue
            name, _, qualifications = re.split(r"([—–]|\s-\s)", labels[person], maxsplit=1)
            unit = " ".join([role["unit"], *labels[1:person]]).strip()
            title = "Department Chair" if "chair" in role["role"].casefold() else role["role"]
            nodes.append(Role(title, unit, name.strip(), " ".join([qualifications.strip(), *labels[person + 1:]]).strip(),
                              (left, bottom, right, top), page))
        schools = [node for node in nodes if node.title.casefold() == "dean" and node.unit]
        chairs = [node for node in nodes if node.title == "Department Chair"]
        if not schools or not chairs:
            continue
        school = {chair: min(schools, key=lambda dean: abs(
            (dean.bounds[0] + dean.bounds[2]) - (chair.bounds[0] + chair.bounds[2]))) for chair in chairs}
        parent = _parents(nodes, segments, arrows)
        school.update({chair: parent[chair] for chair in chairs if parent.get(chair) in schools})
        return Chart(nodes, parent, school, bool(re.search(r"\b(?:fictional|hypothetical)\b", body, re.I)))
    return None


def _words(value):
    return [word for word in tokens(value) if word not in STOP]


def _phrase(value, text):
    return " " + " ".join(_words(value)) + " " in " " + " ".join(_words(text)) + " "


def _initials(words):
    return {"".join(word[0] for word in words[start:end])
            for start in range(len(words)) for end in range(start + 3, min(start + 5, len(words) + 1))}


def _labels(chain):
    return " → ".join(f"{node.label} {node.name}" for node in chain)


def report(chart, question, catalog: Catalog | None):
    if direct := DIRECT_REPORTS.fullmatch(question):
        manager = list(dict.fromkeys(node for node in chart.nodes if
                                     tokens(direct[1]) in (tokens(node.title), tokens(node.label), tokens(node.name))))
        if len(manager) == 1:
            parent = manager[0]
            reports = [child for child, leader in chart.parent.items() if leader == parent]
            if reports:
                return (f"The chart shows these direct reports to {parent.label} {parent.name}.\n"
                        + "\n".join(f"{node.name}, {node.label}" for node in reports),
                        [parent.page, *(node.page for node in reports)], [])
            return f"The chart shows no direct reporting lines to {parent.label} {parent.name}.", [parent.page], []
        if manager:
            return "The chart lists several people with that role. Which person or unit do you mean?", [node.page for node in manager], []
        return "I couldn’t find that role or person in the chart’s reporting lines.", [node.page for node in chart.nodes], []
    if office := PROGRAM_OFFICE.fullmatch(question):
        matches = [node for node in chart.nodes if tokens(node.title) == tokens(office[1])]
        if len(matches) == 1:
            node = matches[0]
            return f"The chart lists {node.name} as the university’s {node.title}.", [node.page], []
    schools = [node for node in chart.nodes if node.title.casefold() == "dean" and node.unit]
    query_words = set(_words(question))
    selected = [school for school in schools if _phrase(school.unit, question)]
    if not selected:
        selected = [school for school in schools
                    if len(set(_words(school.unit))) >= 3 and set(_words(school.unit)) <= query_words]
    if not selected:
        named_chairs = [chair for chair in chart.school if _phrase(chair.name, question) or
                        len(_words(chair.unit)) >= 2 and _phrase(chair.unit, question)]
        selected = list(dict.fromkeys(chart.school[chair] for chair in named_chairs)) or schools
    current = [chair for chair, school in chart.school.items() if school in selected]

    dean_lines = [f"{school.name} is Dean of the {school.unit}. The chart lists {school.qualifications}."
                  for school in selected]
    paragraphs = [" ".join(dean_lines)]
    if chart.fictional:
        paragraphs.append("The chart describes a hypothetical university with fictional names and credentials.")

    if re.search(r"\b(?:chairs?|report|hierarchy|chain|organization|organisation|org chart)\b", question, re.I):
        offices = [chart.chain(school) for school in selected]
        if any(len(chain) > 1 for chain in offices):
            paragraphs.append("Reporting lines shown in the chart\n" + "\n".join(_labels(chain) for chain in offices))
        chair_lines = [
            f"The {school.unit} chair roster is {_join(f'{chair.name} ({chair.unit})' for chair in current if chart.school[chair] == school)}."
            for school in selected if any(chart.school[chair] == school for chair in current)
        ]
        if chair_lines:
            paragraphs.append("\n".join(chair_lines) + " Their listed qualifications are in the table.")

    mapped = defaultdict(list)
    bridges = []
    if catalog is not None and SUBJECT.search(question):
        counts = Counter(word for chair in chart.school for word in set(_words(chair.unit)))
        for course in catalog.courses.values():
            words = _words(course.title)
            abbreviations = _initials(words)
            for chair in chart.school:
                terms = _words(chair.unit)
                shared = set(terms) & set(words)
                literal = len(terms) > 1 and _phrase(chair.unit, course.title)
                distinctive = {term for term in shared if len(term) >= 4 and counts[term] == 1
                               and term not in {"data", "systems", "policy", "methods", "applied"}}
                acronym = set(terms) & abbreviations
                if not (literal or distinctive or acronym):
                    continue
                focused = _phrase(course.title, question) or course.code in question.upper() or bool(
                    (set(words) & query_words & (distinctive or set(terms))) - {"ai", "systems"})
                if focused or chair in current:
                    mapped[chair].append(course)
        if mapped:
            within, outside = [], []
            for chair in dict.fromkeys([*current, *mapped]):
                courses = mapped.get(chair, [])
                if not courses:
                    continue
                terms = set(_words(chair.unit))
                courses.sort(key=lambda course: (-int(_phrase(chair.unit, course.title)),
                                                 -len(terms.intersection(_words(course.title)))))
                identifiers = _join(course.label for course in courses[:4])
                topics = [course.description.split(";")[0].rstrip(".") for course in courses[:4] if course.description]
                detail = " The course content includes " + _join(topic[0].lower() + topic[1:] for topic in topics) + "." if topics else ""
                if chair in current:
                    within.append(f"{chair.unit} ({chair.name}) is a subject match for {identifiers}.{detail}")
                    continue
                dean = chart.school[chair]
                placement = (f"The chart links {chair.name} to Dean {dean.name}." if chart.parent.get(chair) == dean else
                             f"The box appears under Dean {dean.name} without a visible reporting line to the chair.")
                outside.append(f"{chair.name} chairs {chair.unit} in {dean.unit} and is a subject match for "
                               f"{identifiers}.{detail} {placement}")
            if within:
                paragraphs.append("Academic matches within the requested school\n" + "\n".join(within))
            if outside:
                paragraphs.append("Academic matches in other schools\n" + "\n".join(outside))
            already_mapped = {course.code for courses in mapped.values() for course in courses}
            for course in catalog.courses.values():
                labels = [course.title, *re.split(r"\s+and\s+", course.title, flags=re.I)]
                if course.code in already_mapped or not any(len(_words(label)) > 1 and _phrase(label, question) for label in labels):
                    continue
                direct = set(catalog.dependencies(course.code)[course.code])
                for chair, related in mapped.items():
                    for prior in related:
                        if prior.code in direct:
                            bridges.append((course, prior, f"{course.label} requires {prior.label}. That prerequisite connects "
                                            f"this subject academically to {chair.unit}, chaired by {chair.name}."))
            if bridges:
                paragraphs.append("Academic connections through prerequisites\n" + "\n".join(line for _, _, line in bridges))
        paragraphs.append("The organization chart supplies the people, credentials, and observed reporting lines. "
                          "The curriculum supplies the course titles and descriptions. The academic matches above are inferred, "
                          "and individual course ownership remains undetermined.")
    elif SUBJECT.search(question):
        paragraphs.append("I could verify the chart’s roles and reporting lines. I couldn’t identify readable course tables for the academic comparison.")

    visible = list(dict.fromkeys([*current, *mapped]))
    tables = []
    pages = [node.page for node in chart.nodes]
    pages.extend(page for course, prior, _ in bridges for item in (course, prior) for page in item.pages())
    if visible:
        rows = []
        for chair in visible:
            dean = chart.school[chair]
            chain = chart.chain(chair)
            relationship = (_labels(chain) if len(chain) > 1 else _labels(chart.chain(dean)) +
                            f". The chair’s box is grouped under {dean.unit} without a visible connector to the dean.")
            associated = mapped[chair]
            rows.append([chair.unit, chair.name, chair.qualifications, dean.unit, relationship,
                         " · ".join(course.label for course in associated[:4])])
            pages.extend(course.page for course in associated[:4])
        tables.append((["Department", "Chair", "Listed qualifications", "School", "Reporting path shown",
                        "Related curriculum courses (inferred)"], rows))
    return "\n\n".join(paragraphs), list(dict.fromkeys(pages)), tables


def _join(values):
    values = list(values)
    return ", ".join(values[:-1]) + " and " + values[-1] if len(values) > 1 else "".join(values)
