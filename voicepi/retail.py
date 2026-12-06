"""Compare inventory workbooks and refresh bounded Philippine retail references."""

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal
from html import unescape
import json
from pathlib import Path
import re
import unicodedata
from urllib.parse import urlencode, urlsplit

from .capabilities import fetch_public
from .extract import InputError, sha
from .hermes import Interrupted
from .workbook_analysis import decimal_amount, excel_column, heading, read_excel

REPORT_FILE = "Retail inventory.json"
STORE_API = "https://shopmetro.ph/wp-json/wc/store/v1/products"
MAX_BRANDS = 30
SIZE = re.compile(r"\b(\d+(?:\.\d+)?)\s*(kg|ml|cl|mg|pcs?|g|l|s)\b", re.I)
MULTIPACK = re.compile(r"\b(?:\d+\s*[x×]\s*\d|(?:box|pack|case) of \d+\b)", re.I)
EARNINGS_QUERY = re.compile(r"^(?:please\s+)?which\s+(?:store|retailer)\s+"
                            r"(?:earned (?:the )?most|had (?:the )?(?:most|highest) (?P<metric>revenue|sales|gross profit))[.?!]*$", re.I)
ALIASES = {
    "sku": {"sku", "item code", "product id", "product code", "item id"},
    "name": {"product name", "product", "item name", "item description", "description"},
    "brand": {"brand", "manufacturer brand", "product brand"},
    "barcode": {"barcode", "ean", "gtin", "upc"},
    "category": {"category", "department", "product category"},
    "subcategory": {"sub category", "subcategory", "product subcategory"},
    "pack": {"pack size", "package size", "size", "net weight"},
    "price": {"unit price php", "selling price php", "retail price php", "selling price", "retail price", "unit price", "price php"},
    "cost": {"unit cost php", "unit cost", "cost php", "cost"},
    "shelf": {"shelf qty", "shelf quantity"},
    "stockroom": {"stockroom qty", "stockroom quantity"},
    "stock": {"total qty", "stock quantity", "qty on hand", "stock on hand", "quantity on hand", "stock", "on hand"},
    "updated": {"last updated", "as of", "updated at"},
    "description": {"product description", "details"},
}
OPERATIONS_FIELDS = {
    "reorder_point": {"reorder point", "reorder threshold", "minimum stock"},
    "reorder_qty": {"reorder qty", "reorder quantity", "suggested order qty"},
    "sold_30d": {"units sold 30d", "units sold 30 days", "30 day units sold"},
    "supplier_id": {"supplier id", "supplier code"},
    "branch_code": {"branch code", "branch id", "store code", "store id"},
    "distribution_center": {"distribution centre", "distribution center", "distribution centre code", "distribution center code", "dc code"},
    "region": {"region", "stock region", "inventory region"},
    "shelf_location": {"shelf location", "aisle"},
    "bin": {"bin", "bin location"},
}


def requested(question):
    return all(re.search(pattern, question, re.I) for pattern in (
        r"\b(?:dashboard|retail intelligence)\b", r"\binventor(?:y|ies)\b",
        r"\b(?:prices?|pricing)\b", r"\b(?:build|conduct|compare|create|generate|analy[sz]e|analysis)\b",
    ))


def select_sources(sources, question):
    """Prefer named inventory workbooks and keep unrelated files out of the comparison."""
    files = [name for name in sources if Path(name).suffix.lower() == ".xlsx"]
    words = set(heading(question).split())
    generic = {"inventory", "store", "workbook", "data", "no", "circular", "refs", "xlsx"}
    retailer_aliases = {"eleven": "11", "seven": "7"}
    words |= {retailer_aliases[word] for word in words if word in retailer_aliases}
    named = []
    for name in files:
        stem = set(heading(Path(name).stem.replace("_", " ")).split())
        meaningful = {word for word in stem - generic if word.isalpha() or word.isdecimal()}
        if meaningful and meaningful <= words:
            named.append(name)
    if len(named) >= 2:
        return named
    inventory = [name for name in files if "inventory" in heading(Path(name).stem.replace("_", " ")).split()]
    return inventory if len(inventory) == 2 else files


