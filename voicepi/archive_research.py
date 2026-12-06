"""Ground saved-archive follow-ups in verified documents and calculated tables."""
from collections import defaultdict
import csv
from dataclasses import dataclass
from datetime import date
from difflib import SequenceMatcher
from html import escape
from io import StringIO
import json
from math import isfinite
from pathlib import Path
import re
from statistics import fmean
from urllib.parse import quote, urlencode

from .answer import supplied_record
from .capabilities import fetch_public
from .extract import InputError, checked_read, normalized, sha, text
from .index import STOP, tokens
from .references import title_words


ARCHIVE_CONTEXT = re.compile(r"\b(?:final (?:project )?paper|the study|its results|same topic|graphical abstract|extracted files)\b", re.I)
RELATED_PAPERS = re.compile(r"\b(?:other|related|similar|more|published)\b.{0,65}\b(?:papers?|studies|research|articles?|literature)\b|"
                            r"\b(?:papers?|studies|articles?|preprints?|documents?)\b.{0,65}\b(?:published|same topic|related|similar)\b", re.I)
RESEARCH_PATHS = re.compile(r"\b(?:future paths|future research|research paths|research directions|follow.up studies|future work)\b", re.I)
RESULTS_REQUEST = re.compile(r"\b(?:main findings|key results)\b|\b(?:summari[sz]e|summary)\b.*\b(?:results|findings|study)\b", re.I)


def verified_member(directory, item, limit=12 * 1024 * 1024):
    path = directory / item["name"]
    if path.resolve() != path or not path.is_relative_to(directory) or not path.is_file():
        raise InputError("The extracted file is unavailable on the Pi.")
    raw = checked_read(path, limit)
    if len(raw) != item["bytes"] or sha(raw) != item["sha256"]:
        raise InputError("The extracted file changed after the ZIP was verified.")
    return path, raw


def match_member(members, title, extensions):
    title = title_words(title)
    wanted = set(title)
    matches = []
    for entry in members:
        path = Path(entry["name"])
        names = set(title_words(path.stem))
        if path.suffix.lower() not in extensions or not wanted:
            continue
        missing = wanted - names
        remaining = names - wanted
        if missing and (len(missing) != 1 or len(wanted & names) < 2 or not any(
            len(alias) >= 4 and SequenceMatcher(None, next(iter(missing)), alias).ratio() >= .8
            for alias in remaining
        )):
            continue
        matches.append(((len(missing), len(remaining)), entry))
    if matches:
        score = min(score for score, _ in matches)
        return [entry for extra, entry in matches if score == extra]
    return []


def final_paper(members):
    papers = [entry for entry in members if Path(entry["name"]).suffix.lower() == ".pdf"]
    final = [entry for entry in papers if "final" in title_words(Path(entry["name"]).stem)]
    return (final or papers)[0] if len(final or papers) == 1 else None


def author_line(page):
    front = re.split(r"\babstract\b", page, flags=re.I, maxsplit=1)[0]
    valid_name = r"[A-ZÀ-Ý][^\W\d_]+(?:[’'-][^\W\d_]+)?(?:\s+(?:[A-ZÀ-Ý][^\W\d_]+|[A-Z]\.\s*|de|del|van|von|da|di|la)){1,5}"
    for line in front.splitlines():
        segments = re.split(r"\s+and\s+|\s*[,;]\s*", line.strip())
        if len(segments) >= 2 and all(re.fullmatch(valid_name, name) for name in segments):
            return line.strip()
    return ""


@dataclass(frozen=True)
class CsvData:
    fields: tuple[str, ...]
    rows: tuple[tuple[int, dict], ...]

    @classmethod
    def read(cls, raw):
        reader = csv.DictReader(StringIO(text(raw), newline=""))
        fields = tuple(reader.fieldnames or ())
        if not fields:
            raise InputError("The extracted CSV has no header.")
        rows = []
        for row in reader:
            if len(rows) >= 10_000:
                raise InputError("The extracted CSV exceeds the analysis row limit.")
            rows.append((reader.line_num, {field: (row.get(field) or "").strip() for field in fields}))
        if not rows:
            raise InputError("The extracted CSV has no data rows.")
        return cls(fields, tuple(rows))

    def groups(self, metric):
        keys = tuple(field for field in ("Condition", "Model") if field in self.fields)
        if not keys or metric not in self.fields:
            return []
        groups = defaultdict(list)
        for _, row in self.rows:
            value = number(row[metric])
            if value is not None:
                groups[tuple(row[field] for field in keys)].append(value)
        return sorted(((name, fmean(values), len(values)) for name, values in groups.items()),
                      key=lambda item: item[1])


def number(value):
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if isfinite(result) else None


