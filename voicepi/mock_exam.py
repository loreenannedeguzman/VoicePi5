"""Assemble an exam and answer key from checked PDF passages."""
from dataclasses import dataclass
import re

from pypdf.errors import PyPdfError

from .extract import InputError, pdf_parts
from .hermes import Interrupted


EXAM_REQUEST = re.compile(r"\b(?:mock|practice|sample)\s+(?:exam(?:ination)?|test|quiz)\b", re.I)
EXERCISE = re.compile(r"^\s*(?:exercise|problem|question)\s+\d+[.:)]\s*([^\n]+)\n", re.I | re.M)
QUESTION = re.compile(r"^\s*(?:problem|question)\s*[.:]\s*", re.I | re.M)
ANSWER = re.compile(r"^\s*(?:worked\s+)?(?:answer(?:\s+and\s+reasoning)?|solution)\s*[.:]\s*", re.I | re.M)
END_ANSWER = re.compile(r"^\s*(?:if you missed it\s*:|trap\s*:|page\s+\d+\s*$|key intuition\s*:)", re.I | re.M)
DEFINITION = re.compile(r"(.{12,90}?\b(?:is|are|means|refers to|requires|uses))\s+(.{25,230}\.)$")
MAX_PAGES_PER_FILE = 30
QUESTIONS_PER_FILE = 2


@dataclass(frozen=True, slots=True)
class ExamItem:
    title: str
    question: str
    answer: str
    page: str
    evidence: str


def clean_text(value):
    value = re.sub(r"(?<=[\w=])([-−])\s*\n\s*(?=\w)", r"\1", value)
    return "\n".join(line.strip() for line in value.strip().splitlines()).strip()


def worked_items(page, text):
    headings = list(EXERCISE.finditer(text))
    for index, heading in enumerate(headings):
        end = headings[index + 1].start() if index + 1 < len(headings) else len(text)
        body = text[heading.end():end]
        problem = QUESTION.search(body)
        solution = ANSWER.search(body, problem.end() if problem else 0)
        if not solution:
            continue
        question = clean_text(body[problem.end() if problem else 0:solution.start()])
        solution_text = END_ANSWER.split(body[solution.end():], maxsplit=1)[0]
        answer = clean_text(solution_text)
        if 12 <= len(question) <= 1100 and 4 <= len(answer) <= 1550:
            evidence = " ".join(solution_text.split())[:190].rsplit(" ", 1)[0]
            if not evidence:
                evidence = " ".join(solution_text.split())
            yield ExamItem(heading[1].strip(), question, answer, page, evidence)


def definition_items(page, text):
    text = " ".join(text.split())
    for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z])", text):
        match = DEFINITION.fullmatch(sentence)
        if match and not re.search(r"https?://|\b(?:page|chapter|figure|table)\s+\d+", sentence, re.I):
            yield ExamItem("Complete the statement", match[1] + " ______.", match[2], page, sentence[:300])


def assemble_exam(files, stop):
    questions, sources = [], []
    for filename, raw in files:
        workouts, definitions, readable = [], [], 0
        try:
            for page, body in pdf_parts(raw, layout=False, max_pages=MAX_PAGES_PER_FILE, ocr=False):
                if stop.is_set():
                    raise Interrupted("Request was stopped")
                if not body.strip():
                    continue
                readable += 1
                workouts.extend(worked_items(page, body))
                definitions.extend(definition_items(page, body))
        except (InputError, OSError, ValueError, PyPdfError):
            workouts, definitions = [], []
        candidates = workouts or definitions
        # Spread questions across the file rather than copying the first page.
        count = min(QUESTIONS_PER_FILE, len(candidates))
        chosen = [candidates[len(candidates) * (i + 1) // (count + 1)] for i in range(count)]
        sources.append({"name":filename,"readable_pages":readable,"questions":count,
                        "basis":"worked_exercises" if workouts else "definition_completion" if count else "unavailable"})
        questions.extend((filename, item) for item in chosen)
    return questions, sources
