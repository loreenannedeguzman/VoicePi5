"""Extract source images without executing document content."""
from __future__ import annotations

import base64
import io
import re
import shutil
import subprocess
import tempfile
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePosixPath
from threading import BoundedSemaphore

from PIL import Image

from .archive import MAX_FULL_ARCHIVE, MAX_FULL_EXPANDED
from .extract import IMAGES, InputError, archive_members, checked_read, ocr_file, open_raster, source_extension
from .extract import MAX_FILE

RASTER_SLOT = BoundedSemaphore(1)
IMAGE_BYTES = 2_400_000
IMAGE_EDGE = 2304


def source_bytes(stored: Path, uploaded_name: str, source: str):
    if source == uploaded_name:
        raw = checked_read(stored)
        return raw, source_extension(source, raw)
    prefix = uploaded_name + "/"
    if not uploaded_name.lower().endswith(".zip") or not source.startswith(prefix):
        raise InputError("Source is outside the selected upload")
    member = source[len(prefix):]
    with zipfile.ZipFile(stored) as archive:
        by_name = {entry.filename: entry for entry in archive_members(
            archive, max_member=MAX_FULL_ARCHIVE, max_expanded=MAX_FULL_EXPANDED)}
        if member not in by_name:
            raise InputError("Source does not occur in the recorded archive")
        if by_name[member].file_size > MAX_FILE:
            raise InputError("This archive member exceeds the direct inspection limit")
        raw = archive.read(by_name[member])
        return raw, source_extension(member, raw)


def as_image(raw: bytes) -> str:
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        mime = "image/png"
    elif raw.startswith(b"\xff\xd8\xff"):
        mime = "image/jpeg"
    elif raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        mime = "image/webp"
    else:
        raise InputError("Visual inspection expects PNG, JPEG, or WebP")
    if len(raw) > IMAGE_BYTES:
        raise InputError("Image exceeds the visual inspection size limit")
    return f"data:{mime};base64," + base64.b64encode(raw).decode("ascii")


def _preview(image):
    image.thumbnail((IMAGE_EDGE, IMAGE_EDGE))
    rgb = Image.new("RGB", image.size, "white")
    with image.convert("RGBA") as rgba:
        rgb.paste(rgba, mask=rgba.getchannel("A"))
    with io.BytesIO() as buffer:
        rgb.save(buffer, format="JPEG", quality=88)
        return as_image(buffer.getvalue())


def raster_images(raw):
    # A large, highly compressed export can require hundreds of MB during decode.
    if not RASTER_SLOT.acquire(timeout=12):
        raise InputError("Image inspection is busy. Try again shortly.")
    try:
        with open_raster(raw) as image:
            width, height = image.size
            if len(raw) <= IMAGE_BYTES and max(image.size) <= IMAGE_EDGE and image.format != "TIFF":
                return [as_image(raw)]
            factor = max(1, max(image.size) // (IMAGE_EDGE * 2))
            # Reduce once before making overlapping detail views. PNG still requires a full decode.
            with image.reduce(factor) as reduced:
                width, height = reduced.size
                with reduced.copy() as overview:
                    previews = [_preview(overview)]
                if max(width, height) > IMAGE_EDGE:
                    if width >= height:
                        boxes = [(0, 0, width * 3 // 5, height), (width * 2 // 5, 0, width, height)]
                    else:
                        boxes = [(0, 0, width, height * 3 // 5), (0, height * 2 // 5, width, height)]
                    for box in boxes:
                        with reduced.crop(box) as tile:
                            previews.append(_preview(tile))
                return previews
    except (OSError, ValueError) as exc:
        if isinstance(exc, InputError):
            raise
        raise InputError("Image pixels could not be decoded") from exc
    finally:
        RASTER_SLOT.release()


def raster_labels(raw):
    """Read tiled text when a diagram's image inspection is temporarily unavailable."""
    if not shutil.which("tesseract") or not RASTER_SLOT.acquire(timeout=12):
        return []
    try:
        with tempfile.TemporaryDirectory(prefix="voicepi-raster-labels-") as directory:
            paths = []
            with open_raster(raw) as image:
                width, height = image.size
                columns, rows = (4, 2) if width >= height * 2 else (2, 3)
                for y in range(rows):
                    for x in range(columns):
                        left, top = x * width // columns, y * height // rows
                        right = min(width, (x + 1) * width // columns + width // (columns * 14))
                        bottom = min(height, (y + 1) * height // rows + height // (rows * 14))
                        with image.crop((left, top, right, bottom)) as crop:
                            crop.thumbnail((3300, 3300))
                            with crop.convert("RGBA") as layer:
                                page = Image.new("RGB", layer.size, "white")
                                page.paste(layer, mask=layer.getchannel("A"))
                                path = Path(directory) / f"region-{y + 1}-{x + 1}.jpg"
                                page.save(path, quality=90)
                                page.close()
                                paths.append(path)
            with ThreadPoolExecutor(max_workers=3) as pool:
                labels = list(pool.map(lambda path: ocr_file(path, timeout=9, sparse=True), paths))
            return [(path.stem, body) for path, body in zip(paths, labels, strict=True) if len(body.split()) >= 3]
    except (OSError, ValueError):
        return []
    finally:
        RASTER_SLOT.release()


def images(raw: bytes, extension: str, page: int):
    if extension in IMAGES:
        return raster_images(raw)
    if extension == ".pdf":
        binary = shutil.which("pdftoppm")
        if not binary:
            raise InputError("PDF rendering is unavailable on this host")
        with tempfile.TemporaryDirectory(prefix="voicepi-visual-") as directory:
            folder = Path(directory)
            source = folder / "source.pdf"
            source.write_bytes(raw)
            try:
                subprocess.run([binary, "-jpeg", "-f", str(page), "-l", str(page), "-scale-to", "1700",
                                "-singlefile", str(source), str(folder / "page")],
                               timeout=12, check=True, capture_output=True)
            except subprocess.SubprocessError as exc:
                raise InputError("Selected PDF page could not be rendered") from exc
            return [as_image(checked_read(folder / "page.jpg", 2_400_000))]
    if extension in {".pptx", ".docx"}:
        root = "ppt" if extension == ".pptx" else "word"
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            names = {item.filename for item in archive_members(archive)}
            targets = []
            if extension == ".pptx":
                rels = f"ppt/slides/_rels/slide{page}.xml.rels"
                if rels in names:
                    targets = ["ppt/media/" + match.decode() for match in re.findall(
                        rb'Target="\.\./media/([A-Za-z0-9_.-]+)"', archive.read(rels))]
            else:
                targets = sorted(name for name in names if name.startswith("word/media/"))
                targets = targets[page - 1:page]
            usable = [name for name in targets if name in names and
                      PurePosixPath(name).suffix.lower() in {".png", ".jpeg", ".jpg", ".webp"}]
            if usable:
                return [as_image(archive.read(name)) for name in usable[:3]]
    raise InputError("No supported image was found at the selected source position")
