"""Export the questions and worked answers from an assembled mock exam."""
from dataclasses import dataclass
from io import BytesIO
from math import ceil, floor
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

from .extract import InputError, normalized
from .hermes import Interrupted
from .mock_exam import ANSWER, END_ANSWER, EXERCISE, QUESTION, ExamItem


EXAM = r"(?:mock|practice|sample)\s+(?:exam(?:ination)?|test|quiz)"
KEY = r"answer\s+key"
TARGET = rf"(?:{EXAM}|{KEY})"
TARGET_LIST = rf"{TARGET}(?:\s+(?:and|&)\s+(?:the\s+)?{TARGET})?"
PDF_EXPORT = re.compile(
    rf"\bpdfs?\s+(?:of|for|from|based\s+on)\s+(?:the\s+)?(?P<after>{TARGET_LIST})\b"
    rf"|\b(?P<before>{TARGET_LIST})\s+(?:(?:as|to|in)\s+(?:an?\s+)?(?:separate\s+)?)?pdfs?\b",
    re.I,
)
CREATE_EXAM = re.compile(rf"\b(?:assemble|build|create|generate|make|prepare)\s+(?:(?:a|the)\s+)?{EXAM}\b", re.I)
PDF_NAMES = {"exam": "Mock exam.pdf", "key": "Answer key.pdf"}


@dataclass(frozen=True, slots=True)
class Exam:
    subject: str
    questions: tuple[tuple[str, ExamItem], ...]
    assets: tuple[tuple[Path, dict], ...]
    pdfs: tuple[tuple[Path, dict], ...] = ()


def export_targets(question):
    if not re.search(r"\b(?:export|save|generate|create|make|download|give|find|where|show|open|link)\b", question, re.I):
        return ()
    matched = " ".join(match["after"] or match["before"] for match in PDF_EXPORT.finditer(question))
    return tuple(kind for kind, pattern in (("exam", EXAM), ("key", KEY))
                 if re.search(rf"\b{pattern}\b", matched, re.I))


def exercise_crops(path, number, title):
    if not shutil.which("pdftotext") or not shutil.which("pdftoppm"):
        return {}
    page_args = ["-f", number, "-l", number]
    try:
        raw = subprocess.check_output(
            ["pdftotext", *page_args, "-bbox-layout", str(path), "-"],
            stderr=subprocess.DEVNULL, timeout=8,
        )
        page = ET.fromstring(raw).find(".//{*}page")
        if page is None:
            return {}
        lines = sorted(
            (float(line.attrib["yMin"]), float(line.attrib["yMax"]),
             " ".join(word.text or "" for word in line))
            for line in page.iterfind(".//{*}line")
        )
        heading = next(i for i, (_, _, line) in enumerate(lines)
                       if (match := EXERCISE.match(line + "\n"))
                       and normalized(match[1]) == normalized(title))
        body = []
        for entry in lines[heading + 1:]:
            if EXERCISE.match(entry[2] + "\n"):
                break
            body.append(entry)
        problem = next(i for i, entry in enumerate(body) if QUESTION.match(entry[2]))
        solution = next(i for i in range(problem + 1, len(body)) if ANSWER.match(body[i][2]))
        end = next((i for i in range(solution + 1, len(body)) if END_ANSWER.match(body[i][2])), len(body))
        if end <= solution + 1:
            return {}
        width = float(page.attrib["width"])
        if not 100 <= width <= 1200:
            return {}
        crops = {}
        for kind, top, bottom in (
            ("exam", body[problem][0] - 2, body[solution][0] - 3),
            ("key", body[solution][0] - 1, body[end - 1][1] + 2),
        ):
            if not 0 <= top < bottom <= min(float(page.attrib["height"]), 1600):
                continue
            scale = 190 / 72
            y = floor(top * scale)
            image = subprocess.check_output(
                ["pdftoppm", *page_args, "-r", "190", "-singlefile", "-png", "-x", "0", "-y", str(y),
                 "-W", str(ceil(width * scale)), "-H", str(ceil(bottom * scale) - y), str(path)],
                stderr=subprocess.DEVNULL, timeout=12,
            )
            if image.startswith(b"\x89PNG\r\n\x1a\n"):
                crops[kind] = image
        return crops
    except (OSError, subprocess.SubprocessError, ET.ParseError, ValueError, KeyError, StopIteration):
        return {}


def render_exam(exam, files, targets, stop):
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer

    font_path = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    font = "Helvetica"
    if font_path.is_file():
        font = "VoicePiDejaVu"
        if font not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(font, str(font_path)))
    title_style = ParagraphStyle("Title", fontName="Helvetica-Bold", fontSize=23, leading=28, spaceAfter=9)
    body_style = ParagraphStyle("Body", fontName=font, fontSize=10.5, leading=15)
    caption_style = ParagraphStyle("Source", fontName=font, fontSize=9, leading=13, textColor="#52616c")
    heading_style = ParagraphStyle("Heading", fontName="Helvetica-Bold", fontSize=11, leading=15, spaceAfter=3)
    margin = 42
    content_width = A4[0] - 2 * margin - 12
    titles = {"exam": "Mock exam", "key": "Answer key"}
    story = {kind: [Paragraph(titles[kind], title_style), Paragraph(escape(exam.subject), body_style),
                    Spacer(1, 18)] for kind in targets}
    images = dict.fromkeys(targets, 0)

    with TemporaryDirectory(prefix="voicepi-exam-") as root:
        paths = {}
        for index, (name, raw) in enumerate(files.items()):
            paths[name] = Path(root) / f"{index}.pdf"
            paths[name].write_bytes(raw)
        for index, (name, item) in enumerate(exam.questions, 1):
            if stop.is_set():
                raise Interrupted("Request was stopped")
            page = re.fullmatch(r"page ([1-9][0-9]*)", item.page)
            crops = exercise_crops(paths[name], page[1], item.title) if page else {}
            for kind in targets:
                section = [Paragraph(f"{index}. {'Question' if kind == 'exam' else 'Answer'}", heading_style)]
                if kind in crops:
                    image = Image(BytesIO(crops[kind]))
                    image.drawWidth = content_width
                    image.drawHeight = content_width * image.imageHeight / image.imageWidth
                    if image.drawHeight <= 400:
                        section.append(image)
                        images[kind] += 1
                if len(section) == 1:
                    value = item.question if kind == "exam" else item.answer
                    section.append(Paragraph(escape(value).replace("\n", "<br/>"), body_style))
                if kind == "key":
                    section.append(Paragraph(escape(f"{name} · {item.page}"), caption_style))
                story[kind].extend([KeepTogether(section), Spacer(1, 14)])

    def footer(canvas, doc):
        canvas.setFont("Helvetica", 9)
        canvas.setFillColor("#52616c")
        canvas.drawRightString(A4[0] - margin, 25, str(doc.page))

    outputs = []
    for kind in targets:
        if stop.is_set():
            raise Interrupted("Request was stopped")
        buffer = BytesIO()
        document = SimpleDocTemplate(buffer, pagesize=A4, title=titles[kind], author="VoicePi",
                                     leftMargin=margin, rightMargin=margin, topMargin=margin, bottomMargin=margin)
        document.build(story[kind], onFirstPage=footer, onLaterPages=footer)
        data = buffer.getvalue()
        if not data.startswith(b"%PDF-"):
            raise InputError("The PDF export could not be verified.")
        outputs.append((titles[kind] + ".pdf", data))
    return outputs, images
