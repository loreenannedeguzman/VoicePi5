from __future__ import annotations

import io
import json
import re
import sqlite3
import zipfile
from collections import defaultdict
from contextlib import closing
from pathlib import Path
from xml.etree import ElementTree as ET

from .extract import (IMAGES, MAX_FILE, MAX_FILES, SUPPORTED, InputError, Passage, archive_members,
                      checked_read, extract, normalized, ocr_file, sha, source_extension, text)
from .semantic import VECTOR, Embeddings, EmbeddingsUnavailable, similarity

COLLECTION = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,95}$")
STOP = frozenset(("a an and are as at be by did do does for from had has have how i in is it its "
                  "many me much of on or should show that the their them there these they this "
                  "those to use was were what when where which who whose why will with would you").split())
ALIASES = {
    "percentage": ("percent", "rate", "proportion"), "percent": ("percentage", "rate"),
    "revenue": ("sales", "turnover"), "sales": ("revenue",), "employees": ("staff", "workers"),
    "staff": ("employees",), "total": ("sum", "aggregate"), "difference": ("change", "delta"),
    "methodology": ("method", "procedure"), "average": ("mean",), "mean": ("average",),
    "headcount": ("employees", "staff"), "salary": ("pay", "compensation"),
}
FORMATS = {
    ".xlsx": "workbook spreadsheet excel xlsx cells sheet", ".ods": "workbook spreadsheet ods cells sheet",
    ".docx": "word document docx", ".pptx": "slides presentation powerpoint pptx",
    ".pdf": "pdf report pages", ".csv": "csv rows table", ".tsv": "tsv rows table",
}
EXPLICIT_FORMATS = {
    "workbook": {".xlsx", ".ods"}, "spreadsheet": {".xlsx", ".ods"},
    "xlsx": {".xlsx"}, "ods": {".ods"}, "pdf": {".pdf"},
    "docx": {".docx"}, "pptx": {".pptx"}, "powerpoint": {".pptx", ".odp"},
    "csv": {".csv"}, "tsv": {".tsv"},
}
EXTRACTION_ERRORS = (ValueError, OSError, RuntimeError, ImportError, KeyError, IndexError,
                     zipfile.BadZipFile, ET.ParseError)


def collection_name(value: object) -> str:
    if not isinstance(value, str) or not COLLECTION.fullmatch(value):
        raise InputError("Invalid collection identifier")
    return value


def tokens(value: str) -> list[str]:
    return re.findall(r"[^\W_]+", normalized(value), flags=re.UNICODE)


def bm25_identifier(question: str) -> str:
    specified = re.search(r"\b(?:sku|(?:store|branch|item|product) code)\s*[:#]?\s+"
                          r"([A-Za-z0-9]+(?:-[A-Za-z0-9]+){1,4})\b", question, re.I)
    if specified and any(char.isdigit() for char in specified[1]) and any(char.isalpha() for char in specified[1]):
        return specified[1]
    candidates = [value for value in re.findall(r"\b[A-Za-z0-9]+(?:-[A-Za-z0-9]+){1,4}\b", question)
                  if any(char.isdigit() for char in value) and any(char.isalpha() for char in value)]
    return next((value for value in candidates if any(char.isdigit() for char in value.split("-", 1)[1])),
                candidates[0] if candidates else "")