def infographic(title, csv_data, name, fingerprint):
    groups = csv_data.groups("RMSE")
    if not groups:
        raise InputError("The CSV needs a numeric RMSE column and a Model or Condition column for this infographic.")
    top = groups[:12]
    maximum = max(top[-1][1], 1)
    bars = "\n".join(f'<li><span>{escape(" · ".join(label))}</span><meter min="0" max="{maximum:.8g}" value="{value:.8g}">{value:.2f}</meter><b>{value:.2f}</b></li>'
                     for label, value, _ in top)
    rows = "\n".join(f'<tr><th scope="row">{escape(" · ".join(label))}</th><td>{value:.4f}</td><td>{count}</td></tr>'
                     for label, value, count in groups)
    return f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)}</title><style>
body{{font:16px/1.5 system-ui,sans-serif;color:#193129;background:#f2f6ee;margin:0}}
main{{max-width:54rem;margin:auto;padding:3rem 1.3rem}}
h1{{font-size:clamp(2rem,6vw,3.2rem);line-height:1.04;margin:0}} p{{max-width:65ch}} ol{{list-style:none;padding:0}}
li{{display:grid;grid-template-columns:minmax(8rem,1fr) 1fr 4rem;align-items:center;gap:1rem;padding:.55rem 0;border-top:1px solid #d4ded3}}
meter{{width:100%;height:1.35rem;accent-color:#217858}} td,th{{padding:.45rem .75rem;text-align:left}} table{{border-collapse:collapse}} tr{{border-bottom:1px solid #d4ded3}} small{{overflow-wrap:anywhere}}
</style><main><h1>{escape(title)}</h1>
<p>Mean RMSE across available rows for each condition and model. Lower is better. Showing the lowest {len(top)} of {len(groups)} combinations from {len(csv_data.rows)} CSV rows.</p>
<ol aria-label="Mean root mean squared error">{bars}</ol>
<h2>All combinations</h2><table><thead><tr><th>Condition and model</th><th>Mean RMSE</th><th>Rows</th></tr></thead><tbody>{rows}</tbody></table>
<p><small>Source {escape(name)}<br>SHA-256 {escape(fingerprint)}</small></p></main></html>"""


def literature(query, title, *, recent=False):
    params = {
        "query.bibliographic": query, "rows": 8,
        "select": "DOI,title,type,published,abstract,author",
    }
    if recent:
        params.update(rows=24, filter=f"from-pub-date:{date.today().year-3}-01-01,until-pub-date:{date.today():%Y-%m-%d}")
    endpoint = "https://api.crossref.org/works?" + urlencode(params)
    raw, _, _ = fetch_public(endpoint, {"Accept": "application/json"})
    results = []
    distinguishing = {token for token in tokens(query) if token not in STOP and len(token) > 3}
    identifiers = {name.casefold() for name in re.findall(r"\b[A-Z][A-Z0-9]{3,}\b", query)}
    dataset_terms = {term.casefold() for term in re.findall(r"\b[A-Z0-9]{1,8}[-_]([A-Z][A-Z0-9]{3,})\b", query)}
    for item in json.loads(raw).get("message", {}).get("items", []):
        name = next(iter(item.get("title", [])), "").strip()
        doi = item.get("DOI", "")
        if not name or normalized(name) == normalized(title) or not re.fullmatch(r"10\.\d{4,9}/[^\s]{1,180}", doi):
            continue
        if item.get("type") not in {"journal-article", "proceedings-article", "posted-content", "dissertation"}:
            continue
        if len(set(tokens(name)).intersection(distinguishing)) < min(2, len(distinguishing)):
            continue
        parts = item.get("published", {}).get("date-parts", [[]])
        published = tuple(parts[0][:3]) if parts and parts[0] else ()
        year = str(published[0]) if published else ""
        url = "https://doi.org/" + quote(doi, safe="/")
        abstract = re.sub(r"<[^>]+>", " ", item.get("abstract", "") or "")
        if identifiers and not identifiers.intersection(tokens(name + " " + abstract)):
            continue
        body = name + (f" ({year})" if year else "")
        if abstract.strip():
            body += "\n" + " ".join(abstract.split())[:3400]
        record = supplied_record("", name, body, kind="external", url=url)
        authors = tuple(author["name"] if author.get("name") else
                        " ".join(filter(None, (author.get("given"), author.get("family"))))
                        for author in item.get("author", []) if author.get("name") or author.get("family"))
        joined = re.sub(r"(?<=\w)[-_](?=\w)", "", name + " " + abstract).casefold()
        results.append({**record, "locator": "Crossref bibliographic metadata", "publication_date": published,
                        "authors": authors, "dataset_match": any(term in joined for term in dataset_terms)})
        if not recent and len(results) == 4:
            break
    if recent:
        results = [item for item in results if item["dataset_match"]] or results
        results.sort(key=lambda item: item["publication_date"], reverse=True)
    return results[:4]
