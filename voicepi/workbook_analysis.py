"""Read worksheet records and calculate totals from recorded Excel amounts."""
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, localcontext
from io import BytesIO
import re
from zipfile import ZipFile

from .extract import ExcelCell, InputError, archive_members, excel_sheets, normalized, sha


EXCEL_REQUEST = re.compile(r"\b(?:excel|workbooks?|spreadsheets?|xlsx|xls)\b", re.I)
DONATION_RANKING = re.compile(
    r"(?=.*\b(?:highest|largest|most|biggest|top|maximum)\b)"
    r"(?=.*\b(?:donations?|contributions?|assistance|aid)\b)", re.I | re.S,
)
NAME_HEADERS = {"name", "recipient", "recipient name", "name of recipient", "beneficiary",
                "beneficiary name", "name of beneficiary", "payee", "household", "family", "organization"}
STAFF_NAME_HEADERS = {"name", "employee name", "name of employee", "staff name"}
STAFF_FIELDS = {"employee information", "job description", "job title", "position", "department",
                "role", "employee id", "staff id", "employment status", "office"}
AMOUNT_HEADERS = {"amount", "amount given", "amount received", "amount paid", "donation", "donation amount",
                  "donations", "total donations", "total donation amount", "assistance amount",
                  "amount of assistance", "aid amount", "contribution", "contribution amount"}
DONATION_CONTEXT = re.compile(r"\b(?:donations?|assistance|aid|relief|contributions?)\b", re.I)
DONATION_TOTAL = re.compile(r"\b(?:total|sum|overall|how much)\b", re.I)
STAFF_CONTEXT = re.compile(r"\b(?:staff|personnel|employees?)\b", re.I)
NAMED_STAFF = re.compile(r"\b(?:staff(?:\s+member)?|employee|personnel)\s+(?:named|called)\s+([^?!.]{2,140})", re.I)
TOTAL_ROW = re.compile(r"(?:grand total|sub\s*total|total|totals)(?: (?:amount|donations|assistance)(?: (?:given|received|paid))?)?", re.I)
DECIMAL_TEXT = re.compile(r"[+-]?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?")
PURCHASE_ORDER = re.compile(r"\b(?:p\.?\s*o\.?|purchase\s+order)(?:\s+(?:number|no\.?|id))?"
                            r"\s*[-:#]?\s*(\d{1,16})\b", re.I)
ORDER_COLUMNS = {
    "order": {"po number", "po no", "po id", "purchase order", "purchase order number", "purchase order id"},
    "supplier": {"supplier id", "supplier code", "vendor id", "vendor code"},
    "supplier_name": {"supplier name", "vendor name"},
    "product": {"product name", "item name", "description", "product description", "item description", "item", "product"},
    "sku": {"sku", "item code", "product code", "product id"},
    "quantity": {"qty ordered", "quantity ordered", "order quantity", "qty", "quantity"},
    "received": {"actual delivery", "actual delivery date", "received date", "date received"},
    "status": {"status", "order status", "delivery status"},
}


@dataclass(frozen=True, slots=True)
class Donation:
    workbook: str
    sheet: str
    digest: str
    name_cell: str
    amount_cell: str
    name: str
    amount: Decimal


@dataclass(slots=True)
class DonationTable:
    workbook: str
    sheet: str
    digest: str
    entries: list[Donation]
    total_cells: list[ExcelCell]
    missing_amount: int = 0


@dataclass(frozen=True, slots=True)
class StaffSheet:
    workbook: str
    sheet: str
    digest: str
    headers: tuple[ExcelCell, ...]
    rows: list


def heading(value):
    return " ".join(re.findall(r"[^\W_]+", normalized(value)))


def excel_column(ref):
    return ref.rstrip("0123456789")


def read_excel(raw):
    with ZipFile(BytesIO(raw)) as book:
        names = {item.filename for item in archive_members(book)}
        yield from excel_sheets(book, names)


def purchase_order(raw, identifier, stop):
    """Read purchase-order lines and resolve supplier IDs within the same workbook."""
    def key(value):
        return "".join(heading(value).split())

    suppliers = defaultdict(dict)
    orders = defaultdict(list)
    for sheet, rows in read_excel(raw):
        for index, (_, cells) in enumerate(rows[:25]):
            headers = {field: excel_column(cell.ref) for field, aliases in ORDER_COLUMNS.items()
                       if len(hits := [cell for cell in cells if heading(cell.value) in aliases]) == 1
                       for cell in hits}
            if "order" not in headers and "supplier" in headers and "supplier_name" not in headers:
                names = [cell for cell in cells if heading(cell.value) == "name"]
                if len(names) == 1:
                    headers["supplier_name"] = excel_column(names[0].ref)
            if "order" in headers and not ({"product", "sku"} & headers.keys()):
                continue
            if "order" not in headers and not {"supplier", "supplier_name"} <= headers.keys():
                continue
            for number, entries in rows[index + 1:]:
                if stop.is_set():
                    return {}
                values = {excel_column(cell.ref): cell for cell in entries if cell.value.strip()}
                row = {field: values[column] for field, column in headers.items() if column in values}
                if "order" in headers:
                    order = row.get("order")
                    match = PURCHASE_ORDER.fullmatch(order.value.strip()) if order else None
                    if order and (match[1] if match else order.value.strip()) == identifier:
                        orders[sheet].append((number, row))
                elif row.get("supplier") and row.get("supplier_name"):
                    supplier, name = row["supplier"], row["supplier_name"]
                    suppliers[key(supplier.value)].setdefault(key(name.value), (sheet, supplier, name))
            break
    return {"sheets": dict(orders), "suppliers": {identifier: next(iter(entries.values()))
                                                for identifier, entries in suppliers.items() if len(entries) == 1}}