def _schema(cells, *, operations=False):
    columns = {}
    aliases = {**ALIASES, **OPERATIONS_FIELDS} if operations else ALIASES
    for field, labels in aliases.items():
        hits = [excel_column(cell.ref) for cell in cells if heading(cell.value) in labels]
        if len(hits) == 1:
            columns[field] = hits[0]
    required = {"sku", "name", "category"} if operations else {"sku", "name", "category", "price"}
    if required <= columns.keys() and (
            "stock" in columns or {"shelf", "stockroom"} <= columns.keys()):
        return columns
    return {}


def inventory(source, raw, stop, *, operations=False):
    tables = []
    title = Path(source).stem.replace("_", " ")
    report_date = ""
    simulated = False
    store, suppliers, sheet_names = {}, defaultdict(list), []
    for sheet, rows in read_excel(raw):
        if stop.is_set():
            raise Interrupted("Inventory analysis stopped")
        if heading(sheet) in {"overview", "store info"}:
            for _, cells in rows[:15]:
                values = [cell.value for cell in cells]
                if values and re.search(r"\binventory workbook\b", values[0], re.I):
                    title = re.sub(r"\s+[-–—]\s+Inventory Workbook.*$", "", values[0], flags=re.I)
                simulated |= any(re.search(r"\bsimulated\b", value, re.I) for value in values)
                if len(values) >= 2 and heading(values[0]) in {"report date", "inventory date", "as of"}:
                    report_date = values[1]
                if operations and values and (site := re.fullmatch(r"(?:simulated\s+)?(?:store|branch):\s*([\w-]+)\s*\(([^()]+)\)", values[0], re.I)):
                    store = {"code": site[1], "location": site[2], "locator": f"{sheet}!{cells[0].ref}"}
        if operations:
            sheet_names.append(sheet)
            if heading(sheet) in {"suppliers", "supplier master", "vendors"} and rows:
                headers = {heading(cell.value): excel_column(cell.ref) for cell in rows[0][1]}
                supplier_column, lead_column = headers.get("supplier id"), headers.get("lead time days")
                if supplier_column and lead_column:
                    for _, cells in rows[1:]:
                        values = {excel_column(cell.ref): cell for cell in cells}
                        identity, lead = values.get(supplier_column), values.get(lead_column)
                        if identity and lead and (days := decimal_amount(lead)) is not None and days >= 0:
                            suppliers[identity.value.strip().casefold()].append((float(days), f"{sheet}!{lead.ref}"))
        for index, (_, cells) in enumerate(rows[:20]):
            if columns := _schema(cells, operations=operations):
                tables.append((sheet, index, rows, columns))
                break
    primary = [table for table in tables if heading(table[0]) in {"inventory", "stock", "stock inventory"}]
    if len(primary or tables) != 1:
        raise InputError(f"I couldn't isolate one inventory table with an identifier, product, category, selling price and stock in {Path(source).name}.")
    sheet, index, rows, columns = (primary or tables)[0]
    schema = [{"column": excel_column(cell.ref), "header": cell.value,
               "field": next((key for key, column in columns.items() if column == excel_column(cell.ref)), "")}
              for cell in rows[index][1]]
    records = []
    for row, cells in rows[index + 1:]:
        if stop.is_set():
            raise Interrupted("Inventory analysis stopped")
        by_col = {excel_column(cell.ref): cell for cell in cells}
        record = {field: by_col.get(column) for field, column in columns.items()}
        value = {key: cell.value.strip() for key, cell in record.items() if cell and cell.value.strip()}
        if not value.get("sku") or not value.get("name") or heading(value["sku"]) in {"total", "grand total"}:
            continue
        amounts = {field: decimal_amount(record[field]) if record.get(field) else None
                   for field in ("price", "cost", "stock", "shelf", "stockroom")}
        stock = amounts["stock"]
        stock_fields = [record["stock"].ref] if stock is not None else []
        if stock is None and amounts["shelf"] is not None and amounts["stockroom"] is not None:
            stock = amounts["shelf"] + amounts["stockroom"]
            stock_fields = [record[key].ref for key in ("shelf", "stockroom")]
        value.update({key: int(amounts[key] * 100) if amounts[key] is not None and amounts[key] >= 0
                      and amounts[key] * 100 == (amounts[key] * 100).to_integral_value() else None for key in ("price", "cost")})
        value.update(row=int(row), stock=float(stock) if stock is not None else None, stock_cells=stock_fields,
                     price_cell=record["price"].ref if record.get("price") else "")
        if operations:
            for key in ("reorder_point", "reorder_qty", "sold_30d", "shelf", "stockroom"):
                cell = record.get(key)
                number = decimal_amount(cell) if cell else None
                value[key] = float(number) if number is not None and number >= 0 else None
            value["cells"] = {key: record[key].ref for key in OPERATIONS_FIELDS if record.get(key) and record[key].value.strip()}
            supplier = value.get("supplier_id", "").casefold()
            if len(suppliers.get(supplier, [])) == 1:
                value["lead_time"], value["lead_cell"] = suppliers[supplier][0]
        records.append(value)
    if not records:
        raise InputError(f"The inventory sheet in {Path(source).name} contained no product rows.")
    info = {"source": source, "retailer": title, "sheet": sheet, "date": report_date, "schema": schema,
            "sha256": sha(raw), "simulated": simulated, "count": len(records)}
    if operations:
        info.update(store=store, sheets=sheet_names)
    return info, records


