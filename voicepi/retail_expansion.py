"""Build a branch-network view and collect public operating-cost references."""

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
import re
from statistics import median
from urllib.parse import urljoin, urlsplit
from zipfile import ZipFile

from pypdf import PdfReader
from pypdf.errors import PyPdfError

from .capabilities import fetch_public
from .extract import InputError, archive_members, sha, visible_html, word_lines, xml
from .hermes import Interrupted
from .workbook_analysis import heading

REPORT_FILE = "Retail expansion.json"
TARIFF_ARCHIVE = "https://www.meralco.com.ph/governance/regulatory/rates-archive"
NCR_WAGES = "https://nwpc.dole.gov.ph/ncr/"
BRANCH = re.compile(r"^\d+\s*[·.]\s*(.+?)\s*\[([^\[\]]+)\]\s*$")
PROFILE = re.compile(r"^Store Profile:\s*(.+?)\s*\((\d+)\s*sqm\)\s*·\s*Hours\s+(.+?)\s*·\s*Staff\s+(\d+)", re.I)
REGION = re.compile(r"^Region\s*/\s*Island:\s*(.+?)\s*/\s*(.+)$", re.I)
BRANCH_LOCATION_QUERY = re.compile(
    r"^(?:please\s+)?(?P<action>how many|count|list|show(?: me)?|what are|which)\s+"
    r"(?:the\s+)?(?:(?P<retailer>[^.!?;\n]{1,70}?)\s+)?(?:branches|stores)\s+"
    r"(?:(?:are|were|listed|located)\s+)*(?:in|within|across|is)\s+(?:the\s+)?"
    r"(?P<place>[^.!?;\n]{1,90}?)[.!?]*$", re.I,
)
NUMBER_WORDS = {word: str(value) for value, word in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve".split())}
LOGISTICS = re.compile(r"^Logistics:\s*Distribution Cent(?:er|re):\s*([^·]+)", re.I)
TARIFF_CARD = re.compile(r'data-category="summary-of-schedule-of-rates"[^>]*>\s*<article\b.*?<h3>\s*<a href="([^"]+)"[^>]*>\s*([A-Za-z]+ \d{4})', re.I | re.S)


def requested(question, *, has_inventory=False):
    branch = re.search(r"\b(?:branch directory|branch network|regional branch|store formats?)\b", question, re.I)
    expansion = re.search(r"\b(?:expansion|scenario modell?er|scenario planning|operational investment)\b", question, re.I)
    return bool(expansion and (branch or re.search(r"\bdashboard\b", question, re.I)
                               or (has_inventory and re.search(r"\b(?:stores?|retail|scenario)\b", question, re.I))))


def branch_source(sources):
    candidates = [name for name in sources if Path(name).suffix.lower() == ".docx"
                  and "branch" in heading(Path(name).stem.replace("_", " ")).split()]
    return candidates[0] if len(candidates) == 1 else None


def initial_scenario(question):
    settings = re.search(r"\b(?:start|begin|initialize|initialise)\s+(?:it\s+)?with\s+([^.!?\n]+)", question, re.I)
    if not settings:
        return {}
    words = dict(zip("zero one two three four five six seven eight nine ten eleven twelve".split(), range(13)))
    number = r"(\d{1,4}|" + "|".join(words) + r")"
    values = {}
    for key, label, limit in (("stores", r"stores?\b", 5000),
                              ("staff", r"staff(?: members?)? per store\b", 500),
                              ("payd", r"paid days per month\b", 31)):
        if match := re.search(rf"\b{number}\s+{label}", settings[1], re.I):
            token = match[1].lower()
            value = int(token) if token.isdecimal() else words[token]
            if value <= limit:
                values[key] = value
    if pay := re.search(r"(?:₱|PHP\s*)?(\d{1,3}(?:,\d{3})+|\d{1,5})(?:\s*(?:pesos?|PHP))?"
                        r"\s+per\s+(?:staff\s+)?day\b", settings[1], re.I):
        daily = int(pay[1].replace(",", ""))
        if daily <= 20000:
            values["wage"] = daily
    if {"stores", "staff", "payd", "wage"} <= values.keys():
        values["payroll"] = values["wage"] * values["payd"] * values["stores"] * values["staff"]
    return values


def network(source, raw, stop):
    with ZipFile(BytesIO(raw)) as archive:
        names = {member.filename for member in archive_members(archive)}
        if "word/document.xml" not in names:
            raise InputError("The branch directory has no readable document body.")
        lines = list(word_lines(xml(archive, "word/document.xml")))
    records, current = [], None
    cities = {}
    for line in lines:
        if stop.is_set():
            raise Interrupted("Branch analysis stopped")
        if heading_match := BRANCH.fullmatch(line):
            current = {"name": heading_match[1].strip(), "code": heading_match[2].strip(), "locator": line}
            if current["code"] in cities:
                current["city"] = cities[current["code"]]
            records.append(current)
        elif not current and (entry := re.match(r"^\d+\s*\|[^|]+\|\s*([\w-]+)\s*\|\s*([^|]+)\|", line)):
            cities[entry[1]] = re.sub(r"\s+\([^()]*\)\s*$", "", entry[2]).strip()
        elif current and (region := REGION.match(line)):
            current.update(region=region[1].strip(), island=region[2].strip())
        elif current and (profile := PROFILE.match(line)):
            schedule = profile[3].strip()
            duration = re.search(r"\((\d+(?:\.\d+)?)\s*(?:hrs?|hours?)\)", schedule, re.I)
            hours = 24 if schedule == "24/7" else float(duration[1]) if duration else None
            current.update(format=profile[1].strip(), area=int(profile[2]), schedule=schedule, hours=hours, staff=int(profile[4]))
            if lanes := re.search(r"(?:^|·)\s*POS lanes\s+(\d+)\b", line, re.I):
                current["pos_lanes"] = int(lanes[1])
        elif current and (logistics := LOGISTICS.match(line)):
            current["distribution_center"] = logistics[1].strip()
    codes = [row["code"] for row in records]
    if not records or len(set(codes)) != len(codes) or not all(row.get("region") and row.get("format") for row in records):
        raise InputError("The branch directory does not contain unique, structured branch profiles.")
    expected = next((int(match[1]) for line in lines[:12]
                     if (match := re.match(r"(\d+) branches\s*·", line, re.I))), None)
    if expected is not None and expected != len(records):
        raise InputError(f"The directory lists {expected} branches but only {len(records)} profiles could be read.")
    groups = defaultdict(list)
    for branch in records:
        groups[branch["format"]].append(branch)
    formats = {name: {"count": len(rows), "area": median(row["area"] for row in rows),
                      "staff": median(row["staff"] for row in rows),
                      "hours": median([row["hours"] for row in rows if row["hours"] is not None])
                      if any(row["hours"] is not None for row in rows) else None}
               for name, rows in groups.items()}
    return {"source": source, "sha256": sha(raw), "title": lines[0], "profiles": records, "formats": formats,
            "fictional": any(re.search(r"\b(?:fictional|simulat(?:ed|ion))\b", line, re.I) for line in lines[:12])}


def branches_in(network, place, retailer=""):
    """Resolve the requested area against the location fields observed in the profiles."""
    def retailer_words(value):
        return tuple(NUMBER_WORDS.get(word, word) for word in heading(value).split())

    brand = retailer_words(retailer)
    wanted = heading(re.sub(r"\s+(?:island group|region|city)$", "", place, flags=re.I))
    candidates = [row for row in network["profiles"] if not brand or retailer_words(row["name"])[:len(brand)] == brand]
    areas = {}
    for field in ("island", "region", "city"):
        matching = [row for row in candidates if heading(row.get(field, "")) == wanted]
        if matching:
            areas.setdefault(tuple(row["code"] for row in matching), (matching[0][field], matching))
    return next(iter(areas.values())) if len(areas) == 1 else None


def _tariff(stop):
    raw, _, _ = fetch_public(TARIFF_ARCHIVE, {"Cache-Control": "no-cache"}, limit=3_000_000, stop=stop)
    latest = TARIFF_CARD.search(raw.decode("utf-8", "replace"))
    if not latest:
        raise InputError("Meralco did not expose a rate-schedule link.")
    url = urljoin(TARIFF_ARCHIVE, latest[1])
    parsed = urlsplit(url)
    if parsed.netloc != "www.meralco.com.ph" or not parsed.path.lower().endswith(".pdf"):
        raise InputError("The rate schedule link could not be verified.")
    data, _, final_url = fetch_public(url, limit=4_000_000, stop=stop)
    if urlsplit(final_url).netloc != "www.meralco.com.ph":
        raise InputError("The rate schedule redirected outside the utility website.")
    page = PdfReader(BytesIO(data)).pages[0].extract_text(extraction_mode="layout")
    rate = re.search(r"^\s*General Service B\s{2,}([0-9]+\.[0-9]{4})\s{2,}", page, re.M)
    if not rate or "generation" not in page[:rate.start()].casefold() or latest[2].casefold() not in page.casefold():
        raise InputError("The commercial generation charge could not be verified in the published table.")
    return {"label": "Meralco General Service B generation charge", "source": "Meralco rate schedule, page 1",
            "value": float(rate[1]), "unit": "PHP/kWh", "period": latest[2], "url": url + "#page=1",
            "scope": "One commercial bill component in the Meralco service area. Demand, delivery, fixed charges and taxes may apply separately."}


def _wage(stop):
    raw, _, final_url = fetch_public(NCR_WAGES, {"Cache-Control": "no-cache"}, limit=3_000_000, stop=stop)
    if urlsplit(final_url).netloc != "nwpc.dole.gov.ph":
        raise InputError("The wage reference redirected outside the wage board website.")
    body = " ".join(visible_html(raw).split())
    section = re.search(r"Per Wage Order No\. (NCR-\d+)\b.{0,35}?\(Effective:\s*(\d{1,2}\s+\w+\s+\d{4})\)(.{0,1600}?)Service/Retail Establishments employing (\d+) workers or less", body, re.I)
    if not section:
        raise InputError("The current NCR wage table could not be verified.")
    row = re.search(r"Agriculture \(Plantation and Non-Plantation\)\s*\|\s*₱[\d,.]+\s*\|\s*₱[\d,.]+\s*\|\s*₱([\d,.]+)\s*\|\s*$", section[3], re.I)
    if not row:
        raise InputError("The wage for the published small retail tier could not be verified.")
    return {"label": "NCR small retail establishments wage reference", "source": f"NWPC, Wage Order {section[1]}",
            "value": float(row[1].replace(",", "")), "unit": "PHP per paid day", "period": f"Effective {section[2]}",
            "url": NCR_WAGES, "scope": f"Published NCR tier for service or retail establishments with up to {section[4]} workers. Confirm applicable coverage and employer costs separately."}


def refresh_costs(report, stop):
    previous = report.get("operating_costs", {}).get("offers", {})
    checked = datetime.now(timezone.utc).isoformat(timespec="seconds")

    def lookup(task):
        key, fetch = task
        if stop.is_set():
            raise Interrupted("Operating-cost lookup stopped")
        try:
            return key, {**fetch(stop), "checked_at": checked, "status": "Verified"}
        except (InputError, OSError, ValueError, KeyError, IndexError, PyPdfError):
            return key, {**previous.get(key, {}), "status": "Stale" if previous.get(key, {}).get("url") else "Unavailable"}

    with ThreadPoolExecutor(max_workers=2) as worker:
        offers = dict(worker.map(lookup, (("electricity", _tariff), ("labor", _wage))))
    report["operating_costs"] = {"offers": offers, "checked_at": checked}
