"""Build source-backed branch and replenishment views from local retail files."""

from collections import Counter, defaultdict
from pathlib import Path
import re
from statistics import quantiles

from . import retail, retail_expansion
from .extract import InputError
from .hermes import Interrupted
from .workbook_analysis import decimal_amount, heading, read_excel


REPORT_FILE = "Retail replenishment.json"


def requested(question):
    return all(re.search(pattern, question, re.I) for pattern in (
        r"\b(?:dashboard|interactive(?: application| report| view)?|scenario)\b",
        r"\b(?:replenish\w*|reorder\w*|stock thresholds?|stock policies)\b",
        r"\b(?:inventory|inventories|workbooks?|stock)\b",
    ))


def _relationships(branches, book, records):
    by_code = {row["code"].casefold(): row for row in branches}
    centres = {heading(row["distribution_center"]): row["distribution_center"]
               for row in branches if row.get("distribution_center")}
    for item in records:
        store = book["store"]
        linked_code = item.get("branch_code") or store.get("code", "")
        branch = by_code.get(linked_code.casefold())
        centre = centres.get(heading(item.get("distribution_center", "")))
        scope = {"store": linked_code, "reported_location": item.get("region") or store.get("location", ""),
                 "region": item.get("region", ""), "branch": "", "centre": "", "source": ""}
        if branch:
            scope.update(branch=branch["code"], centre=branch.get("distribution_center", ""), region=branch["region"],
                         source=f"{book['sheet']}!{item['cells']['branch_code']} + {branch['locator']}" if item.get("branch_code")
                         else f"{store['locator']} + {branch['locator']}")
        elif centre:
            scope.update(centre=centre, source=f"{book['sheet']}!{item['cells']['distribution_center']}")
        elif item.get("region"):
            scope["source"] = f"{book['sheet']}!{item['cells']['region']}"
        elif store:
            scope["source"] = store["locator"]
        item["geography"] = scope


def _stats(records):
    stock = [item for item in records if item["stock"] is not None]
    eligible = [item for item in stock if item["reorder_point"] is not None]
    below = [item for item in eligible if item["stock"] < item["reorder_point"]]
    return {"count": len(records), "covered": len(eligible), "below": len(below),
            "equal": sum(item["stock"] == item["reorder_point"] for item in eligible),
            "stockout": sum(item["stock"] == 0 for item in stock), "stock_known": len(stock),
            "branch_linked": sum(bool(item["geography"]["branch"]) for item in records),
            "centre_linked": sum(bool(item["geography"]["centre"]) for item in records),
            "region_recorded": sum(bool(item["geography"]["reported_location"] or item["geography"]["region"]) for item in records),
            "lead_known": sum(item.get("lead_time") is not None for item in records),
            "sales_known": sum(item["sold_30d"] is not None for item in records)}


def _categories(records):
    grouped = defaultdict(list)
    for item in records:
        grouped[item.get("category") or "Uncategorised"].append(item)
    output = []
    for name, rows in grouped.items():
        values = [row["stock"] for row in rows if row["stock"] is not None]
        lower, upper = (None, None)
        if len(values) >= 4:
            q1, _, q3 = quantiles(values, n=4, method="inclusive")
            spread = q3 - q1
            if spread:
                lower, upper = q1 - 1.5 * spread, q3 + 1.5 * spread
        for row in rows:
            stock = row["stock"]
            row["outlier"] = ("High" if stock is not None and upper is not None and stock > upper else
                              "Low" if stock is not None and lower is not None and stock < lower else "")
        output.append({"name": name, **_stats(rows)})
    return sorted(output, key=lambda item: (-item["below"], item["name"].casefold()))


def _checks(book, records, raw, stop):
    eligible = [row for row in records if row["stock_cells"] and row["reorder_point"] is not None]
    if not eligible:
        return []
    picks = [eligible[index] for index in sorted({0, len(eligible) // 2, len(eligible) - 1})]
    table = next(rows for sheet, rows in read_excel(raw) if sheet == book["sheet"])
    wanted = {cell for row in picks for cell in [*row["stock_cells"], row["cells"]["reorder_point"]]}
    cells = {cell.ref: decimal_amount(cell) for _, source_row in table for cell in source_row if cell.ref in wanted}
    if stop.is_set():
        raise Interrupted("Replenishment validation stopped")
    checks = []
    for item in picks:
        threshold = item["cells"]["reorder_point"]
        stock = [cells.get(ref) for ref in item["stock_cells"]]
        if (None in stock or cells.get(threshold) is None or float(sum(stock)) != item["stock"]
                or float(cells[threshold]) != item["reorder_point"]):
            raise InputError(f"Replenishment validation failed for SKU {item['sku']} in {book['source']}.")
        checks.append({"sku": item["sku"], "stock": item["stock"], "reorder_point": item["reorder_point"],
                       "stock_cells": item["stock_cells"], "reorder_cell": threshold})
    return checks


def build(directory, branch_bytes, inventory_sources, inventory_bytes, stop):
    network = retail_expansion.network(directory, branch_bytes, stop)
    books = []
    for name, raw in zip(inventory_sources, inventory_bytes, strict=True):
        book, records = retail.inventory(name, raw, stop, operations=True)
        _relationships(network["profiles"], book, records)
        book.update(stats=_stats(records), categories=_categories(records), checks=_checks(book, records, raw, stop), records=records)
        books.append(book)
    return {"type": "retail_operations", "directory": network, "workbooks": books, "allow_web": False}


def summary(report):
    directory = report["directory"]
    branches = directory["profiles"]
    books = report["workbooks"]
    details = " ".join(f"{book['retailer']} has {book['stats']['below']:,} of {book['stats']['covered']:,} assessed stock records below their recorded reorder point."
                       if book["stats"]["covered"] else f"{book['retailer']} has no stock records with both an on-hand quantity and a recorded reorder point."
                       for book in books)
    places = Counter(row["region"] for row in branches)
    busiest = max(places, key=places.get)
    linked = sum(book["stats"]["branch_linked"] for book in books)
    centres = sum(book["stats"]["centre_linked"] for book in books)
    scope = (f"The directory has {len(branches)} sites. {busiest} has the largest listed branch count at {places[busiest]}. "
             f"The records support {linked:,} branch assignments and {centres:,} distribution-centre assignments for inventory rows.")
    fictional = " The supplied data is simulated." if directory["fictional"] or any(book["simulated"] for book in books) else ""
    return details + " " + scope + fictional + " Open the dashboard to filter the directory, review source cells, and test a simulated threshold or change in stock."
