"""Read and render pages from explicitly selected local PDFs."""
from __future__ import annotations

import io
import os
import re
import subprocess
import tempfile
from difflib import SequenceMatcher
from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from .extract import MAX_FILE, InputError, ocr_file, pdf_parts, sha
from .music import words

NUMBERS = {word: index for index, word in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split())}
NUMBERS.update({word: 10 * index for index, word in enumerate(
    "twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)})
ORDINALS = {word: index for index, word in enumerate(
    "first second third fourth fifth sixth seventh eighth ninth tenth".split(), 1)}
NUMBER = r"(?:\d{1,4}|(?:" + "|".join(NUMBERS) + r")(?:[- ](?:one|two|three|four|five|six|seven|eight|nine))?)"
SECTION_NUMBER = r"\d{1,4}(?:\.\d{1,4}){1,5}"
SECTION_REFERENCE = re.compile(
    rf"\b(?:sub)?(?:section|(?:s[a-z]ection|sectoin))\s+({SECTION_NUMBER})(?![\d.]\d|\w)", re.I
)
NUMBERED_HEADING = re.compile(rf"(?m)^[ \t]*({SECTION_NUMBER}|\d{{1,4}})[ \t]+([A-Z][^\n]{{0,180}})$")
PRINTED_DIVISION = re.compile(r"(?:INTRODUCTION|CONCLUSION|PROLOGUE|EPILOGUE|"
                              r"(?:CHAPTER|PART|BOOK)\s+(?:[A-Z]+|\d{1,3}))")


def printed_divisions(passages):
    """Recover major PDF divisions and prefer body headings to the contents list."""
    found = {}
    for page, part in enumerate(passages):
        lines = [line.strip() for line in part.text.splitlines() if line.strip()]
        for index, line in enumerate(lines):
            if not PRINTED_DIVISION.fullmatch(line):
                continue
            end = index + 1
            while end < min(len(lines), index + 4) and lines[end].isupper() and not PRINTED_DIVISION.fullmatch(lines[end]):
                end += 1
            body = " ".join(lines[end:end + 4])
            in_body = bool(re.match(r"\d{1,4}\.\s+\D", body) or
                           any(len(row.split()) >= 13 and row.endswith((".", "?", "!")) for row in lines[end:end + 3]))
            headline = "\n".join(lines[index:end])
            opening = re.sub(r"^\d{1,4}\.\s+", "", body)
            sentence = next((match[0] for match in re.finditer(r"[^.!?]+[.!?](?=\s|$)", opening)
                             if 45 <= len(match[0].strip()) <= 205), "").strip() if in_body else ""
            candidate = (in_body, page, index, part, headline, sentence)
            if line not in found or candidate[:3] > found[line][:3]:
                found[line] = candidate
    if sum(bool(item[0]) for item in found.values()) < 3:
        return []
    return [(part, heading, sentence) for _, _, _, part, heading, sentence
            in sorted(found.values(), key=lambda item: (item[1], item[2]))]


def numbered_sections(raw, target):
    """Read explicit headings and preserve exact dotted labels and physical page numbers."""
    headings = {}
    passages = []
    active = False
    matches = 0
    for locator, body in pdf_parts(raw, layout=False, ocr=False):
        offset = 0
        fragments = []
        for match in NUMBERED_HEADING.finditer(body):
            label, title = match.groups()
            if re.search(r"(?:\.{2,}|·{2,}|\s{4,})\s*\d+\s*$", title) or title.rstrip().endswith("."):
                continue
            if active:
                fragments.append(body[offset:match.start()])
            headings.setdefault(label, title.strip())
            if label == target:
                matches += 1
            active = label == target or (active and label.startswith(target + "."))
            offset = match.start()
        if active:
            fragments.append(body[offset:])
        passage = "".join(fragments).strip()
        if passage:
            passages.append((locator, passage))
    return headings, passages, matches


def number(value):
    if value is None:
        return None
    return int(value) if value.isdecimal() else sum(NUMBERS[part] for part in re.split(r"[- ]", value))


def command(question):
    text = question.strip().rstrip(".!?")
    lower = text.casefold()
    if lower in {"list my pdfs", "list pdfs", "show my pdfs", "what pdfs do i have"}:
        return "list", "", None, None
    if lower in {"close pdf", "close the pdf", "close the document"}:
        return "close", "", None, None
    if lower in {"turn the page", "flip the page"}:
        return "navigate", "", 1, None
    if match := re.fullmatch(r"(?:(?:go to|turn to|flip to|show) (?:the )?)?(next|previous) page", lower):
        return "navigate", "", 1 if match[1] == "next" else -1, None
    ordinal = "|".join(ORDINALS)
    if match := re.fullmatch(rf"read (?:me )?(?:the )?(?:({ordinal}) sentence (?:of|in|from) )?"
                             rf"(?:paragraph|section|number)\s+({NUMBER})", lower):
        return "paragraph", "", number(match[2]), -ORDINALS[match[1]] if match[1] else None
    if match := re.fullmatch(r"(?:check|search|look in) (?:my |the )?downloads(?: folder)? for (?:the |a )?pdf (?:of |named |called )?(.+)", text, re.I):
        return "locate_download", match[1].strip("'\"“”"), 1, None
    for grammar, page_first in (
        (rf"read (?:me )?(?:the )?page ({NUMBER})[, ]+\s*(?:the )?({ordinal}) sentence(?: (?:of|in|from) (.+))?", True),
        (rf"read (?:me )?(?:the )?({ordinal}) sentence(?: (?:of|on|from) page ({NUMBER}))?(?: (?:of|in|from) (.+))?", False),
    ):
        if match := re.fullmatch(grammar, lower):
            page, sentence = (match[1], match[2]) if page_first else (match[2], match[1])
            return "read", match[3] or "", number(page), -ORDINALS[sentence]
    if match := re.fullmatch(rf"(?:(go to|turn to|flip to|show|open|read) (?:the )?)?page ({NUMBER})(?: (?:of|in|from) (.+))?", lower):
        return "read" if match[1] == "read" else "page", match[3] or "", number(match[2]), None
    if lower in {"read this page", "read the page", "read the current page", "read this page aloud"}:
        return "read", "", None, None
    if match := re.fullmatch(r"read (?:me )?sentence ([1-9]\d?)(?: (?:of|on) page (\d{1,4}))?", lower):
        return "read", "", int(match[2]) if match[2] else None, -int(match[1])
    if match := re.fullmatch(r"read (?:me )?the first(?: (\d{1,2}|one|two|three|four|five))? sentences?(?: (?:of|on) page (\d{1,4}))?", lower):
        names = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}
        count = names.get(match[1], int(match[1]) if match[1] and match[1].isdigit() else 1)
        return "read", "", int(match[2]) if match[2] else None, min(10, count)
    if match := re.fullmatch(r"(?:please )?open (?:the (?:local )?pdf (?:named |called )?)?(.{1,200})", text, re.I):
        name = re.sub(r"\s+(?:from|in) (?:my|the) (?:pi|pi5|local files|downloads|documents)$", "", match[1], flags=re.I)
        if not re.search(r"https?://|\bwebsite\b", name, re.I):
            explicit = name.casefold().endswith(".pdf") or "pdf " in lower
            return "open" if explicit else "maybe_open", name.strip("'\"“”"), 1, None
    return None


@dataclass(frozen=True)
class PDFPage:
    path: Path
    title: str
    number: int
    count: int
    digest: str
    text: str
    first_entry: str = ""
    web_url: str = ""


def read_sentences(page, count):
    text = re.sub(r"[\ue000-\uf8ff]\s*\d+\s*[\ue000-\uf8ff]", " ", page.text)
    text = re.sub(r"[\ue000-\uf8ff]", "", text)
    text = " ".join(text.split())
    if count is None:
        return text
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z\u00c0-\u024f“\"¿])", text)
    if page.number > 1 and sentences and re.match(r"^[a-zà-öø-ÿ]", sentences[0]):
        sentences.pop(0)
    sentences = [sentence for sentence in sentences if sentence.rstrip('”\"').endswith((".", "!", "?"))]
    if count < 0:
        index = -count - 1
        return sentences[index] if index < len(sentences) else ""
    return " ".join(sentences[:count])


class LocalPDFs:
    def __init__(self, roots, uploads):
        self.roots = tuple(dict.fromkeys(Path(root).expanduser().resolve() for root in roots))
        self.uploads = uploads.resolve()

    def files(self):
        results = []
        inspected = 0
        for root in self.roots:
            for folder, subfolders, names in os.walk(root, followlinks=False):
                subfolders[:] = sorted(name for name in subfolders if not name.startswith(".")
                                       and not (Path(folder) / name).is_symlink())
                for name in sorted(names):
                    inspected += 1
                    if inspected > 10_000:
                        return results
                    path = Path(folder) / name
                    if not name.startswith(".") and path.suffix.casefold() == ".pdf" and not path.is_symlink() and path.is_file():
                        results.append((path, path.stem))
        return results

    def match(self, title, allowed=(), *, folder=None):
        wanted = words(re.sub(r"\.pdf$", "", title, flags=re.I))
        entries = [entry for entry in [*allowed, *self.files()] if folder is None or entry[0].is_relative_to(folder)]
        exact = [entry for entry in entries if words(entry[1]) == wanted]
        if exact:
            return exact
        return [entry for entry in entries if wanted and f" {wanted} " in f" {words(entry[1])} "]

    def similar(self, title, allowed=(), *, folder=None):
        terms = words(re.sub(r"\.pdf$", "", title, flags=re.I)).split()
        if len(terms) < 2:
            return []
        wanted = " ".join(terms)
        matches = []
        for entry in [*allowed, *self.files()]:
            if folder is not None and not entry[0].is_relative_to(folder):
                continue
            names = words(entry[1]).split()
            if not set(terms).intersection(names):
                continue
            score = max((SequenceMatcher(None, wanted, " ".join(names[i:i+len(terms)])).ratio()
                         for i in range(len(names))), default=0)
            if score >= .82:
                matches.append((score, entry))
        matches.sort(key=lambda item: -item[0])
        return [entry for score, entry in matches if score >= matches[0][0] - .03] if matches else []

    def locate(self, title, allowed=(), *, folder=None):
        short = re.sub(r"^(?:encyclical letter|encyclical|letter|pdf)\s+", "", title, flags=re.I)
        exact = self.match(title, allowed, folder=folder) or self.match(short, allowed, folder=folder)
        if exact:
            return exact
        compact = words(short).replace(" ", "")
        if len(compact) >= 7 and " " not in words(short):
            joined = []
            for entry in [*allowed, *self.files()]:
                if folder is not None and not entry[0].is_relative_to(folder):
                    continue
                names = words(entry[1]).split()
                if any("".join(names[start:start+count]) == compact
                       for start in range(len(names)) for count in (2, 3)):
                    joined.append(entry)
            if joined:
                return joined
        return self.similar(short, allowed, folder=folder)

    def paragraph(self, active, label):
        raw = self.file(active)
        pdf = PdfReader(io.BytesIO(raw))
        marker = re.compile(r"^\s*(\d{1,4})[.．]\s+(?=[A-Z\u00c0-\u024f“\"])", re.M)
        found = []
        for position, page in enumerate(pdf.pages[:750], 1):
            lines = page.extract_text() or ""
            lines = re.sub(r"(?m)^(?:https?://\S+\s+\d+/\d+|\d{1,2}/\d{1,2}/\d{2,4},\s*\d{1,2}:\d{2}[^\n]*)\s*$", "", lines)
            markers = list(marker.finditer(lines))
            for offset, entry in enumerate(markers):
                if int(entry[1]) != label:
                    continue
                following = markers[offset + 1] if offset + 1 < len(markers) else None
                excerpt = lines[entry.end():following.start() if following else len(lines)].strip()
                if excerpt:
                    found.append((bool(following and int(following[1]) == label + 1), position, excerpt))
            if position == active.number and any(successor and page_no == position for successor, page_no, _ in found):
                break
        if not found:
            raise InputError(f"I couldn’t find numbered paragraph {label} in the open PDF.")
        rank = sorted(found, key=lambda item: (not item[0], abs(item[1] - active.number)))
        if len(rank) > 1 and (rank[0][0], abs(rank[0][1] - active.number)) == (rank[1][0], abs(rank[1][1] - active.number)):
            raise InputError(f"More than one passage has number {label}. Open the page you want first.")
        _, position, excerpt = rank[0]
        return PDFPage(active.path, active.title, position, active.count, active.digest, excerpt, web_url=active.web_url)

    def _raw(self, path):
        uploaded = path.name == "input" and path.parent.parent == self.uploads
        if not uploaded and not any(path.is_relative_to(root) for root in self.roots):
            raise InputError("The PDF is outside the configured local folders.")
        if not path.is_file() or path.is_symlink() or path.resolve() != path:
            raise InputError("The selected PDF is no longer available.")
        with path.open("rb") as source:
            raw = source.read(MAX_FILE + 1)
        if len(raw) > MAX_FILE:
            raise InputError("This PDF exceeds the local reading limit.")
        return raw

    def page(self, path, title, number):
        raw = self._raw(path)
        try:
            pdf = PdfReader(io.BytesIO(raw))
            if pdf.is_encrypted:
                raise InputError("This PDF is encrypted.")
            count = len(pdf.pages)
            if not 1 <= number <= count:
                raise InputError(f"This PDF has {count} pages. Choose a page from 1 to {count}.")
            content = pdf.pages[number - 1].extract_text() or ""
        except PdfReadError as exc:
            raise InputError("This file could not be opened as a PDF.") from exc
        digest = sha(raw)
        if not content.strip():
            with tempfile.TemporaryDirectory(prefix="voicepi-pdf-read-") as directory:
                image = self._render(raw, number, Path(directory))
                content = ocr_file(image)
        lines = [line.strip() for line in content.splitlines() if line.strip()]
        lines = [line for line in lines if not re.match(r"^(?:https?://\S+\s+\d+/\d+$|\d{1,2}/\d{1,2}/\d{2,4},\s*\d{1,2}:\d{2}\s+)", line)]
        dense_prose = sum(len(line.split()) > 17 or (line.endswith((".", "!", "?")) and not line.isupper()) for line in lines)
        outline = len(lines) >= 9 and dense_prose <= len(lines) // 10
        body = [re.sub(r"^\d{1,3}\.\s+(?=[A-Z\u00c0-\u024f])", "", line) for line in lines]
        first = next((line for line in lines if not line.isupper()), lines[0] if lines else "") if outline else ""
        links = re.findall(r"https://[^\s<>]+", content)
        web_url = next((link.rstrip(".,;)]}") for link in links if not link.endswith(".pdf")), "")
        return PDFPage(path, title, number, count, digest, " ".join(body), first, web_url)

    @staticmethod
    def _render(raw, page, folder):
        source = folder / "source.pdf"
        target = folder / "page"
        source.write_bytes(raw)
        try:
            subprocess.run(["pdftoppm", "-f", str(page), "-l", str(page), "-singlefile",
                            "-scale-to", "1450", "-png", str(source), str(target)],
                           capture_output=True, timeout=10, check=True)
        except (OSError, subprocess.SubprocessError) as exc:
            raise InputError("The PDF page preview could not be rendered.") from exc
        return target.with_suffix(".png")

    def image(self, page):
        with tempfile.TemporaryDirectory(prefix="voicepi-pdf-view-") as directory:
            return self._render(self.file(page), page.number, Path(directory)).read_bytes()

    def file(self, page):
        raw = self._raw(page.path)
        if sha(raw) != page.digest:
            raise InputError("The PDF changed. Open it again to see the current page.")
        return raw
