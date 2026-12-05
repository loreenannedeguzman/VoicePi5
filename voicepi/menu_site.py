"""Render a static site from meal schedules laid out in worksheet columns."""
from calendar import day_abbr, day_name, month_abbr, month_name
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from html import escape
import re

from .extract import normalized
from .hermes import Interrupted
from .workbook_analysis import excel_column, read_excel

SITE_REQUEST = re.compile(
    r"\b(?:build|create|design|generate|make)\s+"
    r"(?:(?:me|us|a|an|the|new|simple|static|responsive|local|single-page|downloadable|menu|html)\s+){0,7}"
    r"(?:website|web\s+site|webpage|web\s+page)\b",
    re.I,
)
MEALS = {
    "breakfast": "Breakfast", "breakfpast": "Breakfast",
    "lunch": "Lunch", "dinner": "Dinner", "supper": "Dinner",
    "merienda": "Merienda", "snack": "Merienda", "snacks": "Merienda",
    "appetizer": "Appetizer", "appetizers": "Appetizer",
    "dessert": "Dessert", "fruit": "Fruit", "fruits": "Fruit",
}
CORE = {"Breakfast", "Lunch", "Merienda", "Dinner"}
WEEKDAYS = {word.lower(): full for full, short in zip(day_name, day_abbr) for word in (full, short)}
MONTHS = {word.lower(): index for index in range(1, 13) for word in (month_name[index], month_abbr[index])}
MONTHS["sept"] = 9
SHEET_DATE = re.compile(r"\s*([a-z]+)\s*(?:menu\s*)?(20\d\d)\s*", re.I)
NON_MENU_NOTE = re.compile(r"\b(?:b\s*day|birthday|anniversary|birth date|dietary restriction)\b", re.I)


@dataclass(frozen=True, slots=True)
class MenuSection:
    sheet: str
    title: str
    year: int
    month: int
    days: tuple


def dish_text(value):
    lines = [re.sub(r"https?://\S+", "", line).strip()
             for line in value.splitlines() if not NON_MENU_NOTE.search(line)]
    return "\n".join(line for line in lines if any(char.isalpha() for char in line)).strip()


def menu_sections(filename, raw, stop):
    sections = []
    for sheet, rows in read_excel(raw):
        if stop.is_set():
            raise Interrupted("Request was stopped")
        weekdays = {}
        first_meal = None
        labels = {}
        for row, cells in rows:
            if first_meal is None:
                candidate = {excel_column(cell.ref): WEEKDAYS[normalized(cell.value)]
                             for cell in cells if normalized(cell.value) in WEEKDAYS}
                if len(candidate) > len(weekdays):
                    weekdays = candidate
            for cell in cells:
                if excel_column(cell.ref) in {"A", "B"} and excel_column(cell.ref) not in weekdays:
                    label = MEALS.get(normalized(cell.value).strip(":"))
                    if label:
                        labels[int(row)] = (excel_column(cell.ref), label)
                        first_meal = int(row) if first_meal is None else first_meal
                        break
        if len(weekdays) < 2 or len(CORE & {label for _, label in labels.values()}) < 2:
            continue
        heading = SHEET_DATE.fullmatch(sheet)
        month = MONTHS.get(heading[1].lower(), 0) if heading else 0
        year = int(heading[2]) if month else 0
        dates = {}
        entries = defaultdict(list)
        last_meal = max(labels)
        for row, cells in rows:
            number = int(row)
            if number < first_meal and month:
                for cell in cells:
                    column = excel_column(cell.ref)
                    if column not in weekdays or cell.kind not in {"", "n"} or not cell.value.isdecimal():
                        continue
                    serial = int(cell.value)
                    if 36526 <= serial <= 73415:
                        actual = date(1899, 12, 30) + timedelta(days=serial)
                        if (actual.year, actual.month, day_name[actual.weekday()]) == (year, month, weekdays[column]):
                            dates[column] = actual
            if number in labels:
                label_column, label = labels[number]
            elif first_meal < number < last_meal:
                # Some schedules put individual courses on unlabeled rows.
                if sum(excel_column(cell.ref) in weekdays and bool(dish_text(cell.value)) for cell in cells) < 3:
                    continue
                label_column, label = "", "Additional dish"
            else:
                continue
            for cell in cells:
                column = excel_column(cell.ref)
                if column == label_column or column not in weekdays or cell.kind == "e":
                    continue
                if body := dish_text(cell.value):
                    entries[column].append((label, cell.ref, body))
        days = tuple((column, weekday, dates.get(column), tuple(entries[column]))
                     for column, weekday in weekdays.items() if entries[column])
        if days:
            title = f"{month_name[month]} {year}" if month else sheet.strip()
            sections.append(MenuSection(sheet, title, year, month, days))
    edition = re.search(r"(?<!\d)(20\d{2})(?!\d)", filename)
    if edition and any(section.year == int(edition[1]) for section in sections):
        sections = [section for section in sections if section.year == int(edition[1])]
    return sorted(sections, key=lambda section: (section.year, section.month))


