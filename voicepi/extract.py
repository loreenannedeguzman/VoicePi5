from __future__ import annotations

import csv
import hashlib
import io
import re
import shutil
import subprocess
import tempfile
import unicodedata
import warnings
import zipfile
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree as ET

from PIL import Image, UnidentifiedImageError

MAX_FILE = 48 * 1024 * 1024
MAX_EXPANDED = 256 * 1024 * 1024
MAX_FILES = 3000
MAX_TEXT = 2_000_000
MAX_GOLD_PAGES = 60
MERMAID = {".mmd", ".mermaid"}
TEXT = {".md", ".markdown", ".txt", ".rst", ".py", ".json", ".jsonl", ".yaml", ".yml", ".toml",
        ".js", ".ts", ".java", ".c", ".cpp", ".h", ".go", ".rs", ".sql", ".r", ".log"}
TEXT |= MERMAID
IMAGES = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp"}
MAX_IMAGE_PIXELS = 178_000_000
OFFICE = {".docx", ".xlsx", ".pptx", ".odt", ".ods", ".odp"}
LEGACY = {".doc", ".xls", ".ppt", ".rtf"}
SUPPORTED = TEXT | IMAGES | OFFICE | LEGACY | {".pdf", ".csv", ".tsv", ".html", ".htm"}


class InputError(ValueError):
    pass


def source_extension(name, raw):
    extension = PurePosixPath(name).suffix.lower()
    if extension:
        return extension
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if raw.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if raw.startswith((b"II*\x00", b"MM\x00*")):
        return ".tiff"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return ".webp"
    return ""


def open_raster(raw):
    # Check the header before any pixel decoding.
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            image = Image.open(io.BytesIO(raw), formats=("PNG", "JPEG", "WEBP", "TIFF"))
    except Image.DecompressionBombError as exc:
        raise InputError("Image dimensions exceed the inspection limit") from exc
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError) as exc:
        raise InputError("Image could not be decoded as PNG, JPEG, WebP, or TIFF") from exc
    if image.width * image.height > MAX_IMAGE_PIXELS:
        image.close()
        raise InputError("Image dimensions exceed the inspection limit")
    return image


@dataclass(frozen=True, slots=True)
class Passage:
    source: str
    locator: str
    text: str
    page_id: str = ""
    image: str = ""
    digest: str = ""
    kind: str = "document"


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def text(raw: bytes) -> str:
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", "replace")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeError:
        return raw.decode("cp1252", "replace")