def sales_estimate(records, *, gross_profit=False):
    """Calculate a comparable subtotal and report rows without sufficient inputs."""
    subtotal, missing = Decimal(0), 0
    for row in records:
        sold, price, cost = (row.get(field) for field in ("sold_30d", "price", "cost"))
        if sold == 0:
            continue
        if sold is None or price is None or (gross_profit and cost is None):
            missing += 1
            continue
        subtotal += Decimal(str(sold)) * (price - cost if gross_profit else price) / 100
    return subtotal, missing


def _sizes(value):
    scaling = {"kg": ("g", 1000), "l": ("ml", 1000), "cl": ("ml", 10), "pcs": ("pc", 1), "s": ("pc", 1)}
    found = []
    for measure, unit in SIZE.findall(value.casefold()):
        unit, scale = scaling.get(unit, (unit, 1))
        amount = Decimal(measure) * scale
        if (amount, unit) not in found:
            found.append((amount, unit))
    return tuple(found)


def _product_text(value):
    def units(match):
        amount, unit = _sizes(match[0])[0]
        return f" {amount.normalize():f}{unit} "

    value = "".join(character for character in unicodedata.normalize("NFKD", unescape(value).casefold())
                    if not unicodedata.combining(character))
    value = SIZE.sub(units, value)
    value = re.sub(r"\bcoca[ -]?cola\b", "coke", value)
    value = re.sub(r"\bpet\b", "bottle", value)
    return heading(value)


def _product_key(record):
    return (_product_text(record["name"]), heading(record.get("brand", "")), heading(record.get("category", "")),
            heading(record.get("subcategory", "")), _product_text(record.get("pack", "")))


def compare(workbooks):
    left, right = (rows for _, rows in workbooks)
    index = [{}, {}]
    for records, groups in zip((left, right), index):
        for product in records:
            groups.setdefault(_product_key(product), []).append(product)
    names = [{key[0] for key in groups} for groups in index]
    pairs = []
    unmatched = []
    for key, a in index[0].items():
        b = index[1].get(key, [])
        if len(a) == len(b) == 1 and key[1] and (key[-1] or _sizes(a[0]["name"])):
            first, second = a[0], b[0]
            delta = second["price"] - first["price"] if first["price"] is not None and second["price"] is not None else None
            pct = round(delta / first["price"] * 100, 2) if delta is not None and first["price"] else None
            pairs.append({"id": len(pairs) + 1, "a": first, "b": second, "delta": delta, "percent": pct,
                          "basis": "Unique description, brand, category and pack agreement"})
        else:
            status = "Uncertain" if b or key[0] in names[1] else "Unmatched"
            unmatched.extend({"side": 0, "product": product, "status": status} for product in a)
            unmatched.extend({"side": 1, "product": product, "status": "Uncertain"} for product in b)
    for key, items in index[1].items():
        if key not in index[0]:
            unmatched.extend({"side": 1, "product": item, "status": "Uncertain" if key[0] in names[0] else "Unmatched"}
                             for item in items)
    return pairs, unmatched