def chunks(value: str, size: int = 1600, overlap: int = 180):
    start = 0
    while start < len(value):
        stop = min(len(value), start + size)
        if stop < len(value):
            line = value.rfind("\n", start + size // 2, stop)
            space = value.rfind(" ", start + size // 2, stop)
            stop = line if line >= 0 else space if space >= 0 else stop
        chunk = value[start:stop].strip()
        if chunk:
            yield chunk
        if stop >= len(value):
            break
        start = stop - overlap


def collection_archive(name: str, raw: bytes):
    if len(raw) > MAX_FILE:
        raise InputError("Upload exceeds 48 MiB")
    passages = []
    issues = []
    if name.lower().endswith(".zip"):
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                members = archive_members(archive)
                for member in members:
                    source = f"{name}/{member.filename}"
                    if member.filename.startswith("__MACOSX/"):
                        continue
                    try:
                        with archive.open(member) as stream:
                            header = stream.read(12)
                            extension = source_extension(source, header)
                            if extension not in SUPPORTED:
                                issues.append({"source": source, "issue": "Unsupported format"})
                                continue
                            found = extract(source, header + stream.read())
                        passages.extend(found)
                        if not found:
                            issues.append({"source": source, "issue": "No readable content"})
                        elif extension not in IMAGES and any(passage.kind == "visual" for passage in found):
                            issues.append({"source": source, "issue": "Some content requires original image inspection"})
                    except Exception as exc:
                        issues.append({"source": source, "issue": f"Extraction failed ({type(exc).__name__})"})
        except zipfile.BadZipFile as exc:
            raise InputError("Upload is not a readable ZIP archive") from exc
    else:
        try:
            passages = extract(name, raw)
        except InputError:
            raise
        except EXTRACTION_ERRORS as exc:
            raise InputError(f"Could not extract {name} ({type(exc).__name__})") from exc
        if not passages:
            issues.append({"source": name, "issue": "No readable content"})
        elif source_extension(name, raw) not in IMAGES and any(passage.kind == "visual" for passage in passages):
            issues.append({"source": name, "issue": "Some content requires original image inspection"})
    return passages, issues


def benchmark_passages(directory: Path):
    grouped = defaultdict(dict)
    for path in directory.iterdir():
        suffix = path.suffix.lower()
        if suffix in {".md", ".png"} and path.is_file() and not path.is_symlink():
            grouped[path.stem][suffix] = path
        if len(grouped) > MAX_FILES:
            raise InputError("Benchmark collection exceeds the page limit")
    if not grouped:
        raise InputError("Benchmark directory contains no Markdown or PNG pages")
    for page_id, files in sorted(grouped.items()):
        raw = checked_read(files[".md"], 4 * 1024 * 1024) if ".md" in files else b""
        image = str(files[".png"]) if ".png" in files else ""
        content = text(raw).strip()
        if len(content) < 25 and image:
            content = ocr_file(Path(image)) or content
        yield Passage(page_id, page_id, content, page_id, image, sha(raw))


class Library:
    def __init__(self, path: Path, embeddings: Embeddings | None = None):
        self.path = path
        self.embeddings = embeddings
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS collections (
                    id TEXT PRIMARY KEY, scope TEXT NOT NULL, issues TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS passages (
                    id INTEGER PRIMARY KEY, collection TEXT NOT NULL, page TEXT NOT NULL,
                    source TEXT NOT NULL, locator TEXT NOT NULL, body TEXT NOT NULL,
                    image TEXT NOT NULL, digest TEXT NOT NULL, kind TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS by_page ON passages(collection, page);
                CREATE VIRTUAL TABLE IF NOT EXISTS fts USING fts5(
                    body, heading, collection, page UNINDEXED, passage UNINDEXED,
                    tokenize='porter unicode61 remove_diacritics 2'
                );
                CREATE VIRTUAL TABLE IF NOT EXISTS vocabulary USING fts5vocab(fts, 'row');
                CREATE TABLE IF NOT EXISTS vectors (
                    collection TEXT NOT NULL, passage INTEGER NOT NULL,
                    model TEXT NOT NULL, vector BLOB NOT NULL
                );
                CREATE INDEX IF NOT EXISTS vectors_by_collection ON vectors(collection, model);
            """)

    def connect(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        return db

    def replace(self, collection: str, passages, *, scope: str, issues=()):
        collection_name(collection)
        with closing(self.connect()) as db, db:
            db.execute("DELETE FROM fts WHERE collection = ?", (collection,))
            db.execute("DELETE FROM passages WHERE collection = ?", (collection,))
            db.execute("DELETE FROM vectors WHERE collection = ?", (collection,))
            count = 0
            pages = set()
            pending = []
            for passage in passages:
                count += 1
                page = passage.page_id or f"p{count}"
                pages.add(page)
                row = db.execute(
                    "INSERT INTO passages(collection,page,source,locator,body,image,digest,kind) VALUES(?,?,?,?,?,?,?,?)",
                    (collection, page, passage.source, passage.locator, passage.text, passage.image,
                     passage.digest, passage.kind),
                )
                extension = Path(passage.source).suffix.lower()
                heading = " ".join(re.split(r"[/_.-]+", passage.source)) + " " + passage.locator
                heading += " " + FORMATS.get(extension, "")
                db.executemany(
                    "INSERT INTO fts(body,heading,collection,page,passage) VALUES(?,?,?,?,?)",
                    ((chunk, heading, collection, page, row.lastrowid)
                     for chunk in (chunks(passage.text) if passage.text else [""])),
                )
                if self.embeddings and passage.text.strip() and len(pending) <= 3000:
                    body = passage.text
                    if len(body) > 1650:
                        middle = len(body) // 2
                        body = body[:780] + "\n" + body[middle - 200:middle + 200] + "\n" + body[-430:]
                    pending.append((row.lastrowid, f"{heading}\n{body}"))
            if not count:
                raise InputError("No readable sources were found")
            issues = list(issues)
            if len(pending) > 3000:
                issues.append({"source": collection, "issue": "Semantic index size limit. Keyword search is ready."})
            elif pending:
                vector_rows = []
                for start in range(0, len(pending), 5):
                    group = pending[start:start + 5]
                    try:
                        vectors = self.embeddings.documents([value for _, value in group])
                    except EmbeddingsUnavailable:
                        issues.append({
                            "source": collection,
                            "issue": f"Semantic indexing stopped after {len(vector_rows)} of {len(pending)} passages. "
                                     "Keyword search covers the full collection.",
                        })
                        break
                    vector_rows.extend((collection, key, self.embeddings.model, VECTOR.pack(*vector))
                                       for (key, _), vector in zip(group, vectors))
                db.executemany("INSERT INTO vectors VALUES(?,?,?,?)", vector_rows)
            db.execute("INSERT OR REPLACE INTO collections VALUES(?,?,?)",
                       (collection, scope, json.dumps(issues, ensure_ascii=False)))
        return len(pages)

    def collections(self, scope: str):
        with closing(self.connect()) as db:
            return [
                {"id": row["id"], "issues": json.loads(row["issues"])}
                for row in db.execute("SELECT * FROM collections WHERE scope=? ORDER BY id", (scope,))
            ]

    def remove(self, collection: str, scope: str):
        collection_name(collection)
        with closing(self.connect()) as db, db:
            removed = db.execute("DELETE FROM collections WHERE id=? AND scope=?", (collection, scope))
            if not removed.rowcount:
                return False
            db.execute("DELETE FROM fts WHERE collection=?", (collection,))
            db.execute("DELETE FROM passages WHERE collection=?", (collection,))
            db.execute("DELETE FROM vectors WHERE collection=?", (collection,))
        return True

    def require(self, collection: str, scope: str):
        collection_name(collection)
        with closing(self.connect()) as db:
            row = db.execute("SELECT issues FROM collections WHERE id=? AND scope=?", (collection, scope)).fetchone()
        if row is None:
            raise InputError("Collection is not available")
        return json.loads(row["issues"])

    def sources(self, collection: str):
        with closing(self.connect()) as db:
            return [
                dict(row) for row in db.execute(
                    "SELECT source, kind, COUNT(*) AS passages FROM passages "
                    "WHERE collection=? GROUP BY source,kind ORDER BY source LIMIT 250", (collection,)
                )
            ]

    def opening(self, collection: str, limit: int, sources=(), *, characters=3500):
        parameters = [characters, collection]
        query = ("SELECT page AS id, source, locator, substr(body, 1, ?) AS text, image, digest, kind "
                 "FROM passages WHERE collection=?")
        if sources:
            query += " AND source IN (" + ",".join("?" for _ in sources) + ")"
            parameters.extend(sources)
        with closing(self.connect()) as db:
            return [dict(row) for row in db.execute(query + " ORDER BY passages.id LIMIT ?", (*parameters, limit))]

    def semantic_count(self, collection: str):
        with closing(self.connect()) as db:
            return db.execute("SELECT COUNT(*) FROM vectors WHERE collection=?", (collection,)).fetchone()[0]

    @staticmethod
    def _match(db, collection, terms, limit, *, exact=()):
        if not terms:
            return []
        query = " OR ".join(f'"{term}"' for term in terms)
        if exact:
            query = f"({query}) AND \"{' '.join(exact)}\""
        return db.execute(
            "SELECT fts.page, fts.body AS chunk, passage, passages.source, bm25(fts, 1.0, 0.35, 0) AS rank "
            "FROM fts JOIN passages ON passages.id=fts.passage "
            "WHERE fts MATCH ? AND fts.collection=? ORDER BY rank LIMIT ?",
            (query, collection, limit),
        ).fetchall()

    def search(self, collection: str, question: str, limit: int = 10, alternatives=(), *, semantic=True):
        original = list(dict.fromkeys(t for t in tokens(question) if t not in STOP and len(t) < 80))[:28]
        if not original:
            original = list(dict.fromkeys(tokens(question)))[:12]
        expansions = [alias for token in original for alias in ALIASES.get(token, ())]
        expansions.extend(token for value in alternatives[:3] for token in tokens(value)
                          if token not in STOP and len(token) < 80)
        extra = list(dict.fromkeys(t for t in expansions if t not in original))[:28]
        requested_formats = set().union(*(EXPLICIT_FORMATS.get(term, set()) for term in original))
        if not original:
            return []
        with closing(self.connect()) as db:
            primary = self._match(db, collection, original, max(120, 18 * limit))
            secondary = self._match(db, collection, extra, max(40, 6 * limit))
            counts = {row["term"]: row["doc"] for row in db.execute(
                "SELECT term,doc FROM vocabulary WHERE term IN (" + ",".join("?" for _ in original) + ")",
                original,
            )}
            weights = {token: 1 / (1 + counts.get(token, 35)) ** .27 for token in original}
            total = sum(weights.values())
            scores: dict[str, float] = {}
            best = {}
            for ranked, multiplier in ((primary, 1.0), (secondary, .42)):
                for position, row in enumerate(ranked):
                    body = row["chunk"]
                    actual = set(tokens(body))
                    coverage = sum(weights[t] for t in actual & weights.keys()) / total
                    exact_phrase = sum(f"{a} {b}" in normalized(body) for a, b in zip(original, original[1:]))
                    formatted = Path(row["source"]).suffix.lower() in requested_formats
                    score = multiplier * (0.68 / (1 + position / 18) + .27 * coverage
                                          + .035 * min(3, exact_phrase) + .22 * formatted)
                    page = row["page"]
                    if score > scores.get(page, -1):
                        scores[page], best[page] = score, row
            dense = self._semantic(db, collection, question, limit) if semantic else []
            if dense:
                lexical = sorted(scores, key=lambda p: (-scores[p], p))
                semantic_pages = {page for page, _, _ in dense}
                for rank, (page, row, strength) in enumerate(dense):
                    if page not in best:
                        best[page] = {"passage": row["id"], "chunk": row["body"][:2000]}
                    scores[page] = .62 / (1 + rank / 10) + .19 * max(0, strength)
                for rank, page in enumerate(lexical):
                    addition = .9 / (1 + rank / 11)
                    if page not in semantic_pages:
                        scores[page] = addition
                    else:
                        scores[page] += addition
            selected = sorted(scores, key=lambda p: (-scores[p], p))[:limit]
            results = []
            for page in selected:
                hit = best[page]
                row = db.execute("SELECT * FROM passages WHERE id=?", (hit["passage"],)).fetchone()
                results.append({
                    "id": page, "source": row["source"], "locator": row["locator"],
                    "text": row["body"] if len(row["body"]) < 3500 else hit["chunk"],
                    "image": row["image"], "digest": row["digest"], "kind": row["kind"],
                    "score": round(scores[page], 4),
                })
        return results

    def bm25(self, collection: str, question: str, limit: int = 3):
        """Return ranked passages using the FTS5 score, without semantic retrieval."""
        terms = list(dict.fromkeys(term for term in tokens(question) if term not in STOP and len(term) < 80))[:28]
        exact = tokens(bm25_identifier(question))
        with closing(self.connect()) as db:
            ranked = self._match(db, collection, terms, limit * 15, exact=exact)
            passages = list(dict.fromkeys(row["passage"] for row in ranked))[:limit]
            records = []
            for key in passages:
                row = db.execute("SELECT * FROM passages WHERE id=?", (key,)).fetchone()
                records.append({"id": row["page"], "source": row["source"], "locator": row["locator"],
                                "text": row["body"][:7500], "digest": row["digest"], "kind": row["kind"]})
        return records

    def _semantic(self, db, collection, question, limit):
        if not self.embeddings:
            return []
        rows = db.execute(
            "SELECT vectors.vector, passages.* FROM vectors "
            "JOIN passages ON passages.id=vectors.passage WHERE vectors.collection=? AND vectors.model=?",
            (collection, self.embeddings.model),
        ).fetchall()
        if not rows:
            return []
        try:
            query = self.embeddings.query(question)
        except EmbeddingsUnavailable:
            return []
        ranked = sorted(((row["page"], row, similarity(query, row["vector"])) for row in rows),
                        key=lambda item: (-item[2], item[0]))
        return [item for item in ranked[:max(30, 4 * limit)] if item[2] >= .38]

    def read(self, collection: str, page: str, offset: int = 0):
        with closing(self.connect()) as db:
            row = db.execute(
                "SELECT * FROM passages WHERE collection=? AND page=? ORDER BY id LIMIT 1",
                (collection, page),
            ).fetchone()
        if row is None:
            raise InputError("Passage is unavailable")
        body = row["body"]
        return {"id": page, "source": row["source"], "locator": row["locator"],
                "text": body[offset:offset + 6000], "digest": row["digest"], "kind": row["kind"],
                "next_offset": offset + 6000 if len(body) > offset + 6000 else None}