def normalized(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def checked_read(path: Path, limit: int = MAX_FILE) -> bytes:
    if not path.is_file() or path.is_symlink():
        raise InputError("Expected a regular file")
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise InputError("File exceeds the intake size limit")
    return raw


class VisibleHTML(HTMLParser):
    hidden = {"script", "style", "noscript", "svg", "template", "head"}
    blocks = {"p", "section", "article", "div", "h1", "h2", "h3", "h4", "li",
              "tr", "br", "table", "ul", "ol", "header", "footer", "blockquote", "pre"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.suppressed: list[str] = []
        self.parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in self.hidden:
            self.suppressed.append(tag)
        if not self.suppressed and tag in self.blocks:
            self.parts.append("\n")
        if not self.suppressed and tag in {"td", "th"}:
            self.parts.append(" | ")
        if not self.suppressed and tag == "img":
            alternate = dict(attrs).get("alt", "")
            if alternate:
                self.parts.append(f" [Figure: {alternate}] ")

    def handle_endtag(self, tag):
        if self.suppressed and self.suppressed[-1] == tag:
            self.suppressed.pop()
        if not self.suppressed and tag in self.blocks:
            self.parts.append("\n")

    def handle_data(self, content):
        if not self.suppressed:
            self.parts.append(re.sub(r"[\t\r\n ]+", " ", content))


def visible_html(raw: bytes) -> str:
    parser = VisibleHTML()
    parser.feed(text(raw))
    parser.close()
    return "\n".join(line.strip() for line in "".join(parser.parts).splitlines() if line.strip())


def archive_members(archive: zipfile.ZipFile, *, include=None, max_member=MAX_FILE, max_expanded=MAX_EXPANDED) -> list[zipfile.ZipInfo]:
    seen: set[str] = set()
    files = []
    expanded = 0
    for member in archive.infolist():
        if len(seen) >= MAX_FILES:
            raise InputError("Archive contains too many entries")
        name = member.filename
        path = PurePosixPath(name)
        mode = (member.external_attr >> 16) & 0o170000
        if ("\\" in name or ":" in name or path.is_absolute() or ".." in path.parts
                or not path.parts or mode not in {0, 0o040000, 0o100000}
                or any(ord(char) < 32 for char in name)):
            raise InputError("Archive contains an unsafe path or special file")
        portable = str(path).casefold()
        if portable in seen:
            raise InputError("Archive contains duplicate portable names")
        seen.add(portable)
        if not member.is_dir() and (include is None or include(member)):
            expanded += member.file_size
            if expanded > max_expanded or member.file_size > max_member:
                raise InputError("Archive exceeds the expanded size limit")
            files.append(member)
    return files


def local_name(node: ET.Element) -> str:
    return node.tag.rsplit("}", 1)[-1]


def xml(archive: zipfile.ZipFile, name: str) -> ET.Element:
    raw = archive.read(name)
    if re.search(rb"<!\s*(?:DOCTYPE|ENTITY)", raw, flags=re.I) or b"\x00" in raw[:100]:
        raise InputError("Unsupported XML encoding or declaration")
    return ET.fromstring(raw)


def elements(node: ET.Element, name: str):
    return (element for element in node.iter() if local_name(element) == name)


def word_lines(node: ET.Element):
    for child in node:
        kind = local_name(child)
        if kind == "p":
            value = "".join(t.text or "" for t in elements(child, "t")).strip()
            if value:
                yield value
        elif kind == "tbl":
            for row in elements(child, "tr"):
                cells = [" ".join(word_lines(cell)) for cell in row if local_name(cell) == "tc"]
                if cells:
                    yield " | ".join(cells)
        else:
            yield from word_lines(child)


@dataclass(frozen=True, slots=True)
class ExcelCell:
    ref: str
    value: str
    formula: str | None
    kind: str


def excel_sheets(archive, names):
    book = xml(archive, "xl/workbook.xml")
    relations = xml(archive, "xl/_rels/workbook.xml.rels")
    targets = {child.get("Id"): child.get("Target", "") for child in relations
               if child.get("TargetMode") != "External"}
    shared = []
    if "xl/sharedStrings.xml" in names:
        shared = ["".join(t.text or "" for t in elements(item, "t"))
                  for item in elements(xml(archive, "xl/sharedStrings.xml"), "si")]
    for sheet in elements(book, "sheet"):
        relation = next((v for k, v in sheet.attrib.items() if k.endswith("}id")), "")
        target = targets.get(relation, "")
        name = target.lstrip("/") if target.startswith("/") else "xl/" + target
        if not name.startswith("xl/worksheets/") or name not in names:
            continue
        rows = []
        for i, row in enumerate(elements(xml(archive, name), "row"), 1):
            row_number = row.get("r", str(i))
            cells = []
            for cell in elements(row, "c"):
                ref = cell.get("r", row_number)
                formula = next(elements(cell, "f"), None)
                stored = next(elements(cell, "v"), None)
                value = (stored.text or "") if stored is not None else ""
                kind = cell.get("t", "")
                if kind == "s" and value.isdecimal():
                    position = int(value)
                    value = shared[position] if position < len(shared) else ""
                if kind == "inlineStr":
                    value = "".join(t.text or "" for t in elements(cell, "t"))
                if value or formula is not None:
                    cells.append(ExcelCell(ref, value, None if formula is None else formula.text or "", kind))
            if cells:
                rows.append((row_number, cells))
        yield sheet.get("name", "Sheet"), rows


def office_parts(raw: bytes, ext: str):
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        names = {member.filename for member in archive_members(archive)}
        if ext == ".docx":
            parts = ["word/document.xml"]
            parts.extend(sorted(n for n in names if re.fullmatch(r"word/(?:header\d+|footer\d+|footnotes|endnotes)\.xml", n)))
            for name in parts:
                yield from line_parts(
                    "\n".join(word_lines(xml(archive, name))), Path(name).stem
                )
        elif ext == ".pptx":
            slides = sorted(
                (int(match[1]), name) for name in names
                if (match := re.fullmatch(r"ppt/slides/slide(\d+)\.xml", name))
            )
            for number, name in slides:
                slide = xml(archive, name)
                body = [
                    " ".join(t.text or "" for t in elements(paragraph, "t"))
                    for paragraph in elements(slide, "p")
                ]
                notes = f"ppt/notesSlides/notesSlide{number}.xml"
                if notes in names:
                    body.extend(t.text or "" for t in elements(xml(archive, notes), "t"))
                yield f"slide {number}", "\n".join(value for value in body if value.strip())
        elif ext == ".xlsx":
            for sheet, sheet_rows in excel_sheets(archive, names):
                rows = []
                for row_number, cells in sheet_rows:
                    values = []
                    for cell in cells:
                        value = cell.value
                        if cell.formula is not None:
                            value = f"{value} [formula: ={cell.formula}]".strip()
                        values.append(f"{cell.ref}={value}")
                    rows.append((row_number, " | ".join(values)))
                for start in range(0, len(rows), 14):
                    group = rows[start:start + 14]
                    caption = f"{sheet} rows {group[0][0]}–{group[-1][0]}"
                    header = rows[0][1] + "\n" if start else ""
                    yield caption, header + "\n".join(value for _, value in group)
        else:
            root = xml(archive, "content.xml")
            if ext == ".ods":
                for table in elements(root, "table"):
                    name = next((v for k, v in table.attrib.items() if k.endswith("}name")), "Sheet")
                    rows = [" | ".join(" ".join("".join(p.itertext()) for p in elements(cell, "p"))
                                       for cell in row if local_name(cell) == "table-cell")
                            for row in elements(table, "table-row")]
                    yield from line_parts("\n".join(rows), name)
            elif ext == ".odp":
                for i, page in enumerate(elements(root, "page"), 1):
                    yield f"slide {i}", "\n".join("".join(p.itertext()) for p in elements(page, "p"))
            else:
                yield from line_parts("\n".join("".join(p.itertext()) for p in elements(root, "p")), "document")


def line_parts(content: str, label: str = ""):
    start = 0
    stop = 0
    parts = []
    size = 0
    for number, line in enumerate(content[:MAX_TEXT].splitlines(), 1):
        if not line.strip():
            continue
        if parts and (size >= 2900 or number - start >= 34):
            yield f"{label + ', ' if label else ''}lines {start}–{stop}", "\n".join(parts)
            parts, size = [], 0
        start = number if not parts else start
        line = line.strip()
        parts.append(line)
        size += len(line) + 1
        stop = number
    if parts:
        yield f"{label + ', ' if label else ''}lines {start}–{stop}", "\n".join(parts)


def table_parts(raw: bytes, ext: str):
    source = io.StringIO(text(raw), newline="")
    reader = csv.reader(source, delimiter="\t" if ext == ".tsv" else ",")
    field = next(reader, [])
    rows = []
    start = 2
    for i, row in enumerate(reader, 2):
        if not rows:
            start = i
        line = [f"{field[j] if j < len(field) and field[j] else f'column {j + 1}'}={value}"
                for j, value in enumerate(row)]
        rows.append(f"row {i}: " + " | ".join(line))
        if len(rows) >= 18 or sum(map(len, rows)) > 2800:
            yield f"rows {start}–{i}", "\n".join(rows)
            rows = []
    if rows:
        yield f"rows {start}–{start + len(rows) - 1}", "\n".join(rows)
    elif start == 2 and field and reader.line_num == 1:
        yield "header row 1", " | ".join(field)


def ocr_file(path: Path, timeout: float = 10, *, sparse: bool = False) -> str:
    binary = shutil.which("tesseract")
    if not binary:
        return ""
    try:
        result = subprocess.run(
            [binary, str(path), "stdout", "--psm", "11" if sparse else "3"], capture_output=True,
            timeout=timeout, check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return text(result.stdout).strip()


def readable_pdf_text(page, layout):
    plain = page.extract_text() or ""
    if not layout:
        return plain
    positioned = page.extract_text(extraction_mode="layout") or ""
    # Layout extraction can join whole lines when the PDF lacks explicit space glyphs.
    if len(plain.split()) > max(12, len(positioned.split()) * 1.35):
        return plain
    return positioned or plain


def pdf_parts(raw: bytes, *, layout=True, max_pages=None, ocr=True):
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(raw))
    if reader.is_encrypted:
        raise InputError("PDF is encrypted")
    if len(reader.pages) > 750:
        raise InputError("PDF exceeds the page limit")
    binary = shutil.which("pdftoppm")
    can_ocr = ocr and binary and shutil.which("tesseract")
    with tempfile.TemporaryDirectory(prefix="voicepi-pdf-") as directory:
        folder = Path(directory)
        input_pdf = folder / "input.pdf"
        remaining = 25
        for number, page in enumerate(reader.pages, 1):
            if max_pages is not None and number > max_pages:
                break
            body = readable_pdf_text(page, layout)
            if len(body.strip()) < 65 and can_ocr and remaining:
                remaining -= 1
                if not input_pdf.exists():
                    input_pdf.write_bytes(raw)
                target = folder / "ocr"
                try:
                    subprocess.run(
                        [binary, "-f", str(number), "-l", str(number), "-scale-to", "2200",
                         "-singlefile", "-png", str(input_pdf), str(target)],
                        check=True, capture_output=True, timeout=10,
                    )
                    extracted = ocr_file(target.with_suffix(".png"))
                    if len(extracted) > len(body.strip()):
                        body = extracted
                except (OSError, subprocess.SubprocessError):
                    pass
            yield f"page {number}", body


def legacy_parts(raw: bytes, ext: str):
    office = shutil.which("libreoffice") or shutil.which("soffice")
    if not office:
        raise InputError("LibreOffice is required for this legacy Office format")
    target = {".doc": "docx", ".rtf": "docx", ".ppt": "pptx", ".xls": "xlsx"}[ext]
    with tempfile.TemporaryDirectory(prefix="voicepi-office-") as directory:
        folder = Path(directory)
        original = folder / ("input" + ext)
        original.write_bytes(raw)
        subprocess.run(
            [office, f"-env:UserInstallation={(folder / 'profile').as_uri()}", "--headless",
             "--convert-to", target, "--outdir", str(folder), str(original)],
            check=True, capture_output=True, timeout=25,
        )
        yield from office_parts(checked_read(folder / ("input." + target)), "." + target)


def extract(source: str, raw: bytes, *, pdf_layout=True):
    ext = source_extension(source, raw)
    digest = sha(raw)
    kind = "document"
    if ext in LEGACY:
        parts = legacy_parts(raw, ext)
    elif ext in OFFICE:
        parts = office_parts(raw, ext)
    elif ext == ".pdf":
        parts = pdf_parts(raw, layout=pdf_layout)
    elif ext in {".csv", ".tsv"}:
        parts = table_parts(raw, ext)
    elif ext in {".html", ".htm"}:
        parts = line_parts(visible_html(raw))
    elif ext in IMAGES:
        with open_raster(raw) as image:
            ocr_ready = image.width * image.height <= 12_000_000
        body = ""
        if ocr_ready:
            with tempfile.TemporaryDirectory(prefix="voicepi-image-") as directory:
                path = Path(directory) / ("image" + ext)
                path.write_bytes(raw)
                body = ocr_file(path)
        if body:
            parts = [("image OCR", body)]
        else:
            kind = "visual"
            parts = [("original image", "An original image is available for direct inspection.")]
    elif ext in TEXT:
        parts = line_parts(text(raw))
        if ext in {".py", ".js", ".ts", ".java", ".c", ".cpp", ".go", ".rs", ".sql", ".r"}:
            kind = "code"
    else:
        raise InputError("Unsupported format")
    passages = []
    for locator, body in parts:
        if body.strip():
            passages.append(Passage(source, locator, body.strip()[:MAX_TEXT], digest=digest, kind=kind))
        elif ext == ".pdf":
            passages.append(Passage(source, locator, "This page needs direct image inspection.",
                                    digest=digest, kind="visual"))
    return passages