STYLE = """
:root { color-scheme: light; --ink: #26372d; --leaf: #365c47; --paper: #f8f5ec; --line: #d8d9cc; }
* { box-sizing: border-box; }
body { margin: 0; background: var(--paper); color: var(--ink); font: 16px/1.55 system-ui, sans-serif; }
header, main, footer { max-width: 1160px; margin: auto; padding: 2rem clamp(1rem, 5vw, 4rem); }
header { border-bottom: 1px solid var(--line); }
h1, h2 { font-family: Georgia, serif; line-height: 1.08; }
h1 { font-size: clamp(2.7rem, 7vw, 5.5rem); letter-spacing: -.045em; margin: 0 0 1rem; }
h2 { font-size: clamp(2rem, 4vw, 3.5rem); margin: 0; }
h3 { font-size: 1.25rem; margin: 0 0 .75rem; }
a { color: var(--leaf); text-underline-offset: .2em; }
nav { display: flex; flex-wrap: wrap; gap: .55rem; }
nav a { padding: .45rem .8rem; border: 1px solid var(--line); border-radius: 1.5rem; background: #fffcf6; }
article { margin-bottom: 3rem; }
.sheet { margin: .35rem 0 1.2rem; color: #4a5a4e; }
.days { display: grid; gap: .85rem; grid-template-columns: repeat(auto-fit,minmax(min(100%, 240px),1fr)); }
.day { background: #fffdf8; border-top: 3px solid #6d866a; border-radius: .5rem; padding: 1rem; overflow-wrap: anywhere; }
dl, dd { margin: 0; }
dt { margin-top: .6rem; font-size: .84rem; font-weight: 700; color: var(--leaf); }
dd { white-space: pre-line; }
footer { border-top: 1px solid var(--line); }
"""


def render_menu(title, filename, sections):
    nav, articles = [], []
    for i, section in enumerate(sections, 1):
        nav.append(f'<a href="#menu-{i}">{escape(section.title)}</a>')
        cards = []
        for column, weekday, when, entries in section.days:
            heading = f'<time datetime="{when.isoformat()}">{weekday}, {when.day}</time>' if when else (
                f"{weekday} · {escape(column)}"
            )
            meals = "".join(f'<dt>{label}</dt><dd data-cell="{escape(ref)}">{escape(body)}</dd>'
                            for label, ref, body in entries)
            cards.append(f'<section class="day"><h3>{heading}</h3><dl>{meals}</dl></section>')
        articles.append(f'<article id="menu-{i}"><h2>{escape(section.title)}</h2>'
                        f'<p class="sheet">Worksheet {escape(section.sheet.strip())}</p>'
                        f'<div class="days">{"".join(cards)}</div></article>')
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; '
            f'base-uri \'none\'; form-action \'none\'">'
            f'<title>{escape(title)}</title><style>{STYLE}</style></head><body>'
            f'<header><h1>{escape(title)}</h1><nav aria-label="Menu sections">{"".join(nav)}</nav></header>'
            f'<main>{"".join(articles)}</main><footer>Source {escape(filename)}. '
            f'Where the recorded date doesn’t match the worksheet month and weekday, the heading shows the worksheet column.'
            f'</footer></body></html>').encode()