def donation_headers(cells, context):
    headers = [(excel_column(cell.ref), heading(cell.value)) for cell in cells]
    names = [col for col, label in headers if col and label in NAME_HEADERS]
    amounts = [col for col, label in headers if col and label in AMOUNT_HEADERS]
    if not (names and amounts and (DONATION_CONTEXT.search(context) or
                                   any(DONATION_CONTEXT.search(label) for _, label in headers))):
        return None
    if len(names) != 1 or len(amounts) != 1:
        raise InputError("A donation table has more than one possible recipient or amount column.")
    return names[0], amounts[0]


def decimal_amount(cell):
    raw = cell.value.strip()
    if cell.kind in {"b", "e", "d"} or len(raw) > 48:
        return None
    if cell.kind not in {"", "n"} and not DECIMAL_TEXT.fullmatch(raw):
        return None
    try:
        result = Decimal(raw.replace(",", ""))
    except InvalidOperation:
        return None
    if result.is_finite() and result.adjusted() <= 18 and result.as_tuple().exponent >= -12:
        return result
    return None


def donation_tables(filename, raw, stop):
    digest = sha(raw)
    for sheet, rows in read_excel(raw):
        table = None
        columns = None
        for _, cells in rows:
            if stop.is_set():
                return
            if header := donation_headers(cells, f"{filename} {sheet}".replace("_", " ")):
                if columns and header != columns:
                    raise InputError("A sheet contains different donation column layouts.")
                columns = header
                if table is None:
                    table = DonationTable(filename, sheet, digest, [], [])
                continue
            if table is None:
                continue
            by_col = {excel_column(cell.ref): cell for cell in cells}
            name, amount = (by_col.get(column) for column in columns)
            recipient = " ".join(name.value.split()) if name else ""
            labels = [name] if recipient else cells
            labels = [heading(cell.value) for cell in labels]
            if any(TOTAL_ROW.fullmatch(label) for label in labels):
                if amount and not any(label.startswith(("subtotal", "sub total")) for label in labels):
                    table.total_cells.append(amount)
                continue
            if not amount or (value := decimal_amount(amount)) is None:
                table.missing_amount += bool(recipient)
                continue
            table.entries.append(Donation(filename, sheet, digest, name.ref if name else "", amount.ref, recipient, value))
        if table is not None:
            yield table


def workbook_donations(filename, raw, stop):
    tables = list(donation_tables(filename, raw, stop))
    entries = [entry for table in tables for entry in table.entries]
    return ([entry for entry in entries if entry.name], [table.sheet for table in tables],
            sum(not entry.name for entry in entries), sum(table.missing_amount for table in tables))


def staff_sheets(filename, raw, stop):
    digest = sha(raw)
    for sheet, rows in read_excel(raw):
        if stop.is_set():
            return
        if not STAFF_CONTEXT.search(f"{filename} {sheet}".replace("_", " ")):
            continue
        headers = ()
        for index, (_, cells) in enumerate(rows[:35]):
            labels = {heading(cell.value) for cell in cells}
            if labels & STAFF_NAME_HEADERS and labels & STAFF_FIELDS:
                headers = tuple(cells)
                rows = rows[index + 1:]
                break
        yield StaffSheet(filename, sheet, digest, headers, rows)


def staff_matches(requested, sheets):
    wanted = set(heading(requested).split())
    if len(wanted) < 2:
        return []
    exact = []
    compatible = []
    for sheet in sheets:
        columns = [excel_column(cell.ref) for cell in sheet.headers if
                   heading(cell.value) in STAFF_NAME_HEADERS]
        if len(columns) != 1:
            continue
        for _, cells in sheet.rows:
            name = next((cell for cell in cells if excel_column(cell.ref) == columns[0]), None)
            if not name:
                continue
            tokens = set(heading(name.value).split())
            if wanted == tokens:
                exact.append((sheet, name, cells))
            elif wanted < tokens and len(tokens) <= len(wanted) + 2:
                compatible.append((sheet, name, cells))
    return exact or compatible


def highest_recipients(entries):
    grouped = defaultdict(list)
    for entry in entries:
        grouped[normalized(entry.name)].append(entry)
    if not grouped:
        return Decimal(0), []
    totals = [(sum_amounts(group), group) for group in grouped.values()]
    top = max(amount for amount, _ in totals)
    return top, [group for amount, group in totals if amount == top]


def sum_amounts(entries):
    with localcontext() as context:
        context.prec = 48
        return sum((entry.amount for entry in entries), Decimal(0))


def display_amount(value):
    formatted = f"{value:,f}"
    return formatted.rstrip("0").rstrip(".") if "." in formatted else formatted