def check_pairs(pairs, workbooks, inputs):
    """Check three displayed pairs by revisiting their source cells by row and column."""
    candidates = [pair for pair in pairs if all(pair[side]["price"] is not None and pair[side]["stock_cells"]
                                              and pair[side]["stock"] is not None for side in ("a", "b"))]
    if not candidates:
        return []
    by_gap = sorted(candidates, key=lambda pair: abs(pair["delta"]), reverse=True)
    sample = {row["id"]: row for row in (by_gap[0], candidates[0], candidates[-1], candidates[len(candidates) // 2])}
    checks = list(sample.values())[:3]
    output = [{"product": pair["a"]["name"], "sources": []} for pair in checks]
    for side, book, raw in zip(("a", "b"), workbooks, inputs):
        worksheet = next((rows for sheet, rows in read_excel(raw) if sheet == book["sheet"]), [])
        row_numbers = {pair[side]["row"] for pair in checks}
        values = {int(number): {cell.ref: decimal_amount(cell) for cell in cells}
                  for number, cells in worksheet if int(number) in row_numbers}
        for pair, checked in zip(checks, output):
            row = pair[side]
            price_cell, stock_cells = row["price_cell"], row["stock_cells"]
            cells = values.get(row["row"], {})
            if (cells.get(price_cell) != Decimal(row["price"]) / 100 or any(cells.get(ref) is None for ref in stock_cells)
                    or float(sum(cells[ref] for ref in stock_cells)) != row["stock"]):
                raise InputError(f"A displayed price or stock value failed its workbook check in {Path(book['source']).name}.")
            checked["sources"].append({"workbook": book["source"], "sheet": book["sheet"], "sku": row["sku"],
                                       "price_cell": price_cell, "stock_cells": stock_cells})
    return output


def _market_offer(item):
    prices = item.get("prices") or {}
    path = urlsplit(item.get("permalink") or "")
    price = prices.get("price")
    if (prices.get("currency_code") != "PHP" or prices.get("currency_minor_unit") != 2 or not isinstance(price, str)
            or not re.fullmatch(r"[1-9]\d{0,9}", price) or prices.get("price_range") or item.get("type") != "simple"
            or not item.get("is_in_stock") or path.scheme != "https" or path.netloc != "shopmetro.ph"
            or not re.fullmatch(r"/product/[a-z0-9-]+/", path.path) or not isinstance(item.get("name"), str)):
        return None
    return {"name": unescape(item["name"]), "url": f"https://shopmetro.ph{path.path}", "price": int(price)}


def _listing_match(product, offer):
    size = _sizes(product["name"] + " " + product.get("pack", ""))
    if len(size) != 1 or size != _sizes(offer["name"]) or MULTIPACK.search(product["name"]) or MULTIPACK.search(offer["name"]):
        return None
    a, b = (set(_product_text(value).split()) for value in (product["name"], offer["name"]))
    brand = set(_product_text(product.get("brand", "")).split())
    if not brand or not brand <= a or not brand <= b:
        return None
    packages = {"bottle", "can", "bag", "sachet", "cup", "bowl", "canister", "box", "case", "pack", "tray"}
    if a & packages and b & packages and a & packages != b & packages:
        return None
    if a == b:
        return "Exact specification"
    # A listing with an extra variant or container detail is not sufficient to establish identity.
    if a < b or b < a:
        return "Approximate"
    return None


def _brands(pairs):
    categories = defaultdict(dict)
    for pair in pairs:
        product = pair["a"]
        brand = heading(product.get("brand", ""))
        if len(brand) < 2 or len(_sizes(product["name"] + " " + product.get("pack", ""))) != 1:
            continue
        query = _product_text(product.get("brand", ""))
        categories[product.get("category", "")].setdefault(query, None)
    # Search across the represented categories, with a few extra brands in larger categories.
    selected = {}
    for candidates in categories.values():
        for brand in list(candidates)[:1]:
            selected.setdefault(brand, None)
            if len(selected) == MAX_BRANDS:
                return list(selected)
    larger = Counter(pair["a"].get("category", "") for pair in pairs)
    for category, _ in larger.most_common(3):
        for brand in list(categories.get(category, ()))[:5]:
            selected.setdefault(brand, None)
            if len(selected) == MAX_BRANDS:
                return list(selected)
    for round_number in range(1, 8):
        for candidates in categories.values():
            options = list(candidates)
            if round_number < len(options):
                selected.setdefault(options[round_number], None)
                if len(selected) == MAX_BRANDS:
                    return list(selected)
    return list(selected)


def refresh(report, stop):
    if stop.is_set():
        raise Interrupted("Market lookup stopped")
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    brands = _brands(report["pairs"])

    def lookup(brand):
        if stop.is_set():
            raise Interrupted("Market lookup stopped")
        args = urlencode({"search": brand, "per_page": 30, "stock_status": "instock"})
        try:
            raw, _, url = fetch_public(f"{STORE_API}?{args}", {"Cache-Control": "no-cache"}, limit=1_000_000, stop=stop)
            items = json.loads(raw)
            if urlsplit(url).netloc != "shopmetro.ph" or not isinstance(items, list):
                return None
            return [offer for item in items if isinstance(item, dict) and (offer := _market_offer(item))]
        except (InputError, OSError, ValueError, TypeError, AttributeError):
            return None

    with ThreadPoolExecutor(max_workers=5) as workers:
        listings = dict(zip(brands, workers.map(lookup, brands)))
    if stop.is_set():
        raise Interrupted("Market lookup stopped")
    previous = report.get("market", {}).get("offers", {})
    offers, attempted, unavailable = {}, [], []
    for pair in report["pairs"]:
        product = pair["a"]
        brand = _product_text(product.get("brand", ""))
        if brand not in listings or len(_sizes(product["name"] + " " + product.get("pack", ""))) != 1:
            continue
        identity = str(pair["id"])
        attempted.append(identity)
        candidates = listings[brand]
        if candidates is None:
            unavailable.append(identity)
            if identity in previous:
                offers[identity] = {**previous[identity], "stale": True}
            continue
        matches = [(status, offer) for offer in candidates if (status := _listing_match(product, offer))]
        exact = [offer for status, offer in matches if status == "Exact specification"]
        selected = exact or [offer for _, offer in matches]
        if len(selected) == 1:
            offers[identity] = {**selected[0], "status": "Exact specification" if exact else "Approximate",
                                "checked_at": now, "source": "ShopMetro", "stale": False}
    report["market"] = {"checked_at": now, "attempted": attempted, "unavailable": unavailable, "offers": offers,
                        "provider": "ShopMetro", "query_count": len(brands)}
    return report


def findings(report):
    priced = [pair for pair in report["pairs"] if pair["delta"] is not None]
    largest = max(priced, key=lambda row: abs(row["delta"]), default=None)
    gaps = defaultdict(list)
    for pair in priced:
        gaps[pair["a"].get("category", "Uncategorized")].append(abs(pair["delta"]))
    category = max(((name, round(sum(values) / len(values) / 100, 2), len(values))
                    for name, values in gaps.items() if len(values) > 1), key=lambda entry: entry[1], default=None)
    market = report.get("market", {}).get("offers", {})
    counts = Counter()
    for pair in priced:
        offer = market.get(str(pair["id"]), {})
        if offer.get("status") == "Exact specification" and not offer.get("stale"):
            for retailer in ("a", "b"):
                price = pair[retailer]["price"]
                counts["above" if price > offer["price"] else "below" if price < offer["price"] else "equal"] += 1
    return {"largest": largest, "category": category, "market_counts": dict(counts),
            "exact": sum(offer["status"] == "Exact specification" and not offer["stale"] for offer in market.values()),
            "approximate": sum(offer["status"] == "Approximate" and not offer["stale"] for offer in market.values())}
