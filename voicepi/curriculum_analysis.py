"""Assemble course-plan answers from the catalog's rows and prerequisite graph."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from itertools import zip_longest

from .curriculum import Catalog, Course, ORDINALS, Page, TERM, codes, term_selection
from .index import tokens


SPOKEN = re.compile(r"\b(?:read|say|speak)\b[^.!?]{0,60}\b(?:aloud|out loud|to me)\b"
                    r"|\bspoken (?:walk[ -]?through|overview|summary|explanation)\b", re.I)
COURSE_CONTEXT = re.compile(r"\b(?:curriculum|catalog|semester|subjects?|courses?|prerequisites?|program|programme)\b", re.I)
PATH_REQUEST = re.compile(r"\b(?:progress(?:es|ion)?|pathway|sequenc(?:e|ing)|trace)\b", re.I)
TERMS_REQUEST = re.compile(
    r"\b(?:all|each|every|the (?:eight|six|four|8|6|4))\s+(?:of the\s+)?semesters\b"
    r"|\b(?:entire|overall|whole|full)\b[^.!?]{0,55}\b(?:program|programme|curriculum)\b", re.I)
FOUNDATIONS = re.compile(r"\b(?:foundations? for|prepare(?:s|d)?\b[^.!?]{0,60}\b(?:for|to)|"
                         r"foundational subjects?|most important foundations?)\b", re.I)
SHARE_REQUEST = re.compile(
    r"\b(?:percentage|percent|proportion|share)\b|\bunits (?:are )?(?:allocated|assigned)\b", re.I)
COMPARISON = re.compile(r"\b(?:differ(?:ence|ences|s)?|compare|distinguish)\b", re.I)
ROLES = re.compile(r"\b(?:capstone|thesis|internship|practicum|placement)\b", re.I)
REVERSE = re.compile(r"\b(?:depend(?:s|ent)? (?:directly )?on|lists?\b[^.!?]{0,65}\bas (?:a |the )?prerequisite|"
                     r"courses?\s+(?:that\s+)?require|(?:take|study) next after)\b", re.I)
STUDENT_PATH = re.compile(r"\bstudents?\b[^.!?]{0,42}\b(?:progress\w*|advance\w*|move\w*)\b[^.!?]{0,105}\b(?:from|to)\b", re.I)


@dataclass
class Report:
    sections: list[str] = field(default_factory=list)
    pages: list[Page] = field(default_factory=list)
    tables: list[tuple[list[str], list[list[str | int]]]] = field(default_factory=list)
    speech: str = ""
    table_after_intro: bool = False

    def cite(self, courses):
        self.pages.extend(page for course in courses for page in course.pages())


def requested(question):
    """Keep simple course lookups on their existing paths."""
    if not (COURSE_CONTEXT.search(question) or STUDENT_PATH.search(question)) or re.search(
            r"\b(?:generate|create|prepare|make|publish|commit|upload)\b[^.!?]*\b(?:syllabus|"
            r"teaching materials|outline|powerpoint|github)\b", question, re.I):
        return False
    many_terms = TERMS_REQUEST.search(question) and not all(term_selection(question))
    return bool(many_terms or FOUNDATIONS.search(question) or STUDENT_PATH.search(question)
                or (PATH_REQUEST.search(question) and re.search(
                    r"\b(?:subject|subjects|courses|from .+ to|advanced|course descriptions)\b", question, re.I))
                or SHARE_REQUEST.search(question) and re.search(r"\b(?:units|credits|major|program)\b", question, re.I)
                or REVERSE.search(question) and len(set(codes(question))) > 1)


def _mentions(catalog, question, *, single_words=False):
    phrase = " " + " ".join(tokens(question)) + " "
    category_names = {re.sub(r"\s+(?:core|major)$", "", name.casefold())
                      for name, _, _ in catalog.categories.values()}
    matches = {}
    for course in catalog.courses.values():
        title = course.title.casefold()
        short = re.sub(r"^(?:principles|foundations|introduction|fundamentals|basics) (?:of|to) ", "", title)
        short = re.sub(r" (?:fundamentals|principles|methods|basics)$", "", short)
        names = {title, short, *re.split(r"\s+(?:for|and)\s+", short)} - category_names
        if single_words:
            names.update(token for token in tokens(short) if token in {
                "programming", "calculus", "statistics", "probability", "optimization", "algebra",
            })
        positions = [phrase.index(text) for name in names if
                     (len(tokens(name)) > 1 or single_words and len(name) >= 7)
                     and (text := " " + " ".join(tokens(name)) + " ") in phrase]
        code = " " + " ".join(tokens(course.code)) + " "
        compact = " " + "".join(tokens(course.code)) + " "
        positions.extend(phrase.index(item) for item in (code, compact) if item in phrase)
        if positions:
            matches[course.code] = min(positions)
    return [catalog.courses[code] for code in sorted(matches, key=matches.get)]


def _years(catalog, *, highlights=4):
    result = {}
    for course in catalog.courses.values():
        result.setdefault(course.term[0], []).append(course)
    ancillary = {code for code, (name, _, _) in catalog.categories.items() if re.search(
        r"\b(?:general education|physical education|service training)\b", name, re.I)}
    for year, courses in result.items():
        key_courses = [course for course in courses if course.code.split()[0] not in ancillary] or courses
        landmarks = [course for course in key_courses if ROLES.search(course.title)]
        core = {code for code, (name, _, _) in catalog.categories.items() if re.search(r"\b(?:major|core)\b", name, re.I)}
        terms = {}
        for course in key_courses:
            if course not in landmarks:
                terms.setdefault(course.term[1], []).append(course)
        ranked = [sorted(items, key=lambda item: item.code.split()[0] not in core) for items in terms.values()]
        spread = [item for row in zip_longest(*ranked) for item in row if item]
        first = spread[:max(1, highlights - len(landmarks))]
        yield year, sorted(first + landmarks[:highlights], key=lambda course: course.term)


def _joined(values):
    values = list(values)
    if len(values) > 2:
        return ", ".join(values[:-1]) + ", and " + values[-1]
    return " and ".join(values)


def _foundation_reason(course):
    title = course.title.casefold()
    patterns = (
        ("linear algebra", "Vectors and matrices represent data, model inputs, and weights."),
        ("discrete mathematics|discrete structures", "Logic and discrete structures support algorithms and symbolic reasoning."),
        ("probability|statistics", "Probability and statistics help you reason about uncertainty and evaluate results from samples."),
        ("calculus|optimization", "Rates of change and optimization help explain how models learn by reducing a loss."),
        ("programming|data structures|algorithms", "Programming and algorithms let you implement, test, and debug models and data pipelines."),
    )
    return next((reason for pattern, reason in patterns if re.search(pattern, title)), "")


def _prep_courses(catalog, question, targets):
    first_year = bool(re.search(r"\bfirst[ -]year\b", question, re.I))
    earliest = next(iter(catalog.terms))[0] if catalog.terms else ""
    mentioned = _mentions(catalog, question, single_words=True)
    direct = {code for target in targets[:1] for code in catalog.dependencies(target.code)[target.code]}
    relevant = [course for course in catalog.courses.values()
                if (_foundation_reason(course) or course.code in direct and course.description)
                and (course in mentioned or course.term[0] == earliest or course.code in direct
                     or not first_year and targets and course.term <= targets[0].term)]
    if first_year:
        relevant = [course for course in relevant if course.term[0] == earliest]
    def rank(course):
        title = course.title.casefold()
        methods = re.search(r"linear algebra|probability|statistics|calculus|optimization", title)
        return (course.code not in direct, not bool(methods), course.term)
    return sorted(relevant, key=rank)[:8]


def _year_story(catalog):
    """Use a year’s subject matter and project work to explain its place in the sequence."""
    topic_patterns = (
        ("programming", "learn to write programs"),
        ("linear algebra|calculus|discrete mathematics", "build the mathematical foundations for reasoning and modeling"),
        ("probability|statistics", "use probability to reason about uncertainty"),
        ("principles of machine learning", "train and evaluate machine-learning models"),
        ("deep learning", "begin training neural networks"),
        ("data engineering", "build the pipelines that supply those models with data"),
        ("natural language processing|computer vision|robotics|generative ai", "apply AI to specialized problems"),
        ("governance|ai ethics", "consider the risks and responsibilities of deploying AI"),
        ("explainable|trustworthy", "evaluate how reliable and explainable AI systems are"),
    )
    stories = []
    for year, highlights in _years(catalog):
        courses = [course for course in catalog.courses.values() if course.term[0] == year]
        titles = " ".join(course.title for course in courses).casefold()
        topics = [action for pattern, action in topic_patterns if re.search(pattern, titles)]
        if "principles of machine learning" in titles:
            topics = [item for item in topics if "mathematical foundations" not in item]
        specialized = [label for pattern, label in (("natural language processing", "language"),
                       ("computer vision", "images and video"), ("generative ai", "generative models"),
                       ("robotics", "robotics")) if re.search(pattern, titles)]
        if specialized:
            topics = [action if action != "apply AI to specialized problems"
                      else f"apply AI to {_joined(specialized)}" for action in topics]
        for course in courses:
            description = course.description.casefold()
            if "capstone" in course.title.casefold():
                if "prototype" in description:
                    topics.append("design and prototype your capstone system")
                elif "defense" in description:
                    topics.append("evaluate and defend your capstone")
            elif "internship" in course.title.casefold():
                topics.append("apply your skills in an industry internship")
        story = _joined(topics[:4]) or "study " + _joined(course.title for course in highlights)
        stories.append(f"In year {year}, you {story}.")
    return stories


def _learning_shift(course):
    description = course.description.casefold()
    if "supervised" in description and "model evaluation" in description:
        return "You learn to choose and evaluate models for prediction or finding patterns."
    if "neural networks" in description and "backpropagation" in description:
        return "The focus shifts to training layered neural networks and understanding how backpropagation updates them."
    if "fine-tuning" in description and "prompting" in description:
        return "The focus shifts to adapting and evaluating generative models, including systems that retrieve context before generating an answer."
    return ""


def _paths(catalog, starts, targets, *, intermediate=False):
    wanted = {course.code for course in targets}
    paths = []
    for start in starts:
        edges = catalog.dependencies(start.code, reverse=True, recursive=True)
        queue = [(start.code,)]
        visited = {start.code}
        while queue:
            path = queue.pop(0)
            for next_code in edges[path[-1]]:
                if next_code in visited:
                    continue
                visited.add(next_code)
                extended = (*path, next_code)
                queue.append(extended)
                if next_code in wanted and (intermediate or all(code in wanted or code == start.code for code in path)):
                    paths.append(extended)
    return [path for path in paths if not any(other[:len(path)] == path and len(other) > len(path) for other in paths)]


def _semester_courses(catalog, term):
    groups = {}
    for course in catalog.courses.values():
        if course.term != term:
            continue
        prefix = course.code.split()[0]
        area = catalog.categories.get(prefix, ("Courses",))[0]
        if ROLES.search(course.title):
            area = "Capstone and internship"
        elif re.search(r"general education|physical education|service training", area, re.I):
            area = "Other requirements"
        groups.setdefault(area, []).append(course.label)
    if len(groups) <= 1:
        return " · ".join(course for group in groups.values() for course in group)
    return "\n".join(f"{area} — " + " · ".join(group) for area, group in groups.items())


def _flow_confirmation(catalog):
    totals = {}
    for page in catalog.flow:
        for line in page.body.splitlines():
            heading = re.sub(r"\s+(\d+)\s+units?$", r" (\1 UNITS)", line.strip(), flags=re.I)
            match = TERM.match(heading)
            if match:
                labels = [part.split()[0].casefold() for part in match.groups()[:2]]
                term = tuple(ORDINALS.get(label, label) for label in labels)
                totals[term] = int(match[3])
    compared = [(name, units, totals[term]) for term, (name, units) in catalog.terms.items() if term in totals]
    if not compared:
        return ""
    differences = [f"{name} lists {units} units in the curriculum and {flow_units} in the flowchart"
                   for name, units, flow_units in compared if units != flow_units]
    if differences:
        return " " + ". ".join(differences) + "."
    return f" The curriculum tables and flowchart agree on the unit loads for {len(compared)} semesters."


def analyze(catalog, question):
    report = Report()
    timeline = TERMS_REQUEST.search(question) and not all(term_selection(question))
    progression = bool(PATH_REQUEST.search(question) or STUDENT_PATH.search(question))
    foundations = FOUNDATIONS.search(question) or bool(timeline and re.search(r"\bfoundational\b", question, re.I))
    explicit = _mentions(catalog, question, single_words=progression)
    preparatory = []
    if not timeline and re.search(r"\b(?:program(?:me)? totals|total (?:number of )?(?:units|credits|courses))\b", question, re.I):
        total = catalog.units or sum(course.units for course in catalog.courses.values())
        report.sections.append(f"{catalog.title or 'The program'} has {total} units and {len(catalog.courses)} courses "
                               f"across {len(catalog.terms)} semesters." +
                               (" This is a hypothetical sample curriculum." if catalog.sample else "") + _flow_confirmation(catalog))
        report.pages.extend([catalog.overview_page, *catalog.flow[:1]])
    if not timeline and progression and not explicit:
        report.sections.append("How the student progresses\n" + " ".join(_year_story(catalog)))
        report.sections.append("Key courses by year\n" + "\n".join(
            f"Year {year}: {_joined(course.label for course in highlights)}."
            for year, highlights in _years(catalog, highlights=5)))
        report.pages.extend([catalog.overview_page, *catalog.flow])
        report.cite(catalog.courses.values())
        earliest = next(iter(catalog.terms), ("", ""))[0]
        early = [course for course in catalog.courses.values() if _foundation_reason(course)
                 and course.term[0] == earliest]
        for course in early[:5]:
            descendants = [catalog.courses[code] for code in catalog.dependencies(course.code, reverse=True)[course.code]]
            later = [child.label for child in descendants if child.term[0] != course.term[0]]
            if later:
                report.sections.append(f"{course.label} prepares students for {_joined(later)}. {_foundation_reason(course)}")
    if timeline:
        total = catalog.units or sum(course.units for course in catalog.courses.values())
        opening = f"{catalog.title or 'The program'} has {total} units and {len(catalog.courses)} courses across {len(catalog.terms)} semesters."
        if catalog.sample:
            opening += " This is a hypothetical sample curriculum."
        report.sections.append(opening + _flow_confirmation(catalog))
        report.table_after_intro = True
        report.tables.append((["Semester", "Units", "Courses by area"], [
            [name, units, _semester_courses(catalog, term)]
            for term, (name, units) in catalog.terms.items()
        ]))
        report.pages.extend([catalog.overview_page, *catalog.flow, *(course.page for course in catalog.courses.values())])
        if ROLES.search(question):
            role_courses = [course for course in catalog.courses.values() if ROLES.search(course.title)]
            if role_courses:
                report.sections.append("Capstone and internship requirements\n" + "\n".join(
                    f"{course.label} ({course.units} units). Entry requirement: {course.requires.rstrip('.').replace('>= ', 'at least ')}. "
                    f"{course.description}" for course in role_courses))
                report.cite(role_courses)

    if foundations:
        earliest = next(iter(catalog.terms))[0] if catalog.terms else ""
        learning = [course for course in explicit if course.term[0] != earliest]
        preparatory = _prep_courses(catalog, question, learning)
        if preparatory:
            notes = []
            for course in preparatory:
                dependent = [catalog.courses[item] for item in catalog.dependencies(course.code, reverse=True)[course.code]]
                description = _foundation_reason(course) or course.description
                credit = ""
                if learning and course.term == learning[0].term and course != learning[0]:
                    credit = f" It is scheduled alongside {learning[0].code} in the curriculum."
                elif dependent:
                    credit = " The catalog lists it as a prerequisite for " + _joined(child.code for child in dependent) + "."
                notes.append(f"{course.label}. {description}{credit}")
                report.cite([course, *dependent])
            lead = "Foundations and why they matter\n"
            if learning:
                target = learning[0]
                lead += f"{target.label} lists {target.requires} as its direct prerequisites.\n"
                report.cite([target])
            report.sections.append(lead + "\n".join(notes))
            if re.search(r"\bfirst[ -]year\b", question, re.I) and len(catalog.terms) > 2:
                following = list(dict.fromkeys(year for year, _ in catalog.terms))[1:2]
                majors = {code for code, (name, _, _) in catalog.categories.items()
                          if re.search(r"\b(?:major|core)\b", name, re.I)}
                within = [course for course in catalog.courses.values() if course.term[0] in [earliest, *following]]
                goals = {course.code for course in within if course.term[0] in following
                         and course.code.split()[0] in majors}
                roots = [course for course in preparatory if not set(codes(course.requires)).intersection(
                    item.code for item in preparatory)]
                preparation = [path for path in _paths(catalog, roots, within) if path[-1] in goals]
                if preparation:
                    report.sections.append("First-year preparation for second-year courses\n" + "\n".join(
                        " → ".join(catalog.courses[code].label for code in path) for path in preparation[:6]))
                    report.cite(catalog.courses[code] for path in preparation[:6] for code in path)

    if progression and timeline:
        shifts = [(course, _learning_shift(course)) for course in catalog.courses.values()]
        steps = [f"{course.label}. {summary}" for course, summary in shifts if summary]
        if steps:
            report.sections.append("How AI study advances\n" + "\n".join(steps))
            report.cite(course for course, summary in shifts if summary)
    if progression and explicit:
        starts = [course for course in explicit if not set(codes(course.requires)).intersection(item.code for item in explicit)]
        targets = explicit
        trace = bool(STUDENT_PATH.search(question) or re.search(r"\btrace\b[^.!?]{0,50}\bprerequisites?\b", question, re.I))
        if timeline and len(explicit) == 1:
            anchor = explicit[0]
            downstream = catalog.dependencies(anchor.code, reverse=True, recursive=True)
            targets = [catalog.courses[code] for code in list(downstream)[:9]]
        traced = []
        if trace:
            closure = {code for target in targets for code in catalog.dependencies(target.code, recursive=True)}
            traced = [course for course in catalog.courses.values() if course.code in closure]
            starts = [course for course in traced if not catalog.dependencies(course.code)[course.code]]
        paths = _paths(catalog, starts, targets, intermediate=trace)
        if paths:
            report.sections.append("Prerequisite pathways\n" + "\n".join(
                " → ".join(catalog.courses[code].label for code in path) for path in paths[:8]))
            report.cite(catalog.courses[code] for path in paths[:8] for code in path)
        if traced:
            report.sections.append("The prerequisite table follows each requested subject back through its listed requirements.")
            report.tables.append((["Course", "Direct prerequisites"],
                                  [[course.label, course.requires] for course in traced]))
            report.cite(traced)
    clauses = re.split(r"(?:[.!?]\s+|\n+)", question.strip())
    reverse = {course.code: course for clause in clauses if REVERSE.search(clause)
               for course in _mentions(catalog, clause)}
    if reverse:
        lines = []
        for course in reverse.values():
            children = [catalog.courses[code] for code in catalog.dependencies(course.code, reverse=True)[course.code]]
            names = _joined(item.label for item in children)
            lines.append(f"{course.code} is a direct prerequisite for {names}."
                         if names else f"The catalog lists no courses that directly require {course.code}.")
            report.cite([course, *children])
        report.sections.append("Which courses depend directly on each subject\n" + "\n".join(lines))
        scenario = re.search(r"\bcompleted\s+([A-Z]{2,5}\s*\d+)\s+but\s+(?:has\s+)?not\s+(?:yet\s+)?(?:completed\s+)?([A-Z]{2,5}\s*\d+)",
                             question, re.I)
        if scenario:
            completed, pending = codes(" ".join(scenario.groups()))
            if completed in reverse and pending in reverse and completed != pending:
                available = [course for course in catalog.courses.values()
                             if course.requires.replace(" ", "").casefold() == completed.replace(" ", "").casefold()]
                if available:
                    report.sections.append(f"With {completed} completed, you meet the listed course prerequisites for "
                                           f"{_joined(course.code for course in available)}. Completing {pending} separately "
                                           "satisfies the prerequisite listed for its direct dependents.")

    comparison = {course.code: course for clause in clauses if COMPARISON.search(clause)
                  for course in _mentions(catalog, clause)}
    described = list(comparison.values())
    if described:
        report.sections.append("How the course content changes\n" + "\n".join(
            f"{course.label}. " + " ".join(filter(None, [_learning_shift(course), course.description]))
            + (" It builds on " + course.requires + " according to the prerequisite table."
               if course.requires.casefold() != "none" else "") for course in described))
        report.cite(described)
    if explicit and not timeline and re.search(r"\b(?:prerequisites?|course descriptions?)\b", question, re.I):
        records = {course.code: course for course in [*preparatory, *explicit]}
        rows = [[course.code, course.title, course.requires, course.description or "Title and prerequisites listed"]
                for course in records.values()]
        report.tables.append((["Code", "Course", "Direct entry requirements", "Catalog description"], rows))
        report.cite(records.values())
        matching_graphs = [page for page in catalog.flow if "prerequisite flow" in page.body.casefold()
                           and len(set(records) & set(codes(page.body))) >= 2]
        if matching_graphs:
            report.pages.extend(matching_graphs)
            report.sections.append("The flowchart shows the semester sequence. The direct requirements and descriptions in the table come from the curriculum.")

    if SHARE_REQUEST.search(question):
        category = _requested_category(catalog, question)
        if category:
            name, count, units = category
            total = catalog.units or sum(course.units for course in catalog.courses.values())
            report.sections.append(f"{name} accounts for {units} of {total} units, or {100 * units / total:.1f}% of the program, "
                                   f"across {count} courses.")
            report.pages.append(catalog.overview_page)
    if (timeline or progression) and (SPOKEN.search(question) or re.search(r"\b(?:summari[sz]e|summary|incoming|new student)\b", question, re.I)):
        spoken = " ".join(_year_story(catalog))
        report.sections.append("Summary for an incoming student\n" + spoken)
        if SPOKEN.search(question):
            report.speech = spoken
    return report


def _requested_category(catalog, question):
    value = " " + " ".join(tokens(question)) + " "
    for name, count, units in catalog.categories.values():
        short = re.sub(r"\s+(?:core|major)$", "", name.casefold())
        if " " + " ".join(tokens(short)) + " " in value:
            return name, count, units
    if re.search(r"\bmajor\b", question, re.I):
        majors = [row for row in catalog.categories.values() if re.search(r"\b(?:core|major)\b", row[0], re.I)]
        if len(majors) == 1:
            return majors[0]
    return None
