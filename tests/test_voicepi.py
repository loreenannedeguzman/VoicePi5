from __future__ import annotations

import asyncio
import base64
import io
import json
import sqlite3
import sys
import tempfile
import time
import unittest
import zipfile
from contextlib import asynccontextmanager
from dataclasses import replace
from email.message import EmailMessage
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, call, patch
from urllib.parse import parse_qs, urlsplit

from aiohttp.test_utils import TestClient, TestServer
from PIL import Image
from pypdf import PdfReader, PdfWriter

from voicepi.answer import CHECK_POLICY, UNKNOWN, VISION_POLICY, Answers, Scope, checked_quote, supplied_record
from voicepi.app import make_app
from voicepi.capabilities import calculate, query_database
from voicepi.extract import InputError, Passage, sha, visible_html
from voicepi.gmail_oauth import API, GMAIL_HOST, READONLY, TOKEN_HOST, google_json
from voicepi.hermes import BackendError, ProviderBudget
from voicepi.index import Library, benchmark_passages, collection_archive
from voicepi.music import Music
from voicepi import local_source, public_lookup, retail_operations
from voicepi.pdf_reader import LocalPDFs, PDFPage, read_sentences
from voicepi.references import References
from voicepi.runtime import VoicePi
from voicepi.voice import FAREWELL, GREETING, bridge
from voicepi.web_context import web_action
from voicepi.web_documents import PublicDocument, PublicMarkup


class ScriptedHermes:
    def __init__(self, *, forge=False, approve=True):
        self.forge = forge
        self.approve = approve
        self.calls = []

    def reserve(self, units, deadline, stop, on_event=None):
        pass

    def ask(self, instructions, prompt, **options):
        value = json.loads(prompt)
        self.calls.append(value)
        if instructions == CHECK_POLICY:
            return json.dumps({"approved": list(range(len(value["claims"]))) if self.approve else []})
        for item in value["evidence"]:
            if "4,200 ships" in item["text"]:
                return json.dumps({
                    "status": "answered", "claims": [{"text": "4,200 ships.", "role": item["kind"],
                    "supports": [{"id": item["evidence_id"],
                                  "quote": "5,000 ships" if self.forge else "4,200 ships in 2023"}]}],
                })
        return '{"status":"unknown","claims":[]}'


def bundle(files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def workbook():
    return bundle({
        "xl/workbook.xml": '<workbook xmlns:r="urn:r"><sheets><sheet name="Totals" r:id="rId1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": '<Relationships><Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>',
        "xl/worksheets/sheet1.xml": '<worksheet><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>Net</t></is></c></row><row r="2"><c r="A2"><f>B2-C2</f><v>309</v></c></row></sheetData></worksheet>',
    })


class IntakeTests(unittest.TestCase):
    def test_compact_purchase_order_id_joins_the_workbook_supplier(self):
        from voicepi.extract import ExcelCell
        from voicepi.workbook_analysis import PURCHASE_ORDER, purchase_order
        from threading import Event

        def cells(row, values):
            return [ExcelCell(f"{chr(65 + index)}{row}", value, None, "s")
                    for index, value in enumerate(values)]

        tables = [
            ("Purchases", [(1, cells(1, ["PO Number", "Product Name", "Supplier ID", "Quantity Ordered"])),
                           (2, cells(2, ["PO-1487", "Cooling fan", "V-82", "3"]))]),
            ("Vendors", [(1, cells(1, ["Vendor ID", "Name"])),
                         (2, cells(2, ["V-82", "North Supply"]))]),
        ]
        question = "Which supplier fulfilled PO1487 and what did the PO cover?"
        identifier, = PURCHASE_ORDER.findall(question)
        with patch("voicepi.workbook_analysis.read_excel", return_value=tables):
            found = purchase_order(b"", identifier, Event())
        _, row = found["sheets"]["Purchases"][0]
        self.assertEqual((row["product"].value, row["quantity"].value), ("Cooling fan", "3"))
        sheet, vendor_id, vendor = found["suppliers"]["v82"]
        self.assertEqual((sheet, vendor_id.ref, vendor.value), ("Vendors", "A2", "North Supply"))

    def test_forecast_and_explicit_provider_are_routed_without_a_title_search(self):
        query = public_lookup.requested("Go to AccuWeather to look for the weather forecast for Baguio tomorrow.")
        self.assertEqual((query.kind, query.subject, query.site, query.day_offset), ("weather", "Baguio", "AccuWeather", 1))
        locations = {"results": [{"name": "Baguio", "latitude": 16.4, "longitude": 120.6, "timezone": "Asia/Manila",
                                  "country": "Philippines", "country_code": "PH", "admin1": "Cordillera"}]}
        daily = {"daily": {"time": ["2026-12-05", "2026-12-06"], "weather_code": [0, 2],
                           "temperature_2m_min": [16, 17], "temperature_2m_max": [23, 24], "precipitation_probability_max": [10, 20]}}
        with patch.dict("os.environ", {"VOICEPI_ACCUWEATHER_KEY": ""}), patch.object(public_lookup, "fetch_public", side_effect=[
            (json.dumps(locations).encode(), "application/json", "https://geocoding-api.open-meteo.com/v1/search"),
            (json.dumps(daily).encode(), "application/json", "https://api.open-meteo.com/v1/forecast"),
        ]) as fetch:
            forecast, label, links = public_lookup.weather_forecast(query, None)
        self.assertEqual((forecast["provider"], forecast["high"], forecast["rain"]), ("Open-Meteo", 24, 20))
        self.assertIn("AccuWeather", label)
        self.assertIn("accuweather.com", links[0]["url"])
        self.assertIn("forecast_days=2", fetch.call_args.args[0])

    def test_publisher_topic_and_pi_files_are_supported_without_fixed_subjects(self):
        task = public_lookup.requested("Go to Opus Day website and download the Prelate's pastoral letter on charity.")
        self.assertEqual((task.kind, task.site), ("download", "Opus Day"))
        self.assertEqual(public_lookup.publication_terms(task), {"charity"})
        source = local_source.requested("Find the Store Audit folder in the pi5 files. Use the inventory workbook.")
        self.assertEqual((source.root, source.name), ("Home", "Store Audit"))
        self.assertTrue(retail_operations.requested("Use on-hand stock and reorder thresholds from both workbooks to build an interactive dashboard."))
        self.assertFalse(retail_operations.requested("Build a dashboard comparing inventory prices."))

    def test_replenishment_uses_explicit_keys_and_keeps_missing_thresholds_out_of_rate(self):
        book = {"sheet": "Stock", "store": {"code": "ABC-123", "location": "Metro Manila, Philippines", "locator": "Store Info!A2"}}
        branches = [{"code": "PHS-001", "region": "Metro Manila", "distribution_center": "DC Central", "locator": "001 · Store [PHS-001]"}]
        rows = [{"stock": 0, "reorder_point": 1, "sold_30d": 4, "shelf_location": "PHS-001"},
                {"stock": 10, "reorder_point": None, "sold_30d": None, "branch_code": "PHS-001", "cells": {"branch_code": "A8"}},
                {"stock": 1, "reorder_point": 1, "sold_30d": 1}]
        retail_operations._relationships(branches, book, rows)
        totals = retail_operations._stats(rows)
        self.assertEqual((totals["covered"], totals["below"], totals["equal"], totals["branch_linked"]), (2, 1, 1, 1))
        self.assertEqual(rows[0]["geography"]["branch"], "")
        self.assertEqual(rows[0]["geography"]["reported_location"], "Metro Manila, Philippines")
        self.assertIn("Stock!A8", rows[1]["geography"]["source"])

    def test_local_locator_accepts_both_word_orders_and_spoken_list_layout(self):
        first = local_source.requested("Find the Estuary Survey folder in the Raspberry Pi’s home directory. List its files.")
        second = local_source.requested("Search the Pi home directory for the Estuary Survey folder. List its files.")
        self.assertEqual(first, second)
        self.assertEqual((first.root, first.name), ("Home", "Estuary Survey"))
        spoken = local_source.requested("ou\nFind the Estuary Survey folder in the Raspberry Pi5 directories. Then list its files.")
        self.assertEqual((spoken.root, spoken.name), (first.root, first.name))
        embedded = local_source.requested("Find the station report in the Estuary Survey folder on the Raspberry Pi. Summarize it.")
        self.assertEqual((embedded.root, embedded.name), ("Home", "Estuary Survey"))
        device_only = local_source.requested("Find the Estuary Survey folder on the Raspberry Pi. Use its report to explain the results.")
        self.assertEqual(device_only.steps, ("Use its report to explain the results.",))
        exact = local_source.requested("Search only in Documents for the Estuary Survey folder.")
        self.assertTrue(exact.exact_location)
        self.assertEqual(local_source.bm25_queries("Use BM25. 1. log.txt :: Which tide? 2. map.pdf :: Who surveyed it?"),
                         [("log.txt", "Which tide?"), ("map.pdf", "Who surveyed it?")])

    def test_labelled_field_is_scoped_to_its_identifier(self):
        record = supplied_record("", "Stations.docx", "West Inlet [STA-501]\nStatus: Open · Staff 3\n"
                                 "North Inlet [STA-502]\nStatus: Closed · Staff 6")
        _, answer, quotes = local_source.labelled_record_value([record], "What is the staff count at STA-502?")
        self.assertEqual(answer, "Staff for STA-502 is 6.")
        self.assertEqual(quotes, ["North Inlet [STA-502]", "Staff 6"])

    def test_bm25_definition_uses_an_explicit_statement_and_leaves_conflicts_unresolved(self):
        query = "In the legend, what does a shaded box indicate?"
        records = [supplied_record("", "Map.pdf", "Shaded boxes appear on the main map.\n"
                                   "Outline boxes show survey boundaries. Shaded boxes represent active plots.")]
        _, answer, quotes = local_source.definition_value(records, query)
        self.assertEqual(answer, "Shaded boxes represent active plots.")
        self.assertEqual(quotes, [answer])
        decoy = supplied_record("", "Map.pdf", "Shaded boxes appear on the main map.")
        self.assertIsNone(local_source.definition_value([decoy], query))
        conflict = supplied_record("", "Map.pdf", "Shaded boxes represent abandoned plots.")
        self.assertIsNone(local_source.definition_value([*records, conflict], query))

    def test_bm25_resolves_compound_fields_and_spoken_notation_from_evidence(self):
        asks = local_source.fact_queries("What are the shelf quantity and selling price for SKU ABC-42?")
        book = supplied_record("", "Parts.xlsx", "A1=SKU | D1=Shelf Qty | E1=Unit Price (PHP)\nA2=ABC-42 | D2=17 | E2=56")
        self.assertEqual([local_source.workbook_value([book], q)[2][-1] for q in asks], ["D2=17", "E2=56"])
        graph = supplied_record("", "Network.pdf", "Arrow J -> K: J sends status updates to K.")
        self.assertIn("sends status updates", local_source.definition_value(
            [graph], "What does an arrow from node J to node K indicate?")[1])
        page = supplied_record("", "Directory.pdf", "Director of Student Research\nProf. Dana Moss — DPhil")
        self.assertIn("Dana Moss", local_source.pdf_fact([page], "Who is the Director of Student Research?")[1])

    def test_site_and_download_are_separate_intents_and_plans_are_bounded(self):
        task = public_lookup.requested("Open the Library of Congress website so that you can download the annual report.")
        self.assertEqual((task.kind, task.site, task.subject), ("download", "Library of Congress", "the annual report"))
        self.assertIsNone(public_lookup.planned({"action": "publish", "subject": "Report"}, None))
        task = public_lookup.planned({"action": "fact", "subject": "Ada Lovelace", "queries": ["Ada Lovelace biography", "https://site.example"]}, None)
        self.assertEqual(task.queries, ("Ada Lovelace biography",))
        self.assertEqual(web_action("In what year was the agreement signed?"), "question")

    def test_official_papal_lookups_handle_spoken_requests_without_name_overrides(self):
        lookup = public_lookup.requested("Give me brief information about Pope John Paul II.")
        self.assertEqual((lookup.kind, lookup.subject), ("pontiff", "Pope John Paul II"))
        download = public_lookup.requested("Go to the Vatican Vow website and download the encyclical Laudation Si.")
        self.assertIn("vatican.va", public_lookup.site_roots(download.site)[0])
        alternate = public_lookup.Lookup("download", "encyclical Decorum Humanitatis", site=download.site)
        self.assertTrue(public_lookup.close_publication_title(alternate, "Decoru Humanitatis"))
        self.assertFalse(public_lookup.close_publication_title(alternate, "Decoru Pacis"))
        self.assertEqual(public_lookup.requested("Give me a brief biography of Pope Pius the 12th and cite the official biography.").subject,
                         "Pope Pius XII")
        spoken = public_lookup.requested("Go to the Vatican website and download Encyclical Testis Bene. Give me the PDF.")
        self.assertTrue(spoken.require_pdf)
        self.assertEqual(spoken.subject, "Encyclical Testis Bene")
        update = public_lookup.requested("Finally, this update on the mayor's filing. Tell me what happened.")
        self.assertEqual((update.kind, update.subject, update.fresh), ("fact", "the mayor's filing", True))

    def test_news_fallback_keeps_the_action_in_the_verified_excerpt(self):
        prose = ("Local councillor Ada North, a former school head, was sentenced to six months in prison on Friday.\n\n"
                 "The case has drawn public attention.")
        excerpt = public_lookup.news_lead(prose, "councillor Ada North sentencing case")
        self.assertIn("was sentenced to six months", excerpt)
        self.assertNotIn("drawn public attention", excerpt)

    def test_public_lookup_keeps_calendar_data_and_private_context_separate(self):
        self.assertEqual(public_lookup.requested("Who is the prime minister of Canada?").kind, "official")
        self.assertEqual(public_lookup.requested("What is the plot of the film Arrival?").subject, "Arrival film")
        self.assertEqual(public_lookup.requested("What is the current time in Rome?").kind, "clock")
        self.assertIsNone(public_lookup.requested("What are the latest findings in the attached report?"))
        self.assertIsNone(public_lookup.requested("Use BM25 only on the local files."))
        self.assertIsNone(public_lookup.requested("Find the latest letter in my Gmail."))

    def test_public_lookup_prefers_the_named_plot_and_labeled_pdf(self):
        plot = "A pianist arrives in an unfamiliar city and discovers a forgotten score in the concert hall."
        page = PublicMarkup(f"<h2>Plot</h2><p>{plot}</p><h2>Filming</h2><p>Additional production notes.</p>".encode())
        self.assertEqual(list(public_lookup.plot_passages(page)), [plot])
        links = PublicMarkup(b'<a href="/0001.pdf"><img alt="Cover"></a>'
                             b'<a href="/0002.pdf">Annual letter (18 May 2026)</a>', 'https://example.org')
        self.assertEqual(public_lookup.dated_pdf_links(links, "Annual letter (18 May 2026)")[0],
                         'https://example.org/0002.pdf')

    def test_exchange_uses_official_cross_rate_after_provider_timeout(self):
        feed = b'<Envelope><Cube><Cube time="2026-03-03"><Cube currency="JPY" rate="162.15"/></Cube></Cube></Envelope>'
        url = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"
        with patch.object(public_lookup, "fetch_public", side_effect=[TimeoutError(), (feed, "application/xml", url)]) as fetch:
            base, target, value, date, source, provider = public_lookup.exchange("What is the exchange rate from EUR to JPY?")
        self.assertEqual((base, target, value), ("EUR", "JPY", 162.15))
        self.assertEqual(str(date), "2026-03-03")
        self.assertEqual(source, url)
        self.assertIn("European Central Bank", provider)
        self.assertEqual(fetch.call_count, 2)

    def test_extensionless_raster_is_kept_and_inspected_with_bounded_views(self):
        from voicepi.visual import images

        buffer = io.BytesIO()
        Image.new("RGBA", (1400, 320), (25, 50, 140, 100)).save(buffer, format="PNG")
        raw = buffer.getvalue()
        for name, data, expected in (
            ("pipeline", raw, "pipeline"),
            ("sources.zip", bundle({"pipeline": raw}), "sources.zip/pipeline"),
        ):
            with patch("voicepi.extract.ocr_file", return_value=""):
                passages, issues = collection_archive(name, data)
            self.assertEqual(issues, [])
            self.assertEqual([(part.source, part.locator, part.digest) for part in passages],
                             [(expected, "original image", sha(raw))])
        with patch("voicepi.visual.IMAGE_EDGE", 256):
            previews = images(raw, ".png", 1)
        self.assertEqual(len(previews), 3)
        for preview in previews:
            self.assertTrue(preview.startswith("data:image/jpeg;base64,"))
            with Image.open(io.BytesIO(base64.b64decode(preview.partition(",")[2]))) as image:
                self.assertLessEqual(max(image.size), 256)

    def test_provider_budget_bounds_a_burst_and_releases_capacity(self):
        budget = ProviderBudget(2, window=.035)
        budget.reserve(2, time.monotonic() + .1, None)
        with self.assertRaises(BackendError):
            budget.reserve(1, time.monotonic() + .002, None)
        observed = []
        budget.reserve(2, time.monotonic() + .2, None, observed.append)
        self.assertEqual(observed, ["waiting_provider"])

    def test_mixed_archive_and_locations(self):
        package = bundle({
            "report.docx": bundle({"word/document.xml": "<document><body><p><r><t>Station 15</t></r></p></body></document>"}),
            "totals.xlsx": workbook(),
            "finance.csv": "Facility,Total\nStation 15,345\n",
            "outline.pptx": bundle({"ppt/slides/slide3.xml": "<sld><p><r><t>Reference Milestone</t></r></p></sld>"}),
            "guide.md": "# Field notes\nCalibrated using a 7-day window.",
            "method.py": "weight = 1.4",
            "unsupported.bin": b"\x02\x08",
        })
        passages, issues = collection_archive("packet.zip", package)
        self.assertEqual(len(passages), 6)
        self.assertEqual(len(issues), 1)
        self.assertTrue(any(p.locator == "slide 3" and "Milestone" in p.text for p in passages))
        self.assertTrue(any("Totals rows" in p.locator and "A2=309 [formula: =B2-C2]" in p.text for p in passages))
        self.assertTrue(any("Facility=Station 15" in p.text and p.locator == "rows 2–2" for p in passages))
        self.assertTrue(any(p.kind == "code" and p.digest for p in passages))

    def test_archive_rejects_zip_traversal(self):
        with self.assertRaises(InputError):
            collection_archive("unsafe.zip", bundle({"../escaped.txt": "ignored"}))

    def test_html_ignores_code_and_preserves_table_cells(self):
        result = visible_html(b"<script>select secret</script><table><tr><td>Jan</td><td>27</td></tr></table>")
        self.assertNotIn("secret", result)
        self.assertIn("Jan | 27", result)

    def test_read_only_database(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fixture.db"
            with sqlite3.connect(path) as db:
                db.execute("CREATE TABLE days (value INTEGER)")
                db.execute("INSERT INTO days VALUES (7)")
            db.close()
            self.assertEqual(query_database(path, "SELECT sum(value) FROM days")["rows"], [[7]])
            with self.assertRaises(InputError):
                query_database(path, "DELETE FROM days")

    def test_bounded_calculator(self):
        self.assertEqual(calculate("(1200 - 560) / 2"), 320)
        with self.assertRaises(InputError):
            calculate("open('private')")
        with self.assertRaises(InputError):
            calculate("10 ** 500")


class RetrievalTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.library = Library(self.root / "index.sqlite3")
        self.pages = self.root / "pages"
        self.pages.mkdir()
        (self.pages / "fleet__p3.md").write_text(
            "# Starfall Harbor\nStarfall Harbor handled 4,200 ships in 2023, up from the prior year.",
            encoding="utf-8",
        )
        (self.pages / "staff__p1.md").write_text("Harbor master was Lesley Carter.", encoding="utf-8")
        self.library.replace("dev", benchmark_passages(self.pages), scope="benchmark")

    def test_unique_page_ids_and_scoped_reads(self):
        results = self.library.search("dev", "How many ships did Starfall Harbor handle in 2023?")
        self.assertEqual(results[0]["id"], "fleet__p3")
        self.assertEqual(len({page["id"] for page in results}), len(results))
        self.assertEqual(self.library.read("dev", "fleet__p3")["locator"], "fleet__p3")
        with self.assertRaises(InputError):
            self.library.require("dev", "interactive")

    def test_failed_replace_is_atomic(self):
        with self.assertRaises(InputError):
            self.library.replace("dev", [], scope="benchmark")
        self.assertIn("4,200", self.library.read("dev", "fleet__p3")["text"])

    def test_valid_answer_requires_observed_substring(self):
        records = self.library.search("dev", "Starfall ships")
        for forge, approve in [(False, True), (True, True), (False, False)]:
            with self.subTest(forge=forge, approve=approve):
                engine = Answers(self.library, ScriptedHermes(forge=forge, approve=approve))
                value = engine.answer("How many ships?", Scope("", "test", False), records=records, mode="e2e")
                if forge or not approve:
                    self.assertEqual(value["answer"], UNKNOWN)
                    self.assertFalse(value["cited"])
                else:
                    self.assertEqual(value["answer"], "4,200 ships.")
                    self.assertEqual(value["cited"], ["fleet__p3"])

    def test_gold_and_web_respect_supplied_context(self):
        fake = ScriptedHermes()
        answers = Answers(self.library, fake)
        for mode in ("gold", "web"):
            with self.subTest(mode=mode):
                web = self.root / "page.html"
                web.write_text("<p>Local figures unavailable.</p>", encoding="utf-8")
                request = {
                    "mode": mode, "collection": "dev",
                    "context": [{"page_id": "other__p1", "markdown": "Local figures unavailable"}],
                    "pages": [{"path": str(web), "page_url": "https://example.com/private"}],
                }
                records = answers.benchmark_context(request, self.root, "Starfall")
                settled = answers.answer("How many ships?", Scope("", "test", False), mode=mode, records=records)
                self.assertEqual(settled["answer"], UNKNOWN)
                self.assertNotIn("4,200", str(fake.calls[-1]))
                self.assertIsNone(fake.calls[-1]["run_scope"])

    def test_role_reconciles_with_real_source_and_short_quote(self):
        scope = Scope("", "test", False)
        scope.add([supplied_record("", "Track records", "Winning bib number: 42.", kind="external")])
        draft = {"claims": [{
            "text": "Bib 42 won.", "role": "document", "supports": [{"id": "E1", "quote": "42"}],
        }]}
        checked = Answers._audit(draft, scope)
        self.assertEqual(checked[0]["role"], "external")
        draft["claims"][0].update({"text": "I ran the calculation and found 42.", "role": "computed"})
        self.assertEqual(Answers._audit(draft, scope), [])

    def test_calculation_materializes_result_with_both_original_sources(self):
        scope = Scope("fixtures", "test", False)
        scope.add([supplied_record("p1", "Counts.csv", "Units dispatched: 37."),
                   supplied_record("p2", "Weights.pdf", "Standard weight: 1.6 kg per unit.")])
        draft = {"claims": [{"text": "The shipment weighs {result} kg.", "role": "computed",
                             "calculation": {"expression": "a * b", "inputs": {
                                 "a": {"id": "E1", "value": "37", "quote": "Units dispatched: 37."},
                                 "b": {"id": "E2", "value": "1.6", "quote": "Standard weight: 1.6 kg per unit."},
                             }}}]}
        result, = Answers._audit(draft, scope)
        self.assertEqual(result["text"], "The shipment weighs 59.2 kg.")
        self.assertEqual([item["source"] for item in result["supports"]],
                         ["VoicePi calculator", "Counts.csv", "Weights.pdf"])
        draft["claims"][0]["text"] = "The shipment weighs 59.20 kilograms."
        result, = Answers._audit(draft, scope)
        self.assertEqual(result["text"], "The shipment weighs 59.2 kilograms.")
        draft["claims"][0]["calculation"]["inputs"]["b"]["value"] = "6"
        self.assertEqual(Answers._audit(draft, scope), [])
        draft["claims"][0]["calculation"]["inputs"]["b"]["value"] = "1.6"
        draft["claims"][0]["calculation"]["expression"] = "a * b + 40"
        self.assertEqual(Answers._audit(draft, scope), [])

    def test_clock_calculation_combines_evidence_and_user_assumption(self):
        scope = Scope("fixtures", "test", False)
        scope.add([supplied_record("p1", "Schedule.md", "Departure at 11:54 PM.")])
        question = "Assume transit takes 19 minutes. When does it arrive?"
        draft = {"claims": [{"text": "Arrival is {result} under that assumption.", "role": "computed",
                             "calculation": {"format": "clock", "expression": "a + b", "inputs": {
                                 "a": {"id": "E1", "value": "11:54 PM", "quote": "Departure at 11:54 PM."},
                                 "b": {"id": "question", "value": "19", "quote": "transit takes 19 minutes"},
                             }}}]}
        result, = Answers._audit(draft, scope, question)
        self.assertEqual(result["text"], "Arrival is 00:13 (+1 day) under that assumption.")
        self.assertEqual(Answers._audit(draft, scope, "Assume transit takes 17 minutes."), [])
        claim = draft["claims"][0]
        plan = claim["calculation"]
        plan["inputs"]["clock_start"] = plan["inputs"].pop("a")
        plan["expression"] = "clock_start + b"
        claim["text"] = "Arrival is 00:13 under that assumption."
        result, = Answers._audit(draft, scope, question)
        self.assertEqual(result["text"], "Arrival is 00:13 (+1 day) under that assumption.")
        claim["text"] = "Arrival is 00:19 under that assumption."
        self.assertEqual(Answers._audit(draft, scope, question), [])
        claim["text"] = "Arrival is {result} under that assumption."
        plan["inputs"]["clock_start"]["value"] = "11:54"
        self.assertEqual(Answers._audit(draft, scope, question), [])

    def test_percent_plan_applies_the_display_scale_once(self):
        scope = Scope("fixtures", "test", False)
        scope.add([supplied_record("p1", "Counts A.csv", "Location A recorded 17 returns."),
                   supplied_record("p2", "Counts B.csv", "Location B recorded 23 returns.")])
        for expression in ("a / (a + b)", "100 * a / (a + b)", "(a / (a + b)) * 100"):
            draft = {"claims": [{"text": "Location A recorded {result}% of the returns.", "role": "computed",
                                 "calculation": {"expression": expression, "format": "percent", "inputs": {
                                     "a": {"id": "E1", "value": "17", "quote": "Location A recorded 17 returns."},
                                     "b": {"id": "E2", "value": "23", "quote": "Location B recorded 23 returns."},
                                 }}}]}
            result, = Answers._audit(draft, scope)
            self.assertEqual(result["text"], "Location A recorded 42.5% of the returns.")

    def test_local_evidence_answer_retries_one_malformed_json_reply(self):
        hermes = ScriptedHermes()
        real_ask = hermes.ask
        record = supplied_record("p1", "Ship register.csv", "Starfall handled 4,200 ships in 2023.")
        with patch.object(hermes, "ask", side_effect=["The answer follows.",
                            real_ask("Answer", json.dumps({"evidence": [{**record, "evidence_id": "E1"}]})),
                            '{"approved":[0]}']) as ask:
            result = Answers(self.library, hermes).answer("How many ships?", Scope("fixture", "test", False),
                                                         records=[record])
        self.assertEqual(result["answer"], "4,200 ships.")
        self.assertEqual(ask.call_count, 3)

    def test_calculation_replans_when_a_derived_operand_is_missing_from_its_quote(self):
        records = [supplied_record("p1", "A.csv", "Location A recorded 11 orders."),
                   supplied_record("p2", "B.csv", "Location B recorded 33 orders.")]
        operands = {"a": {"id": "E1", "value": "11", "quote": "Location A recorded 11 orders."},
                    "b": {"id": "E2", "value": "33", "quote": "Location B recorded 33 orders."}}

        def draft(expression, inputs):
            return json.dumps({"status": "answered", "claims": [{"text": "Location A had {result} of the orders.",
                               "role": "computed", "calculation": {"expression": expression, "format": "percent",
                                                                     "inputs": inputs}}]})

        hermes = ScriptedHermes()
        with patch.object(hermes, "ask", side_effect=[draft("a / b", {**operands, "b": {**operands["b"], "value": "44"}}),
                            draft("a / (a + b)", operands), '{"approved":[0]}']) as ask:
            result = Answers(self.library, hermes).answer("What fraction of all orders came from A?", Scope("fixture", "test", False),
                                                         records=records)
        self.assertEqual(result["answer"], "Location A had 25% of the orders.")
        self.assertIn("rejected_calculations", json.loads(ask.call_args_list[1].args[1]))
        self.assertEqual([item["source"] for item in result["evidence"]], ["VoicePi calculator", "A.csv", "B.csv"])

    def test_markdown_quote_uses_original_line(self):
        line = "| " + chr(96) + "web" + chr(96) + " | Use the provided HTML pages. |"
        source = {"source": "ADAPTER.md", "text": "# Modes\n" + line}
        self.assertEqual(checked_quote("| web | Use the provided HTML pages. |", source), (line, line))
        self.assertIsNone(checked_quote("| web | Use the Internet. |", source))

    def test_markdown_quote_can_mix_rendered_and_literal_cells(self):
        mark = chr(96)
        line = f"| {mark}web{mark} | {mark}pages{mark}: local HTML |"
        source = {"source": "ADAPTER.md", "text": line}
        self.assertEqual(checked_quote(f"| web | {mark}pages{mark}: local HTML |", source), (line, line))

    def test_exact_original_image_receipt_strengthens_same_ocr_source(self):
        scope = Scope("", "test", False)
        source = supplied_record("", "label.png", "Calibrated torque 42 newton meters.")
        scope.add([
            {**source, "locator": "image OCR"},
            {**source, "locator": "original image inspection · position 1 · E1"},
        ])
        result = Answers._audit({"claims": [{
            "text": "The torque is 42 newton meters.", "role": "document",
            "supports": [{"id": "E1", "quote": "Calibrated torque 42 newton meters."}],
        }]}, scope)
        self.assertEqual(result[0]["supports"][0]["id"], "E2")

    def test_local_dense_finds_a_paraphrase_without_a_keyword_match(self):
        class FakeEmbeddings:
            model = "test-embedding"

            def documents(self, strings):
                return [self.vector("van" in item) for item in strings]

            def query(self, question):
                return self.vector(True)

            @staticmethod
            def vector(relevant):
                return ((1, 0) if relevant else (0, 1)) + (0,) * 254

        library = Library(self.root / "dense.sqlite3", FakeEmbeddings())
        library.replace("dense", [Passage("fleet", "page 1", "The delivery van seats six.", "van"),
                                  Passage("farm", "page 1", "Spinach takes six weeks.", "farm")],
                        scope="interactive")
        self.assertEqual(library.search("dense", "automobile seating capacity")[0]["id"], "van")


class AdapterTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.service = VoicePi(self.root / "data", ScriptedHermes())
        self.client = TestClient(TestServer(make_app(self.service, self.root)))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)

    async def test_benchmark_http_contract(self):
        pages = self.root / "pack"
        pages.mkdir()
        (pages / "test__p1.md").write_text("Starfall Harbor handled 4,200 ships in 2023.", encoding="utf-8")
        healthy = await (await self.client.get("/health")).json()
        self.assertTrue(healthy["ok"])
        ingest = await self.client.post("/ingest", json={"collection": "dev", "dir": str(pages)})
        self.assertEqual(await ingest.json(), {"ok": True, "pages": 1})
        result = await self.client.post("/retrieve", json={"collection": "dev", "question": "ships", "k": 10})
        self.assertEqual(await result.json(), {"pages": ["test__p1"]})
        answer = await self.client.post("/answer", json={"mode": "e2e", "collection": "dev", "question": "ships"})
        self.assertEqual(await answer.json(), {"answer": "4,200 ships.", "cited": ["test__p1"]})
        denied = await self.client.post("/internal/tool", json={})
        self.assertEqual(denied.status, 403)

    async def test_selected_archive_answers_without_document_names(self):
        from reportlab.pdfgen.canvas import Canvas

        chart = io.BytesIO()
        page = Canvas(chart)
        page.drawString(40, 740, "University of Northbridge")
        page.drawString(40, 720, "Chancellor")
        page.drawString(40, 700, "Dr. Lina Cruz")
        page.save()

        collection = self.service.upload("Field pack.zip", bundle({
            "leadership.pdf": chart.getvalue(),
            "records.md": "007 · Pine Market [SHP-1172]\nHours 24/7 · POS lanes 4\n",
            "harbor.md": "Starfall Harbor handled 4,200 ships in 2023.",
        }))["id"]
        prompts = (
            ("Who is the university chancellor?", "Dr. Lina Cruz", "leadership.pdf"),
            ("How many POS lanes does 7-Eleven store SHP-1172 have?", "4", "records.md"),
            ("How many ships did Starfall Harbor handle?", "4,200 ships", "harbor.md"),
        )
        with patch.object(self.service, "_planned_public_reply", side_effect=AssertionError("Searched the web first")):
            for question, expected, filename in prompts:
                job_id = self.service.start({"question": question, "conversation": "implicit-source",
                                             "collection": collection, "allow_web": True})
                job = self.service.get_job(job_id, "implicit-source")
                deadline = time.monotonic() + 5
                while not job.elapsed and time.monotonic() < deadline:
                    await asyncio.sleep(.01)
                self.assertEqual(job.stage, "completed", job.error)
                self.assertIn(expected, job.result["answer"])
                self.assertTrue(any(item["source"].endswith(filename) for item in job.result["evidence"]))

    async def test_selected_archive_does_not_search_the_web_for_missing_facts(self):
        collection = self.service.upload("Field notes.zip", bundle({"survey.md": "The survey recorded no attendance figures."}))["id"]
        request = {"conversation": "source-priority", "collection": collection, "allow_web": True}

        async def answer(question):
            job_id = self.service.start({**request, "question": question})
            job = self.service.get_job(job_id, request["conversation"])
            deadline = time.monotonic() + 5
            while not job.elapsed and time.monotonic() < deadline:
                await asyncio.sleep(.01)
            self.assertEqual(job.stage, "completed", job.error)
            return job

        with patch.object(self.service, "_planned_public_reply", side_effect=AssertionError("Planned a web search")), \
                patch.object(self.service, "_requested_web", side_effect=AssertionError("Opened web sources")), \
                patch.object(self.service, "_implicit_public_reply", side_effect=AssertionError("Used a public lookup")):
            local = await answer("Tell me about the town's attendance totals.")
        self.assertFalse(local.scope.allow_web)
        self.assertEqual(local.result["status"], "unknown")

        with patch.object(self.service, "_implicit_public_reply", return_value=Answers._empty("answered", "Live reference rate.")) as lookup:
            public = await answer("What is the latest exchange rate from EUR to JPY?")
        self.assertTrue(public.scope.allow_web)
        lookup.assert_called_once()

    async def test_archive_subject_match_does_not_narrow_a_cross_file_calculation(self):
        from voicepi.runtime import Turn

        collection = self.service.upload("Inspection folder.zip", bundle({
            "West yard.md": "West yard completed 37 repairs.",
            "Second ledger.md": "The eastern yard completed 63 repairs.",
        }))["id"]
        scope = Scope(collection, "cross-file", False)
        turn = Turn("What percentage of combined repairs did West yard complete?", scope.owner, scope)
        with patch.object(self.service, "_answer_uploaded_members", return_value=Answers._empty("unknown", UNKNOWN)):
            self.assertIsNone(self.service._selected_archive_reply(turn, lambda _: None, "test", []))
        records = self.service.search(scope, turn.question, 7)
        self.assertEqual({Path(item["source"]).name for item in records}, {"West yard.md", "Second ledger.md"})

    async def test_spoken_fragment_does_not_supersede_an_active_question(self):
        from voicepi.runtime import Turn

        conversation = "working-microphone"
        previous = Turn("Compare the two documents", conversation, Scope("", conversation, False))
        self.service.jobs["active"] = previous
        self.service.current[conversation] = "active"
        with patch.object(self.service, "_work"):
            self.assertIsNone(self.service.start({"question": "baguette", "conversation": conversation},
                                                 origin="microphone_transcript"))
            self.assertFalse(previous.scope.stop.is_set())
            self.assertEqual(self.service.current[conversation], "active")
            new = self.service.start({"question": "What is the direct prerequisite for AI 306?",
                                      "conversation": conversation}, origin="microphone_transcript")
            self.assertEqual(self.service.current[conversation], new)
            self.assertTrue(previous.scope.stop.is_set())

    async def test_github_reviewer_saves_verified_sources_and_opens_sandboxed_html(self):
        from deploy.verify_pi import pdf
        from voicepi.reviewer import reviewer_request

        lesson = pdf("Autoencoder reconstruction loss")
        code = json.dumps({"cells": [{"cell_type": "code", "source": ["def reconstruction_loss():\n", "    pass\n"]}]}).encode()
        commit = "a" * 40
        repo = "teacher/course"
        index_url = f"https://github.com/{repo}/blob/{commit}/README.md"
        catalog = b"| Autoencoder | [Slides](notes.pdf) | [Notebook](lab.ipynb) |"
        index = {"raw": catalog, "url": index_url, "commit": commit}
        question = (f"Go to https://github.com/{repo} to download the notes and code on Autoencoder. "
                    "Generate a complete reviewer with formula derivations and open the reviewer.")
        spoken = reviewer_request("Go to GitHub of Someone Else in order to download the notes and code on Autoencoder (AE), Variational Autoencoder (VAE), and Flow Matching. Generate a reviewer.")
        self.assertEqual(spoken.owner, "Someone Else")
        self.assertEqual(spoken.topics, ("Autoencoders", "Variational autoencoders", "Flow matching"))

        def fetch(url, **opts):
            self.assertTrue(url.startswith(f"https://raw.githubusercontent.com/{repo}/{commit}/"))
            if url.endswith("notes.pdf"):
                return lesson, "application/pdf", url
            return code, "application/json", url

        with patch("voicepi.reviewer.github_source", return_value=index), \
             patch("voicepi.reviewer.fetch_public", side_effect=fetch), \
             patch.object(self.service.hermes, "ask", side_effect=BackendError("model unavailable")) as model:
            started = await self.client.post("/api/turn", json={"question": question, "conversation": "owner", "allow_web": True})
            turn_id = (await started.json())["id"]
            for _ in range(150):
                response = await self.client.get(f"/api/jobs/{turn_id}", headers={"X-Conversation": "owner"})
                turn = await response.json()
                if turn["stage"] in {"completed", "failed"}:
                    break
                await asyncio.sleep(.01)
        model.assert_not_called()
        self.assertEqual(turn["stage"], "completed", turn)
        result = turn["result"]
        self.assertEqual(result["study_review"]["source_files"], 2)
        self.assertEqual(result["study_review"]["worked_topics"], [])
        guide, sources = result["artifacts"]
        preview = await self.client.get(guide["preview_url"])
        self.assertEqual(preview.status, 200)
        self.assertIn("sandbox", preview.headers["Content-Security-Policy"])
        guide_text = await preview.text()
        self.assertIn("reconstruction_loss", guide_text)
        self.assertNotIn("Linear bottleneck and PCA", guide_text)
        download = await self.client.get(guide["url"])
        self.assertIn("attachment", download.headers["Content-Disposition"])
        source_download = await self.client.get(sources["url"])
        with zipfile.ZipFile(io.BytesIO(await source_download.read())) as archive:
            manifest = json.loads(archive.read("sources.json"))
            self.assertEqual(manifest["commit"], commit)
            self.assertEqual(len(manifest["files"]), 3)
            self.assertTrue(all(sha(archive.read(item["path"])) == item["sha256"] for item in manifest["files"]))

    async def test_reviewer_resolves_spoken_owner_and_resumes_after_clarification(self):
        from voicepi.reviewer import owner_login

        commit = "c" * 40
        repo = "roatienza/Deep-Learning-Experiments"
        catalog = {"raw": b"| Autoencoder | [Code](experiment.py) |",
                   "url": f"https://github.com/{repo}/blob/{commit}/README.md", "commit": commit}
        original = ("Go to the GitHub of {} in order to download the notes and code on Autoencoder AE. "
                    "Generate a complete reviewer with formula derivations and open the reviewer.")
        include_variant = True

        def github_api(endpoint, **params):
            if endpoint == "search/users":
                query = params["q"]
                if query == "Rowel Atienza in:fullname" or (query == "atienza in:fullname" and include_variant):
                    return {"items": [{"login": "roatienza"}, {"login": "atienzajane"}]}
                return {"items": []}
            if endpoint == "users/roatienza":
                return {"name": "Rowel Atienza"}
            if endpoint == "users/atienzajane":
                return {"name": "Jane Atienza"}
            if endpoint == "search/repositories":
                self.assertIn("user:roatienza", params["q"])
                return {"items": [{"full_name": repo}, {"full_name": "another/Deep-Learning-Experiments"}]}
            self.fail(f"Unexpected GitHub request: {endpoint}")

        async def ask(question, conversation):
            response = await self.client.post("/api/turn", json={
                "question": question, "conversation": conversation, "allow_web": True,
            })
            job = (await response.json())["id"]
            for _ in range(150):
                response = await self.client.get(f"/api/jobs/{job}", headers={"X-Conversation": conversation})
                settled = await response.json()
                if settled["stage"] in {"completed", "failed"}:
                    self.assertEqual(settled["stage"], "completed", settled)
                    return settled["result"]
                await asyncio.sleep(.01)
            self.fail("Reviewer did not settle")

        with patch("voicepi.reviewer.api", side_effect=github_api) as calls, \
             patch("voicepi.reviewer.github_source", return_value=catalog), \
             patch("voicepi.reviewer.fetch_public", return_value=(b"print(1)", "text/plain", "")), \
             patch.object(self.service.hermes, "ask", side_effect=BackendError("model unavailable")) as model:
            for variant in ("Rowell Atienza", "Ruella Atienza"):
                result = await ask(original.format(variant), variant)
                self.assertEqual(result["status"], "answered", (variant, result))
                self.assertEqual(result["study_review"]["repository"], repo)
            include_variant = False
            self.assertEqual((await ask(original.format("Ruella Atienza"), "owner"))["status"], "clarification")
            self.assertEqual((await ask("I will repeat the request.", "owner"))["status"], "local")
            result = await ask("GitHub of Rowel Atienza deep learning experiments repository", "owner")
            self.assertEqual(result["study_review"]["topics"], ["Autoencoders"])
            self.assertIn("preview_url", result["artifacts"][0])
            calls.assert_any_call("search/repositories", q='user:roatienza "deep learning experiments" in:name', per_page=5)
            self.assertEqual((await ask(original.format("Rowell Atienza"), "link"))["status"], "clarification")
            result = await ask(f"https://github.com/{repo}", "link")
            self.assertEqual(result["study_review"]["repository"], repo)
            model.assert_not_called()

        with patch("voicepi.reviewer.api", side_effect=[
            {"items": []}, {"items": [{"login": "rbaker"}, {"login": "rbbaker"}]},
            {"name": "Rolla Baker"}, {"name": "Ruelle Baker"},
        ]):
            self.assertEqual(owner_login("Rella Baker"), "")

    async def test_reviewer_refetches_files_from_a_verified_pin_during_github_limit(self):
        repo = "mpatel/course"
        commit = "d" * 40
        url = f"https://github.com/{repo}/blob/{commit}/README.md"
        catalog = b"| Autoencoder | [Code](model.py) |"
        question = ("Go to the GitHub of {} to download the notes and code on Autoencoder. "
                    "Generate a reviewer and open it.")
        receipt = {"status":"answered", "question":question.format("Marian Patel"),
                   "study_review":{"repository":repo,"commit":commit},
                   "evidence":[{"url":url,"locator":"pinned README and source bundle manifest","digest":sha(catalog)}]}

        async def ask(name):
            response = await self.client.post("/api/turn", json={"question":question.format(name),
                                                               "conversation":"catalog-recovery","allow_web":True})
            identity = (await response.json())["id"]
            for _ in range(150):
                poll = await self.client.get(f"/api/jobs/{identity}", headers={"X-Conversation":"catalog-recovery"})
                job = await poll.json()
                if job["stage"] in {"completed","failed"}:
                    self.assertEqual(job["stage"], "completed", job)
                    return job["result"]
                await asyncio.sleep(.01)
            self.fail("Reviewer did not settle")

        self.service.receipts.write_text(json.dumps(receipt) + "\n", encoding="utf-8")
        index = {"raw":catalog,"commit":commit,"url":url}
        with patch("voicepi.runtime.lookup_reviewer", side_effect=InputError("Public source returned HTTP 403")), \
             patch("voicepi.reviewer.github_source", return_value=index) as pin, \
             patch("voicepi.reviewer.fetch_public", return_value=(b"print(1)", "text/plain", "")) as file:
            result = await ask("Maryan Patel")
            self.assertEqual(result["status"], "answered", result)
            self.assertEqual(result["study_review"]["catalog_method"], "verified_previous_pin")
            pin.assert_called_once_with(repo, "README.md", commit)
            file.assert_called_once_with(f"https://raw.githubusercontent.com/{repo}/{commit}/model.py", limit=16 * 1024 * 1024)
            self.assertEqual((await ask("Unknown Teacher"))["status"], "blocked")
            index["raw"] = b"different catalog"
            mismatch = await ask("Marian Patel")
            self.assertEqual(mismatch["status"], "blocked")
            self.assertIn("checksum", mismatch["answer"])
            self.assertEqual(mismatch["artifacts"], [])
            file.assert_called_once()

    async def test_study_followups_build_diagrams_run_notebook_and_query_arxiv(self):
        from base64 import b64encode
        from voicepi.study_experiments import model_code

        source = "\n\n".join(f"class {name}(nn.Module):\n    pass" for name in ("Encoder", "Decoder", "Autoencoder"))
        notebook = json.dumps({"cells":[{"cell_type":"code","source":"!pip install unreviewed"},
                                        {"cell_type":"code","source":source}]}).encode()
        self.assertIn("class Autoencoder", model_code(notebook))
        self.assertNotIn("unreviewed", model_code(notebook))
        commit = "1" * 40
        url = f"https://github.com/course/test/blob/{commit}/README.md"
        lab = f"https://github.com/course/test/blob/{commit}/model.ipynb"
        catalog = f"| Autoencoder | [Lab]({lab}) |".encode()
        pixel = b64encode(bytes(28 * 28)).decode()
        measured = {"before":0.2,"after":0.07,"train":512,"test":128,"epochs":2,"torch":"fixture",
                    "latent":[2],"examples":[(pixel,pixel)] * 6}

        async def ask(question, owner="owner", allow_python=True):
            response = await self.client.post("/api/turn", json={"question":question,"conversation":owner,
                "allow_web":True,"allow_python":allow_python})
            identity = (await response.json())["id"]
            for _ in range(120):
                poll = await self.client.get(f"/api/jobs/{identity}", headers={"X-Conversation":owner})
                job = await poll.json()
                if job["stage"] in {"completed", "failed"}:
                    break
                await asyncio.sleep(.01)
            self.assertEqual(job["stage"], "completed", job)
            return job["result"]

        with patch("voicepi.reviewer.github_source", return_value={"raw":catalog,"url":url,"commit":commit}), \
             patch("voicepi.reviewer.fetch_public", return_value=(notebook,"application/json",lab)), \
             patch("voicepi.runtime.run_autoencoder", return_value=({"url":lab,"path":"model.ipynb","sha256":sha(notebook)}, [], measured)) as runner, \
             patch("voicepi.runtime.latest_papers", return_value=([{"title":"Topic A","url":"https://arxiv.org/abs/2503.00001",
                         "date":"2025-03-01","abstract":"Diffusion models"}], "2026-12-03T00:00:00+00:00")) as feed, \
             patch.object(self.service.hermes, "ask", side_effect=BackendError("offline")) as model:
            self.assertEqual((await ask("Create a reviewer from https://github.com/course/test covering Autoencoder."))["status"], "answered")
            first = await ask("Generate infographics/visual diagrams for each topic.")
            self.assertEqual(first["study_diagrams"], ["Autoencoders"])
            preview = await self.client.get(first["artifacts"][0]["preview_url"])
            self.assertIn(lab, await preview.text())
            self.assertEqual((await ask("Generate diagrams for each topic.", owner="other"))["status"], "clarification")
            self.assertEqual((await ask("Run the code for autoencoder.", allow_python=False))["status"], "blocked")
            results = await ask("Run the code for autoencoder. Show me the results.")
            self.assertEqual(results["study_experiment"]["after"], 0.07)
            self.assertEqual(results["evidence"][1]["kind"], "computed")
            report = await self.client.get(results["artifacts"][0]["preview_url"])
            self.assertEqual((await report.text()).count("data:image/png;base64,"), 12)
            runner.assert_called_once()
            papers = await ask("What are the most current papers in arXiv on Diffusion models?")
            self.assertEqual(papers["links"][0]["url"], "https://arxiv.org/abs/2503.00001")
            feed.assert_called_once_with("Diffusion models")
            model.assert_not_called()

    async def test_arxiv_alias_and_named_pdf_followups_use_the_original_paper(self):
        from deploy.verify_pi import pdf
        from voicepi.arxiv import arxiv_request, title_matches
        from voicepi.web_context import WebSource
        from voicepi.web_documents import PublicDocument

        alias = "What are the most current papers in Archive? on diffusion models."
        self.assertEqual(arxiv_request(alias), "diffusion models")
        self.assertIsNone(arxiv_request("What are the latest papers in the saved ZIP archive?"))
        self.assertIsNone(arxiv_request("Search in the local archive for papers about diffusion."))
        title = "WD-Mamba: A W-Mamba Diffusion Model for Enhancing Image Synthesis"
        abs_url = "https://arxiv.org/abs/2503.00002v1"
        pdf_url = "https://arxiv.org/pdf/2503.00002v1"
        source = {"title":title, "url":abs_url, "date":"2025-03-01", "abstract":"Fixture abstract",
                  "authors":("Jane Fixture", "A. Evidence")}
        distractor = {**source, "title":"Comparative Image Models: Enhancing Image Synthesis with Stable Diffusion",
                      "url":"https://arxiv.org/abs/2503.00003v1"}
        rival = WebSource("Evaluating A-W-Mamba Diffusion Models", distractor["url"])
        observed = WebSource(title, abs_url)
        self.assertEqual(title_matches("AWMamba", [observed, rival]), [observed, rival])
        self.assertEqual(title_matches("WMamb", [observed]), [])
        raw = pdf(title + ") Tj 0 -25 Td (ABSTRACT) Tj 0 -25 Td ("
                  "The research considers the computational cost of modeling images at high spatial resolution. "
                  "The authors introduce a new architecture with separate processing blocks for local and global features. "
                  "Their experimental comparison measures image quality and model performance against previous published approaches. "
                  "The evaluated configurations show improvements on the image datasets under the stated experimental conditions.")
        document = PublicDocument(pdf_url, "application/pdf", raw, ".pdf", title, "", None)

        async def ask(question, *, allow_web=True):
            response = await self.client.post("/api/turn", json={"question":question, "conversation":"arxiv-study",
                                                               "allow_web":allow_web})
            identity = (await response.json())["id"]
            for _ in range(150):
                poll = await self.client.get(f"/api/jobs/{identity}", headers={"X-Conversation":"arxiv-study"})
                job = await poll.json()
                if job["stage"] in {"completed", "failed"}:
                    self.assertEqual(job["stage"], "completed", job)
                    return job["result"]
                await asyncio.sleep(.01)
            self.fail("arXiv request did not settle")

        now = "2026-12-03T00:00:00+00:00"
        with patch("voicepi.runtime.latest_papers", side_effect=[([distractor, source], now), ([distractor], now)]), \
             patch("voicepi.runtime.PublicDocument.fetch", return_value=document) as fetch, \
             patch("voicepi.runtime.find_paper_titles", return_value=[distractor, source]) as search, \
             patch.object(self.service.hermes, "ask", side_effect=BackendError("offline")) as model:
            self.assertEqual((await ask(alias))["arxiv_lookup"]["papers"][1]["url"], abs_url)
            summary = await ask("Give me a summary of the AW Mamba Diffusion model for enhancing image synthesis paper.")
            self.assertEqual(summary["status"], "answered", summary)
            self.assertEqual(summary["summary_method"], "extractive")
            self.assertTrue(all(item["url"] == pdf_url and item["locator"] == "page 1" for item in summary["evidence"]))
            self.assertEqual(summary["artifacts"], [])
            question = "Download the paper AWMamba diffusion model for enhancing image synthesis and give me a summary."
            both = await ask(question)
            self.assertEqual(both["status"], "answered", both)
            self.assertEqual(both["arxiv_paper"]["sha256"], sha(raw))
            self.assertEqual(both["summary_method"], "extractive")
            self.assertIn("Key points", both["answer"])
            saved = both["artifacts"][0]
            self.assertTrue(saved["name"].endswith(".pdf"))
            download = await self.client.get(saved["url"])
            self.assertEqual(await download.read(), raw)
            byline = await ask("Who is the author of that paper?")
            self.assertIn("Jane Fixture, A. Evidence", byline["answer"])
            self.assertEqual(byline["evidence"][0]["url"], abs_url)
            visual = await ask("Create an infographic based on that paper.")
            self.assertEqual(visual["evidence"][0]["url"], pdf_url)
            self.assertEqual(visual["arxiv_paper"]["sha256"], sha(raw))
            for short in ("Summarize AW-Mamba.", "paper", "Summarize the AW Mamba paper."):
                answer = await ask(short)
                self.assertEqual(answer["status"], "answered", answer)
                self.assertEqual(answer["arxiv_paper"]["pdf_url"], pdf_url)
            spoken_download = "Download A.W. Mamba diffusion model paper and summarize it. Read the summary for me."
            brief = await ask(spoken_download)
            self.assertEqual(brief["arxiv_paper"]["sha256"], sha(raw))
            self.assertEqual(brief["summary_method"], "extractive")
            self.assertTrue(brief["artifacts"][0]["name"].endswith(".pdf"))
            self.assertEqual((await ask("Summarize the Mambara paper."))["status"], "clarification")
            self.assertEqual((await ask("Summarize the second paper."))["arxiv_paper"]["pdf_url"], pdf_url)
            self.assertEqual((await ask(question, allow_web=False))["status"], "blocked")
            search.assert_not_called()
            self.assertEqual((await ask(alias))["arxiv_lookup"]["papers"][0]["url"], distractor["url"])
            moved = await ask(question)
            self.assertEqual(moved["arxiv_paper"]["pdf_url"], pdf_url)
            self.assertEqual(fetch.call_count, 3)
            self.assertTrue(all(call.args[0] == pdf_url for call in fetch.call_args_list))
            search.assert_called_once()
            model.assert_not_called()

    async def test_saved_archive_research_followups_use_files_and_literature(self):
        from deploy.verify_pi import pdf

        deck = bundle({"ppt/slides/slide1.xml": "<sld><p><r><t>Study overview</t></r></p></sld>"})
        payload = bundle({
            "papers/Final paper.pdf": pdf("A Predictive Maintenance Study) Tj 0 -25 Td (Alice Baker and Robert Chen) Tj 0 -25 Td (Abstract--The study focuses on one held-out engine for maintenance prediction. Results show that Ridge achieves the lowest maintenance decision cost."),
            "slides/Graphical Abstract.pptx": deck,
            "results/loeo_all_results.csv": "Condition,Model,Heldout_Unit,RMSE,Cost\nCycle,Ridge,1,10,20\nCycle,Ridge,2,12,40\nCycle,Forest,1,20,60",
            "results/loeo_significance_tests.csv": "Comparison,Metric,p_value\nRidge vs Forest,RMSE,\n",
        })
        target = "https://example.com/study.zip"
        doi = "https://doi.org/10.1234/related"

        def fetch(url, **kwargs):
            kwargs["output"].write(payload)
            return len(payload), "application/zip", url

        async def request(question):
            response = await self.client.post("/api/turn", json={"conversation": "owner", "question": question, "allow_web": True})
            identity = (await response.json())["id"]
            for _ in range(120):
                progress = await self.client.get(f"/api/jobs/{identity}", headers={"X-Conversation": "owner"})
                job = await progress.json()
                if job["stage"] in {"completed", "failed"}:
                    break
                await asyncio.sleep(.01)
            self.assertEqual(job["stage"], "completed", job)
            return job["result"]

        remote = supplied_record("", "Related engine study", "Related engine study (2025)", kind="external", url=doi)
        with patch("voicepi.archive.fetch_public", side_effect=fetch), \
             patch("voicepi.runtime.literature", return_value=[remote]), \
             patch.object(self.service.hermes, "ask", side_effect=BackendError("model unavailable")):
            saved = await request(f"Download and extract the ZIP from {target}.")
            self.assertEqual(len(saved["archive"]["extracted_members"]), 4)
            slides = await request("Show me the Graphical Abstract PowerPoint.")
            self.assertEqual(slides["presentation"]["text_slides"], 1)
            self.assertEqual(await (await self.client.get(slides["artifacts"][0]["url"])).read(), deck)
            authors = await request("Who are the authors of the final paper?")
            self.assertIn("Alice Baker and Robert Chen", authors["answer"])
            self.assertEqual(authors["evidence"][0]["locator"], "page 1")
            results = await request("Give me a summary of the results of the study.")
            self.assertIn("11.00", results["answer"])
            self.assertTrue(any(item["kind"] == "computed" for item in results["evidence"]))
            chart = await request("Create an infographic based on the leloeo all results CSV.")
            html = await (await self.client.get(chart["artifacts"][0]["url"])).text()
            self.assertIn("11.00", html)
            self.assertIn("loeo_all_results.csv", html)
            significance = await request("How significant is this study?")
            self.assertIn("blank p-values", significance["answer"])
            related = await request("What are the other papers? published regarding the topic?")
            self.assertEqual(related["links"][0]["url"], doi)
            research = await request("Based on the final paper and all the other files and research on the web, what are possible research paths?")
            self.assertIn("2 held-out units", research["answer"])
            self.assertTrue(any(item.get("archive_member") for item in research["evidence"]))
            self.assertTrue(any(item.get("url") == doi for item in research["evidence"]))

    async def test_upload_chat_receipt_and_turn_ownership(self):
        upload = await self.client.post(
            "/api/upload", headers={"X-Filename": "facts.md"},
            data=b"Starfall Harbor handled 4,200 ships in 2023.",
        )
        self.assertEqual(upload.status, 201)
        collection = (await upload.json())["id"]
        started = await self.client.post("/api/turn", json={
            "collection": collection, "conversation": "owner", "question": "How many ships?",
        })
        self.assertEqual(started.status, 202)
        job = (await started.json())["id"]
        forbidden = await self.client.get(f"/api/jobs/{job}", headers={"X-Conversation": "other"})
        self.assertEqual(forbidden.status, 400)
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            observed = await self.client.get(f"/api/jobs/{job}", headers={"X-Conversation": "owner"})
            data = await observed.json()
            if data["stage"] == "completed":
                break
            await asyncio.sleep(.01)
        self.assertEqual(data["result"]["answer"], "4,200 ships.")
        self.assertIn("facts.md", self.service.receipts.read_text(encoding="utf-8"))

    async def test_removing_an_upload_clears_only_its_copy_and_search_index(self):
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as bundle:
            bundle.writestr("sample.md", "The blue warehouse received 340 parcels.")
        upload = await self.client.post("/api/upload", headers={"X-Filename": "sample.zip"}, data=archive.getvalue())
        self.assertEqual(upload.status, 201)
        selected = (await upload.json())["id"]
        other = self.service.upload("retained.md", b"The red warehouse received 240 parcels.")["id"]
        endpoint = f"/api/sources/{selected}"

        remote = await self.client.delete(endpoint, headers={"Origin": "https://example.com"})
        self.assertEqual(remote.status, 403)
        with patch.object(self.service.library, "remove", side_effect=OSError("temporary failure")):
            self.assertEqual((await self.client.delete(endpoint)).status, 422)
        self.assertTrue((self.service.uploads / selected / "input").exists())
        self.assertTrue(self.service.library.search(selected, "blue warehouse"))

        self.assertEqual((await self.client.delete(endpoint)).status, 204)
        self.assertFalse((self.service.uploads / selected).exists())
        self.assertFalse((self.service.uploads / (".removing-" + selected)).exists())
        self.assertEqual(self.service.library.search(selected, "blue warehouse"), [])
        self.assertEqual(self.service.library.opening(selected, 1), [])
        with patch.object(self.service.hermes, "request", return_value={"ok": True}, create=True):
            status = await (await self.client.get("/api/status")).json()
        self.assertEqual([source["id"] for source in status["sources"]], [other])
        self.assertTrue(self.service.library.search(other, "red warehouse"))
        turn = await self.client.post("/api/turn", json={
            "collection": selected, "conversation": "owner", "question": "How many parcels?",
        })
        self.assertEqual(turn.status, 400)

    async def test_local_zip_search_lists_disk_copy_without_substituting_upload(self):
        from voicepi.runtime import Turn
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as bundle:
            bundle.writestr("flight.md", "The albatross migrated across the North Pacific.")
        filename = "Coastal Field Study.zip"
        collection = self.service.upload(filename, archive.getvalue())["id"]
        directory = self.root / "Documents" / "Research"
        directory.mkdir(parents=True)
        self.service.references.roots = (self.root / "Documents",)
        question = (f"Search the Pi's Documents folder and its subfolders for {filename}. "
                    "Use the local copy directly. Tell me its full path and list the files inside.")
        turn = Turn(question, "test", Scope(collection, "test", False))
        with patch("pathlib.Path.home", return_value=self.root):
            missing = self.service._selected_archive_reply(turn, lambda _: None, "test", [])
            self.assertEqual(missing["status"], "unknown")
            path = directory / filename
            path.write_bytes(archive.getvalue())
            found = self.service._selected_archive_reply(turn, lambda _: None, "test", [])
        self.assertEqual(found["archive"]["local_path"], str(path))
        self.assertEqual(found["archive"]["extracted_members"], ["flight.md"])
        self.assertFalse(found["archive"]["uploaded"])
        self.assertEqual([item["id"] for item in self.service.collections()], [collection])

    async def test_peer_chart_comparison_routes_to_official_sources_without_a_web_keyword(self):
        from threading import Event

        from test_organization import science_chart
        from voicepi.academic_web import read_sources
        from voicepi.runtime import Turn

        uploaded = self.service.upload("Orgn Chart.pdf", science_chart())
        question = "Compare the organization chart with similar universities to see if it is overstaffed."
        turn = Turn(question, "test", Scope(uploaded["id"], "test", True))
        with patch.object(self.service, "_answer_with_university_sources", return_value={"status": "answered"}) as search:
            self.assertEqual(self.service._organization_reply(turn, lambda _: None), {"status": "answered"})
            self.assertIsNotNone(search.call_args.kwargs["chart"])
            self.assertIn("Marine Science", search.call_args.args[3][0])
            turn.question += " Use only the uploaded files."
            self.assertTrue(self.service._organization_reply(turn, lambda _: None)["organization_chart"])
            self.assertEqual(search.call_count, 1)

        first = "https://example.edu/about"
        peer = "https://example.edu/marine-faculty/leadership"
        published = {"url": peer, "text": "Department Chair of Marine Science"}
        with (
            patch("voicepi.academic_web.search", return_value=[first, peer]),
            patch("voicepi.academic_web.evidence_for_public_page", side_effect=[[], [published]]) as fetch,
        ):
            self.assertEqual(read_sources(["marine science leadership"], question, Event(), staffing=True), [published])
            self.assertEqual([args.args[0] for args in fetch.call_args_list], [first, peer])
        with (
            patch("voicepi.academic_web.search", return_value=[]),
            patch("voicepi.academic_web.evidence_for_public_page") as fetch,
        ):
            self.assertEqual(read_sources(["computing artificial intelligence leadership"], question, Event(), staffing=True), [])
            fetch.assert_not_called()

    async def test_compound_local_request_uses_existing_folder_and_keeps_independent_tasks(self):
        from test_organization import science_chart
        from voicepi.answer import Answers

        root = self.root / "Documents"
        folder = root / "Research" / "Coastal"
        folder.mkdir(parents=True)
        (folder / "org chart.pdf").write_bytes(science_chart())
        self.service.folders["Documents"] = root
        question = ("Search the Pi's Documents folder and its subfolders for Coastal Documents.zip. "
                    "Compare the organizational chart with similar universities."
                    "Search arXiv for research on estuaries.")
        with patch.object(self.service, "_answer_with_university_sources",
                          return_value=Answers._empty("answered", "Verified peer roles.")) as peers, \
                patch.object(self.service, "_arxiv_papers_reply",
                             return_value=Answers._empty("answered", "Verified estuary research.")) as papers:
            job_id = self.service.start({"question": question, "conversation": "same", "allow_web": True})
            turn = self.service.get_job(job_id, "same")
            deadline = time.monotonic() + 5
            while not turn.elapsed and time.monotonic() < deadline:
                await asyncio.sleep(.01)
        self.assertEqual(turn.stage, "completed", turn.error)
        self.assertEqual(turn.result["status"], "answered")
        self.assertEqual(turn.result["inventory"]["path"], str(folder))
        self.assertIn("couldn't find Coastal Documents.zip", turn.result["answer"])
        self.assertIn("Verified peer roles.", turn.result["answer"])
        self.assertIn("Verified estuary research.", turn.result["answer"])
        self.assertTrue(peers.call_args.kwargs["chart"].nodes)
        self.assertEqual(papers.call_args.args[2], "estuaries")
        self.assertEqual(self.service.collections(), [])
        follow = self.service.start({"question": "Identify the department chairs in the organization chart.", "conversation": "same"})
        next_turn = self.service.get_job(follow, "same")
        self.assertEqual(next_turn.scope.local_source, folder)
        deadline = time.monotonic() + 5
        while not next_turn.elapsed and time.monotonic() < deadline:
            await asyncio.sleep(.01)
        self.assertEqual(next_turn.stage, "completed", next_turn.error)
        self.assertTrue(next_turn.result["organization_chart"])

    async def test_local_home_bm25_uses_named_sources_without_upload_or_semantic_search(self):
        from voicepi.runtime import Turn

        folder = self.root / "Field Notes"
        folder.mkdir()
        (folder / "birds.md").write_text("Transect Delta counted 731 Arctic terns.", encoding="utf-8")
        unrelated = self.root / "Documents" / folder.name
        unrelated.mkdir(parents=True)
        (unrelated / "birds.md").write_text("Transect Delta counted 202 Arctic terns.", encoding="utf-8")
        self.service.folders["Home"] = self.root
        scope = Scope("", "test-bm25", False)
        turn = Turn("Search the Pi's home directory for the Field Notes folder. Use BM25.\n"
                    "1. birds.md :: How many Arctic terns did Transect Delta count?", scope.owner, scope)

        def answer(_, scope, *, records, **options):
            self.assertEqual(len(records), 1)
            self.assertIn("731 Arctic terns", records[0]["text"])
            citation = scope.add(records)[0]
            result = Answers._empty("answered", "731 terns.")
            result["evidence"] = [citation]
            result["claims"] = [{"text": "731 terns.", "sources": [citation["evidence_id"]]}]
            return result

        with patch.object(self.service.answers, "answer", side_effect=answer), \
                patch.object(self.service.references.library, "_semantic", side_effect=AssertionError("Semantic retrieval ran")):
            result = self.service._local_source_workflow(turn, lambda _: None, "test", [])
        self.assertEqual(result["inventory"]["path"], str(folder))
        self.assertEqual(result["tables"][0]["rows"][0][1], "731 terns.")
        self.assertEqual(result["retrieval"]["method"], "fts5_bm25")
        self.assertFalse(result["retrieval"]["semantic"])
        self.assertEqual(self.service.collections(), [])

        async def send(question, *, web):
            job_id = self.service.start({"question": question, "conversation": "scope-switch", "allow_web": web})
            job = self.service.get_job(job_id, "scope-switch")
            deadline = time.monotonic() + 5
            while not job.elapsed and time.monotonic() < deadline:
                await asyncio.sleep(.01)
            self.assertEqual(job.stage, "completed", job.error)
            return job

        with patch.object(self.service.answers, "answer", side_effect=answer), \
                patch.object(public_lookup, "discover", side_effect=AssertionError("Local BM25 attempted public search")):
            await send(turn.question, web=False)
        with patch.object(self.service, "_answer_local_contents", side_effect=AssertionError("Local folder intercepted FX")), \
                patch.object(public_lookup, "exchange", return_value=("EUR", "JPY", 164.25,
                             public_lookup.date_in("2026-03-03"), "https://example.org/rates", "Example rates")) as exchange:
            blocked = await send("What is the latest exchange rate from EUR to JPY?", web=False)
            self.assertEqual(blocked.result["status"], "blocked")
            exchange.assert_not_called()
            market = await send("What is the latest exchange rate from EUR to JPY?", web=True)
        self.assertIn("1 EUR = 164.25 JPY", market.result["answer"])
        self.assertEqual(market.result["evidence"][0]["kind"], "external")

    async def test_local_folder_moved_out_of_documents_is_found_without_prior_context(self):
        from voicepi.runtime import Turn

        documents = self.root / "Documents"
        documents.mkdir(exist_ok=True)
        moved = self.root / "Estuary Survey"
        moved.mkdir()
        (moved / "stations.txt").write_text("North Inlet, South Bar", encoding="utf-8")
        self.service.folders = {"Home": self.root, "Documents": documents}
        scope = Scope("", "fresh-folder-search", False)
        turn = Turn("Search the Pi's Documents for the Estuary Survey folder. List its contents.", scope.owner, scope)
        result = self.service._local_source_workflow(turn, lambda _: None, "test", [])
        self.assertIn("I couldn't find Estuary Survey under Documents", result["answer"])
        self.assertEqual(result["inventory"]["path"], str(moved))
        self.assertEqual(result["inventory"]["files"], ["stations.txt"])
        self.assertEqual(turn.scope.local_source, moved)

    async def test_readable_news_survives_synthesis_timeout(self):
        from voicepi.runtime import Turn

        source = "https://news.example/report"
        markup = (b"<title>Fire service issues statement</title>"
                  b'<meta property="article:published_time" content="2026-03-03T08:00:00+00:00">'
                  b"<p>Several people were injured after a fire at a railway station on Monday morning.</p>"
                  b"<p>Four people were injured in an Eastwick station fire on Monday, the local fire service reported.</p>")
        document = PublicDocument(source, "text/html", markup, ".html", "Eastwick station fire",
                                  PublicMarkup(markup).prose(), PublicMarkup(markup))
        scope = Scope("", "news-timeout", True)
        turn = Turn("Tell me about the fatal fire at Eastwick station.", scope.owner, scope)
        candidates = [{"title": "Four injured in Eastwick station fire", "url": source, "published_at": "2026-03-02T08:00:00+00:00"}]
        with patch.object(self.service, "_public_candidates", return_value=candidates), \
                patch("voicepi.runtime.PublicDocument.fetch", return_value=document), \
                patch.object(self.service.answers, "answer", side_effect=BackendError("deadline")):
            result = self.service._implicit_public_reply(turn, public_lookup.requested(turn.question), lambda _: None)
        self.assertEqual(result["status"], "answered")
        self.assertIn("Four people were injured", result["answer"])
        self.assertIn("Eastwick", result["evidence"][0]["quotes"][0])
        self.assertEqual(result["evidence"][0]["locator"], "Article published 03 March 2026")
        self.assertEqual(result["evidence"][0]["url"], source)

    async def test_terminal_attachments_reach_diagram_answer_with_source_lines(self):
        edge = 'App["VoicePi"] --> Store["Evidence index"]'
        seen = []

        class DiagramHermes(ScriptedHermes):
            def ask(self, instructions, prompt, **options):
                if instructions == CHECK_POLICY:
                    return super().ask(instructions, prompt, **options)
                value = json.loads(prompt)
                seen.append(value)
                match = next(item for item in value["evidence"] if edge in item["text"])
                return json.dumps({"status": "answered", "claims": [{
                    "text": "VoicePi sends input to the evidence index.",
                    "role": "document",
                    "supports": [{"id": match["evidence_id"], "quote": edge}],
                }]})

        await self.client.post("/api/upload", headers={"X-Filename": "unrelated.mmd"},
                               data=b"flowchart LR\nDecoy --> Something")
        port = self.client.server.port
        notes = self.root / "notes.txt"
        notes.write_text("An unrelated explanatory note.", encoding="utf-8")
        with patch.object(self.service.answers, "hermes", DiagramHermes()):
            for filename, text, attachments in (
                ("data path.mmd", f"flowchart LR\n{edge}", ["--file", str(notes)]),
                ("architecture.md", f"# Architecture\n\n```mermaid\nflowchart LR\n{edge}\n```", []),
            ):
                with self.subTest(filename=filename):
                    diagram = self.root / filename
                    diagram.write_text(text, encoding="utf-8")
                    proc = await asyncio.create_subprocess_exec(
                        sys.executable, "-B", "-m", "voicepi.cli", "--port", str(port),
                        "--file", str(diagram), *attachments, "--json", "Explain this diagram.",
                        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                    )
                    out, error = await asyncio.wait_for(proc.communicate(), 8)
                    self.assertEqual(proc.returncode, 0, error.decode("utf-8"))
                    result = json.loads(out)
                    self.assertEqual(result["status"], "answered")
                    source, = result["evidence"]
                    self.assertTrue(source["source"].endswith(filename))
                    self.assertTrue(source["locator"].startswith("lines "))
                    self.assertEqual(source["quotes"], [edge])
                    self.assertTrue(all(item["source"].endswith(filename) for item in seen[-1]["evidence"]))
                    self.assertIn("direction", seen[-1]["question"])

    async def test_selected_sources_answer_plain_questions_and_optional_pdf_sections(self):
        from reportlab.pdfgen import canvas

        evidence_text = "The tap relays readings to the recorder."
        observation = "Sampler points to Reservoir."
        seen = []

        class SourceHermes(ScriptedHermes):
            def ask(self, instructions, prompt, **options):
                if instructions == CHECK_POLICY:
                    return super().ask(instructions, prompt, **options)
                value = json.loads(prompt)
                if instructions == VISION_POLICY:
                    if not options["images"] or not value["image_ids"]:
                        raise AssertionError("Original image bytes were not sent to inspection")
                    return json.dumps({"observations": [{"id": value["image_ids"][0], "text": observation}]})
                seen.append(value)
                quote = observation if "connect" in value["question"] else evidence_text
                match = next(item for item in value["evidence"] if quote in item["text"])
                return json.dumps({"status": "answered", "claims": [{
                    "text": quote, "role": "document", "supports": [{"id": match["evidence_id"], "quote": quote}],
                }]})

        async def ask(question, collection):
            response = await self.client.post("/api/turn", json={
                "question": question, "collection": collection, "conversation": "scope-check",
            })
            self.assertEqual(response.status, 202)
            job = (await response.json())["id"]
            for _ in range(120):
                result = await (await self.client.get(f"/api/jobs/{job}",
                                                     headers={"X-Conversation": "scope-check"})).json()
                if result["stage"] == "completed":
                    return result["result"]
                await asyncio.sleep(.01)
            self.fail(f"Request did not finish: {result}")

        output = io.BytesIO()
        writer = canvas.Canvas(output)
        for lines in (
            ("2.1 Intake", "Collection begins at the pipe.", "2.10 Telemetry", "Measurements are sampled."),
            (evidence_text, "2.11 Shutdown", "Close the control valve."),
        ):
            page = writer.beginText(40, 760)
            page.textLines(list(lines))
            writer.drawText(page)
            writer.showPage()
        writer.save()
        raw_pdf = output.getvalue()
        pdf = self.service.upload("field report.pdf", raw_pdf)["id"]
        # Simulate a previously uploaded PDF whose indexed extraction joined words.
        self.service.library.replace(pdf, [
            Passage("field report.pdf", "page 1", "2.1Intake\nCollectionbeginsatthepipe.", digest=sha(raw_pdf)),
            Passage("field report.pdf", "page 2", "Thetaprelaysreadingstotherecorder.", digest=sha(raw_pdf)),
        ], scope="interactive")
        picture = io.BytesIO()
        Image.new("RGB", (120, 40), "white").save(picture, format="PNG")
        with patch("voicepi.extract.ocr_file", return_value=""):
            raster = self.service.upload("workshop plan", picture.getvalue())["id"]
        fake = SourceHermes()
        with patch.object(self.service, "hermes", fake), patch.object(self.service.answers, "hermes", fake):
            plain = await ask("How are readings routed?", pdf)
            self.assertEqual(plain["answer"], evidence_text)
            self.assertEqual(plain["evidence"][0]["locator"], "page 2")
            self.assertEqual(len(seen[-1]["evidence"]), 2)
            exact = await ask("How are readings routed in saection 2.10?", pdf)
            self.assertEqual(exact["evidence"][0]["locator"], "section 2.10 · page 2")
            self.assertFalse(any("Close the control valve" in item["text"] for item in seen[-1]["evidence"]))
            previous = len(seen)
            missing = await ask("What is in section 2.7?", pdf)
            self.assertEqual(missing["status"], "unknown")
            self.assertIn("couldn’t locate section 2.7 in field report.pdf", missing["answer"])
            self.assertEqual(len(seen), previous)
            visual = await ask("What connects to the reservoir?", raster)
            self.assertEqual(visual["answer"], observation)
            self.assertEqual(visual["evidence"][0]["digest"], sha(picture.getvalue()))
            self.assertTrue(visual["evidence"][0]["locator"].startswith("original image inspection"))

    async def test_long_pdf_outline_and_heading_followup_use_selected_source(self):
        from reportlab.pdfgen import canvas

        class ReportHermes(ScriptedHermes):
            def ask(self, instructions, prompt, **options):
                if instructions == CHECK_POLICY:
                    return super().ask(instructions, prompt, **options)
                data = json.loads(prompt)
                if "reading outline" in data["question"]:
                    evidence = [(part, part["text"].splitlines()[0]) for part in data["evidence"][:3]]
                elif "Explain what the supplied PDF" in data["question"]:
                    evidence = [(part, "Water arrives through the east channel and the spillway.")
                                for part in data["evidence"] if "Water arrives" in part["text"]]
                else:
                    evidence = []
                return json.dumps({"status": "answered" if evidence else "unknown", "claims": [
                    {"text": text, "role": "document", "supports": [{"id": part["evidence_id"], "quote": text}]}
                    for part, text in evidence
                ]})

        output = io.BytesIO()
        report = canvas.Canvas(output)
        headings = ["Study site boundaries", "Seasonal baseline records", "Shoreline access rules"]
        for index in range(10):
            page = report.beginText(40, 760)
            title = headings[index] if index < len(headings) else f"Field notes sheet {index + 1}"
            page.textLine(title)
            if index == 8:
                page.textLine("Seasonal intake")
                page.textLine("Water arrives through the east channel and the spillway. This supplies the station.")
            else:
                page.textLine("Staff review survey observations and keep a dated record of their measurements.")
            report.drawText(page)
            report.showPage()
        report.save()
        selected = self.service.upload("Watershed field report.pdf", output.getvalue())["id"]
        fake = ReportHermes()

        async def turn(question):
            started = await self.client.post("/api/turn", json={
                "question": question, "collection": selected, "conversation": "field-report",
            })
            self.assertEqual(started.status, 202)
            identity = (await started.json())["id"]
            for _ in range(140):
                result = await (await self.client.get(f"/api/jobs/{identity}",
                                                     headers={"X-Conversation": "field-report"})).json()
                if result["stage"] == "completed":
                    return result["result"]
                await asyncio.sleep(.01)
            self.fail(f"Request did not complete: {result}")

        with patch.object(self.service, "hermes", fake), patch.object(self.service.answers, "hermes", fake):
            outline = await turn("Provide a schema for explaining the document.")
            self.assertEqual(outline["status"], "answered")
            self.assertEqual(outline["answer"], "\n\n".join(headings))
            self.assertEqual(outline["coverage"]["pages_in_evidence"], 10)
            result = await turn("Which channels are in seasonal intake?")
            self.assertIn("east channel and the spillway", result["answer"])
            self.assertEqual(result["evidence"][0]["locator"], "page 9")

    async def test_selected_archive_inventory_extraction_and_member_research(self):
        from reportlab.pdfgen import canvas

        objective = "The proposal aims to measure the reservoir's intake rate."
        finding = "The monitoring study measured a rate of 14 liters per hour."

        def pdf(lines):
            output = io.BytesIO()
            paper = canvas.Canvas(output)
            page = paper.beginText(40, 760)
            page.textLines(lines)
            paper.drawText(page)
            paper.showPage()
            paper.save()
            return output.getvalue()

        class ArchiveHermes(ScriptedHermes):
            def ask(self, instructions, prompt, **options):
                if instructions == CHECK_POLICY:
                    return super().ask(instructions, prompt, **options)
                value = json.loads(prompt)
                records = value["evidence"]
                matches = [(part, statement) for part in records for statement in (objective, finding)
                           if statement in part["text"]]
                return json.dumps({"status": "answered" if matches else "unknown", "claims": [
                    {"text": statement, "role": "document",
                     "supports": [{"id": part["evidence_id"], "quote": statement}]}
                    for part, statement in matches
                ]})

        files = {
            "reports/Intake Proposal.pdf": pdf(["Intake study proposal", objective]),
            "reports/Intake Final Paper.pdf": pdf(["Intake study", "Abstract", finding,
                                                "The monitoring method uses weekly reservoir readings to estimate long-term seasonal intake.", "Introduction",
                                                "Results show a steady intake throughout the measured period.",
                                                "REFERENCES", '[1] A. Smith, "Water Systems", 2020.',
                                                '[2] B. Lake, "Seasonal Reservoir Monitoring Methods", 2021.']),
            "data/all results.csv": b"station,reading\nreservoir,14\n",
            "data/Sample schema.txt": (b"The data files have 7 columns of numbers.\n"
                                       b"1) station\n2) day\n3) probe reading 1\n4) probe reading 2\n"),
            "data/significance tests.csv": b"Comparison,Metric,Mean_A,Mean_B,p_value\nA vs B,RMSE,,,\n",
            "INDEX.md": b"# Reservoir project evidence\nThe records measure intake over time.",
        }
        collection = self.service.upload("Water survey.zip", bundle(files))["id"]

        async def ask(prompt, *, allow_web=False):
            response = await self.client.post("/api/turn", json={
                "question": prompt, "collection": collection, "conversation": "zip-review", "allow_web": allow_web,
            })
            self.assertEqual(response.status, 202)
            job = (await response.json())["id"]
            for _ in range(150):
                response = await self.client.get(f"/api/jobs/{job}", headers={"X-Conversation": "zip-review"})
                observed = await response.json()
                if observed["stage"] == "completed":
                    return observed["result"]
                await asyncio.sleep(.01)
            self.fail(f"Archive request did not complete: {observed}")

        fake = ArchiveHermes()
        with patch.object(self.service, "hermes", fake), patch.object(self.service.answers, "hermes", fake):
            listing = await ask("What are the files inside Water survey?")
            self.assertEqual(listing["archive"]["download_mode"], "uploaded_inventory")
            self.assertCountEqual(listing["archive"]["extracted_members"], files)
            self.assertEqual(listing["artifacts"], [])
            wrong_version = await ask("Extract the files in different.zip.")
            self.assertEqual(wrong_version["status"], "clarification")
            extracted = await ask("Extract the files inside. Water survey.zip.")
            self.assertEqual(extracted["archive"]["download_mode"], "uploaded_extraction")
            self.assertEqual(len(extracted["artifacts"]), len(files))
            for artifact in extracted["artifacts"]:
                download = await self.client.get(artifact["url"])
                self.assertEqual(download.status, 200)
                self.assertEqual(await download.read(), files[artifact["name"]])
            second = await ask("Unpack the selected ZIP.")
            self.assertEqual(second["archive"]["extracted_files"], extracted["archive"]["extracted_files"])
            abstract = await ask("Read the abstract of the final paper.")
            self.assertTrue(abstract["answer"].startswith(finding))
            self.assertEqual(abstract["evidence"][0]["archive_member"], "reports/Intake Final Paper.pdf")
            self.assertTrue(abstract["read_full"])
            followup = await ask("Summarize it.")
            self.assertEqual(followup["answer"], finding)
            self.assertEqual(followup["evidence"][0]["archive_member"], "reports/Intake Final Paper.pdf")
            comparison = await ask("Compare the objective in Intake Proposal.pdf with the results in Intake Final Paper.pdf.")
            self.assertEqual(comparison["status"], "answered")
            self.assertEqual({item["archive_member"] for item in comparison["evidence"]},
                             {"reports/Intake Proposal.pdf", "reports/Intake Final Paper.pdf"})
            index = await ask("What are the contents of the index ND?")
            self.assertIn("Reservoir project evidence", index["answer"])
            self.assertEqual(index["evidence"][0]["archive_member"], "INDEX.md")
            table = await ask("Show the table of all results.")
            self.assertEqual(table["table"]["rows"], [["reservoir", "14"]])
            bibliography = await ask("Give one reference from the Intake Final Paper.")
            self.assertIn("A. Smith", bibliography["answer"])
            self.assertNotIn("B. Lake", bibliography["answer"])
            original = pdf(["Seasonal Reservoir Monitoring Methods", "B. Lake", "Abstract",
                            "The alternative method trains a reservoir monitoring model with daily records collected across two seasons."])
            url = "https://example.org/reservoir.pdf"
            document = PublicDocument(url, "application/pdf", original, ".pdf", "Seasonal Reservoir Monitoring Methods", "", None)
            with patch("voicepi.runtime.public_citation", return_value=(document.label, document, url)) as locate:
                reference = await ask("Can you find the second reference used in the Intake Final Paper?", allow_web=True)
                self.assertIn("B. Lake", reference["answer"])
                self.assertNotIn("A. Smith", reference["answer"])
                saved = await ask("Download it if it is available.", allow_web=True)
                self.assertEqual([call.args[0].number for call in locate.call_args_list], [2, 2])
                download = await self.client.get(saved["artifacts"][0]["url"])
                self.assertEqual(await download.read(), original)
                blocked = await ask("Download the first one.")
                self.assertEqual(blocked["status"], "blocked")
                self.assertEqual(locate.call_count, 2)
            related_record = {**supplied_record("", "Reservoir Monitoring Methods", document.label, kind="external", url=url),
                              "locator": "Crossref bibliographic metadata"}
            with patch("voicepi.runtime.literature", return_value=[related_record]):
                related = await ask("What are similar papers on the web to the Intake Final Paper?", allow_web=True)
                self.assertEqual(related["links"][0]["url"], url)
                self.assertEqual({item["kind"] for item in related["evidence"]}, {"document", "external"})
            await ask("Give two references from the Intake Final Paper.")
            with patch("voicepi.runtime.public_citation", return_value=(document.label, document, url)) as locate:
                await ask("Look for Seasonal Reservoir Monitoring Methods.", allow_web=True)
                mixed = await ask("Download it from online. Compare it with the Intake Final Paper.", allow_web=True)
                self.assertEqual([call.args[0].number for call in locate.call_args_list], [2, 2])
                self.assertEqual(mixed["status"], "answered")
                self.assertEqual({item["kind"] for item in mixed["evidence"]}, {"document", "external"})
                self.assertEqual(await (await self.client.get(mixed["artifacts"][0]["url"])).read(), original)
            schema = await ask("Tell me the contents of Sample schema.txt.")
            self.assertIn("7 columns total", schema["answer"])
            self.assertIn("probe reading fields start at column 3", schema["answer"])
            report = await ask("Submit an infographic based on the Intake Final Paper.")
            self.assertTrue(report["artifacts"][0]["name"].endswith(".html"))
            preview = await self.client.get(report["artifacts"][0]["preview_url"])
            self.assertEqual(preview.content_type, "text/html")
            reading = await ask("Read the infographic.")
            self.assertEqual(reading["artifacts"], report["artifacts"])
            for citation in report["evidence"]:
                self.assertIn(citation["quotes"][0], reading["answer"])
            values = await ask("What are the values from the significant tests?")
            self.assertEqual(values["table"]["rows"], [["A vs B", "RMSE", "", "", ""]])
            self.assertIn("0 numeric p-values and 1 blank", values["answer"])
            image_report = await ask("Create a PNG and infographic about the Intake Final Paper.")
            self.assertEqual([Path(item["name"]).suffix for item in image_report["artifacts"]], [".html", ".png"])
            response = await self.client.get(image_report["artifacts"][1]["url"])
            self.assertEqual(response.content_type, "image/png")
            with Image.open(io.BytesIO(await response.read())) as image:
                self.assertEqual(image.format, "PNG")
                self.assertEqual(image.width, 1200)
                image.verify()
            self.assertEqual((await ask("What are the files inside Water survey version 2 zip?"))["status"], "clarification")

    async def test_zip_streaming_intake_retains_members_for_research(self):
        files = {"work/notes.txt": b"Read the original passage.", "data/raw.h5": bytes(800)}
        raw = bundle(files)
        with patch("voicepi.app.MAX_FILE", 100):
            response = await self.client.post("/api/upload", headers={"X-Filename": "Research-v2.zip"}, data=raw)
        self.assertEqual(response.status, 201)
        selected = (await response.json())["id"]
        manifest = json.loads((self.service.uploads / selected / "manifest.json").read_text())
        self.assertEqual(manifest["archive_bytes"], len(raw))
        self.assertEqual(manifest["sha256"], sha(raw))
        self.assertEqual(self.service.library.sources(selected)[0]["source"], "Research-v2.zip/work/notes.txt")

    async def test_archive_research_continuity_uses_selected_files_and_generated_artifact(self):
        from reportlab.pdfgen import canvas

        output = io.BytesIO()
        report = canvas.Canvas(output)
        page = report.beginText(40, 760)
        page.textLines(["Reservoir Monitoring and Seasonal Inflow Prediction", "Abstract",
                        "Results show that the reservoir monitoring method measures seasonal inflow with daily readings.",
                        "The reservoir model achieved RMSE of 2.8 and MAE of 1.4 in held-out tests.",
                        "References", '[1] A. Smith, "Remote Reservoir Survey Methods", 2022.',
                        '[2] B. Lake, "Seasonal Inflow Estimation in Reservoirs Using Deep Convolution Networks", 2023.'])
        report.drawText(page)
        report.save()
        raw = output.getvalue()
        collection = self.service.upload("Study.zip", bundle({
            "notes/AI221 Proposal.pdf": raw,
            "notes/Study Final Paper.pdf": raw,
            "slides/Study Graphical Abstract.pptx": bundle({
                "ppt/slides/slide1.xml": "<sld><p><r><t>Overview content from a different slide.</t></r></p></sld>",
                "ppt/slides/slide3.xml": "<sld><p><r><t>The experiment measured seasonal inflow at three independent reservoir stations.</t></r></p></sld>",
            }),
            "data/RUL_AB001.txt": b"12\n22\n",
            "data/RUL_AB004.txt": b"2\n10\n18\n",
            "data/N-CMAPSS/engine.h5": b"sample",
            "results/loeo_summary_mean_std.csv": b"Condition,Model,MAE_mean,MAE_std\nWindow,A,4,1\nCycle,B,3,5\n",
            "results/loeo_all_results.csv": b"Condition,Model,RMSE\nWindow,A,7\nCycle,B,5\nWindow,A,3\n",
        }))["id"]

        async def ask(question, owner="continuity", selected=collection):
            identity = self.service.start({"question": question, "conversation": owner, "collection": selected,
                                           "allow_web": True}, origin="microphone_transcript")
            for _ in range(150):
                job = self.service.get_job(identity, owner)
                if job.stage == "completed":
                    return job.result
                if job.stage == "failed":
                    self.fail(job.error)
                await asyncio.sleep(.01)
            self.fail("Turn did not complete")

        targets = [{"name": name} for name in ("notes/AI221 Proposal.pdf", "notes/Study Final Paper.pdf")]
        for prompt in ("Compare the Study Final Paper and the AI 221 Proposal PDF.",
                       "What is the difference between the AI 221 proposal from the Study Final Paper?"):
            self.assertCountEqual(self.service._research_archive_members(targets, prompt, False), targets)
        self.assertEqual((await ask("Compare the AI 221 Proposal."))["status"], "clarification")
        continuation = await ask("with the Study Final Paper")
        self.assertNotEqual(continuation["status"], "clarification")
        await ask("Explain to me the results of the Study Final Paper.")
        implicit = await ask("Explain to me the results.")
        self.assertTrue(implicit["evidence"])
        self.assertEqual({item.get("archive_member") for item in implicit["evidence"]}, {"notes/Study Final Paper.pdf"})
        for question in ("What is the difference between rule AB001 and rule AB004?",
                         "What is the difference between RULAB001 and RULAB004?"):
            labels = await ask(question)
            self.assertIn("2 numeric labels", labels["answer"])
            self.assertIn("3 numeric labels", labels["answer"])
            self.assertEqual({e["kind"] for e in labels["evidence"]}, {"computed"})
        missing = await ask("How big is the CMap dataset?")
        self.assertEqual(missing["status"], "unknown")
        self.assertIn("ZIP member directory", missing["evidence"][0]["locator"])
        self.assertIn("6 bytes uncompressed", (await ask("How big is the N-CMAPSS dataset?"))["answer"])
        different = self.service.upload("Coastal.zip", bundle({
            "README.md": "West Basin observations.",
            "data/West-Basin/observations.parquet": bytes(481),
        }))["id"]
        result = await ask("How big is the west basin dataset?", owner="coastal", selected=different)
        self.assertIn("481 bytes uncompressed", result["answer"])
        self.assertEqual(result["evidence"][0]["archive_member"], "data/West-Basin/observations.parquet")
        summary = await ask("What is the biggest mean and standard deviation in the LOEO summary?")
        self.assertEqual(summary["table"]["rows"], [["MAE_mean","A · Window","4"], ["MAE_std","B · Cycle","5"]])
        chart = await ask("Generate an infographic based on the LOEO all results CSV.")
        self.assertIn("3 rows across 2", chart["answer"])
        self.assertEqual(chart["evidence"][0]["kind"], "computed")
        response = await self.client.get(chart["artifacts"][0]["preview_url"])
        self.assertEqual(response.content_type, "text/html")
        self.assertIn(b"Mean RMSE", await response.read())
        cited = await ask("Give one reference from the Study Final Paper.")
        self.assertEqual(cited["status"], "local")
        link = "https://example.org/survey.pdf"
        doc = PublicDocument(link, "application/pdf", raw, ".pdf", "Remote Reservoir Survey Methods", "", None)
        with patch("voicepi.runtime.public_citation", return_value=(doc.label, doc, link)):
            availability = await ask("Find the references of the paper that can be downloaded from the internet.")
            self.assertIn("verified 2 public PDFs", availability["answer"])
            self.assertFalse(availability["artifacts"])
        with patch("voicepi.runtime.public_citation", return_value=(doc.label, doc, link)) as locate:
            await ask("Search the internet for the Remote Reservoir Survey Methods paper.")
            self.assertTrue((await ask("Download the PDF."))["artifacts"][0]["name"].endswith(".pdf"))
            saved = await ask("Search the internet for that paper and try to download it.")
            self.assertEqual([call.kwargs["download"] for call in locate.call_args_list], [False, True, True])
            self.assertTrue(saved["artifacts"][0]["name"].endswith(".pdf"))
            fuzzy = await ask("Download the paper Seasonal Inflow Estimation and Reservoirs Using Deep Convolutional Networks.")
            self.assertEqual(locate.call_args.args[0].number, 2)
            self.assertTrue(fuzzy["artifacts"][0]["name"].endswith(".pdf"))
        with patch("voicepi.runtime.public_paper", return_value=(doc.label, None, "")) as retry:
            blocked = await ask("Try to download that repository PDF.")
            self.assertEqual(retry.call_args.args[2], link)
            self.assertEqual(blocked["links"][0]["url"], link)
            self.assertIn("download it there", blocked["answer"])
            self.assertFalse(blocked["artifacts"])
        result_record = {**supplied_record("", doc.label, doc.label, kind="external", url=link),
                         "locator": "Crossref bibliographic metadata"}
        with patch("voicepi.runtime.literature", return_value=[result_record]) as search:
            for prompt in ("Search the web for similar papers.", "Search the web for papers similar to the topic of the Study Final Paper."):
                self.assertEqual((await ask(prompt))["links"][0]["url"], link)
            single = await ask("Find a paper that is similar to the Study Final Paper in the internet.")
            self.assertEqual(single["links"][0]["url"], link)
            self.assertIn("Reservoir Monitoring", search.call_args.args[0])
        paper_url = "https://example.org/seasonal.pdf"
        second_title = "Seasonal observations of monitored reservoirs"
        first_record = {**result_record, "text": f"{doc.label} ({time.gmtime().tm_year})\nAn independent reservoir study measures inflow using daily readings collected at three stations."}
        second_record = {**result_record, "source": second_title, "url": paper_url,
                         "text": second_title + "\nThis experiment evaluates seasonal reservoir inflow from weekly telemetry at two monitoring stations.",
                         "authors": ("A. Field",)}
        with patch("voicepi.runtime.literature", return_value=[first_record, second_record]), patch(
            "voicepi.runtime.public_paper", side_effect=lambda title, *, source, **options: (
                title or doc.label, doc if source == link else None, source)
        ):
            search_only = await ask("On the internet, look for similar papers to the topic of Study Final Paper.")
            self.assertEqual(len(search_only["links"]), 2)
            self.assertIn("I found", search_only["answer"])
            simple_compare = await ask("Compare the Study Final Paper. with a paper on the internet.")
            self.assertEqual(len(simple_compare["links"]), 1)
            self.assertEqual({e["url"] for e in simple_compare["evidence"] if e.get("url")}, {link})
            self.assertIn("notes/Study Final Paper.pdf", {e.get("archive_member") for e in simple_compare["evidence"]})
            standalone = self.service.upload("Estuary Water Quality Notes.md",
                                            b"# Estuary Water Quality Notes\n\nThe study measures seasonal changes in water quality at three sites and uses hourly readings.\n")["id"]
            standalone_result = await ask(f"Compare this document with {link}", owner="attached-document", selected=standalone)
            self.assertEqual(standalone_result["status"], "answered", standalone_result)
            self.assertEqual({e["source"] for e in standalone_result["evidence"] if e["kind"] == "document"},
                             {"Estuary Water Quality Notes.md"})
            self.assertIn(link, {e.get("url") for e in standalone_result["evidence"]})
            missing = await ask("On the internet, look for similar papers to the topic of Missing Drainage Study.pdf.")
            self.assertEqual(missing["status"], "clarification")
            await ask("Search the web for similar papers.")
            downloaded = await ask("Download all those papers.")
            self.assertIn("1 of 2", downloaded["answer"])
            self.assertEqual(len(downloaded["links"]), 2)
            compared = await ask("No need to download them. Compare the papers you found with the Study Final Paper.")
            self.assertEqual(compared["status"], "answered")
            self.assertEqual({e["url"] for e in compared["evidence"] if e.get("url")}, {link, paper_url})
            self.assertFalse(compared["artifacts"])
            combined = await ask("Go to the internet and look for a similar paper to the topic of the Study Final Paper. "
                                 "Compare it with the Study Final Paper.")
            self.assertEqual(combined["status"], "answered")
            self.assertEqual(len(combined["links"]), 1)
            await ask("Find a paper that is similar to the Study Final Paper in the internet.")
            with patch("voicepi.runtime.PublicDocument.fetch", side_effect=InputError("HTTP 403")) as generic:
                single_download = await ask("Download that paper.")
                artifact, = single_download["artifacts"]
                self.assertEqual(artifact["sha256"], sha(raw))
                self.assertEqual({item["url"] for item in single_download["evidence"]}, {link})
                self.assertEqual(await (await self.client.get(artifact["url"])).read(), raw)
                summary = await ask("What is the summary of that paper?")
                self.assertTrue(summary["evidence"])
                generic.assert_not_called()
            recent = await ask("Compare the Study Final Paper with recently published paper similar to it in topic.")
            self.assertEqual(recent["status"], "answered")
            self.assertEqual([item["url"] for item in recent["links"]], [link])
            with patch.object(self.service.answers, "answer", side_effect=BackendError("Offline comparison fixture")):
                current = await ask("Compare the results of the Study Final Paper with the most current research on the same topic.")
            self.assertEqual(current["status"], "answered")
            self.assertEqual([item["url"] for item in current["links"]], [link])
            self.assertIn("RMSE of 2.8", current["answer"])
            visual_comparison = await ask("Generate an infographic about the comparison of the local paper and the external published paper.")
            self.assertEqual(visual_comparison["artifacts"][0]["name"], "Study comparison.html")
            self.assertEqual({e["url"] for e in visual_comparison["evidence"] if e.get("url")}, {link})
            preview = await self.client.get(visual_comparison["artifacts"][0]["preview_url"])
            self.assertIn(b"Study comparison", await preview.read())
            self.assertTrue((await ask("Read the infographic."))["evidence"])
            await ask("Search the web for similar papers.")
            self.assertEqual((await ask("Who is the author of that paper?"))["status"], "clarification")
            byline = await ask("número dos")
            self.assertIn("A. Field", byline["answer"])
            self.assertEqual(byline["evidence"][0]["url"], paper_url)
            await ask("Search the web for similar papers.")
            body = (f"<h1>{second_title}</h1><h2>Abstract</h2><p>This experiment evaluates seasonal reservoir "
                    "inflow from weekly readings at two monitoring stations and applies a cross-season validation.</p>"
                    "<h2>Recommended citation</h2><p>This citation is administrative information and should not be used for the summary.</p>").encode()
            public_page = PublicDocument(paper_url, "text/html", body, ".html", second_title, "", PublicMarkup(body, paper_url))
            with patch("voicepi.runtime.PublicDocument.fetch", return_value=public_page):
                abstract = await ask(f"Give a summary of the paper {second_title}.")
            self.assertIn("Based on the public abstract", abstract["answer"])
            self.assertEqual(abstract["evidence"][0]["locator"], "Public abstract")
            self.assertIn("A. Field", (await ask("Who is the author of that paper?"))["answer"])
            numbered = await ask("Who is the author of the number two paper Seasonal Observations of Monitor Reservoirs?")
            self.assertIn("A. Field", numbered["answer"])
            await ask("Search the web for similar papers.")
            self.assertEqual((await ask("Download that paper."))["status"], "clarification")
            unavailable = await ask("number two")
            self.assertIn(second_title, unavailable["answer"])
            self.assertEqual(unavailable["links"][0]["url"], paper_url)
            self.assertFalse(unavailable["artifacts"])
        arxiv_record = {"title": "Helix: Reservoir Inflow Forecasting from Sensor Sequences",
                        "date": "2026-12-04", "abstract": "Monitoring data",
                        "url": "https://arxiv.org/abs/2612.00001v1", "authors": ("D. Example", "P. Researcher")}
        with patch("voicepi.runtime.latest_papers", return_value=([arxiv_record], "2026-12-04")) as search:
            await ask("Look for arXiv documents that are similar to the topic of the Study Final Paper.")
            self.assertIn("Reservoir Monitoring", search.call_args.args[0])
            alias = await ask("Search from archive for related papers to the Study Final Paper.")
            self.assertEqual(alias["arxiv_lookup"]["papers"][0]["url"], arxiv_record["url"])
            inherited = await ask("in arxiv, look for similar papers")
            self.assertEqual(inherited["arxiv_lookup"]["papers"][0]["url"], arxiv_record["url"])
            explicit_topic = await ask("search for papers with similar topic to the Study Final Paper")
            self.assertEqual(explicit_topic["arxiv_lookup"]["papers"][0]["url"], arxiv_record["url"])
        arxiv_pdf = "https://arxiv.org/pdf/2612.00001v1"
        with patch("voicepi.runtime.PublicDocument.fetch", return_value=replace(doc, url=arxiv_pdf)), \
             patch("voicepi.runtime.matches_document_title", return_value=True):
            saved_arxiv = await ask("Download the first paper.")
            self.assertEqual(saved_arxiv["arxiv_paper"]["pdf_url"], arxiv_pdf)
            summary = await ask("What is the summary of that paper?")
            self.assertEqual(summary["arxiv_paper"]["sha256"], saved_arxiv["arxiv_paper"]["sha256"])
            result_graphic = await ask("Create an infographic based on the results of that paper.")
            self.assertEqual({item["url"] for item in result_graphic["evidence"]}, {arxiv_pdf})
            self.assertEqual((await ask("Who is the author of that paper?"))["evidence"][0]["url"], arxiv_record["url"])
            generated = await ask("Create an infographic based on the paper · " + arxiv_record["title"])
            self.assertEqual({item["url"] for item in generated["evidence"]}, {arxiv_pdf})
            for phrase in ("the Holox paper", "the Helix paper"):
                comparison = await ask(f"Compare {phrase} with the Study Final Paper.")
                self.assertTrue(comparison["evidence"], comparison)
                self.assertIn(arxiv_pdf, {item.get("url") for item in comparison["evidence"]})
                self.assertIn("notes/Study Final Paper.pdf", {item.get("archive_member") for item in comparison["evidence"]})
            with patch.object(self.service.answers, "answer", side_effect=AssertionError("Re-answered a verified comparison")):
                comparison_graphic = await ask("Create an infographic based on the comparison that you made.")
            self.assertEqual(comparison_graphic["artifacts"][0]["name"], "Study comparison.html")
            self.assertEqual(comparison_graphic["paper_infographic"]["summary"], comparison["answer"])
            self.assertEqual({item.get("url") for item in comparison_graphic["evidence"] if item.get("url")}, {arxiv_pdf})
            self.assertEqual((await ask("Create an infographic from that comparison.", owner="another-conversation"))["status"],
                             "clarification")
        visual = await ask("Create an infographic based on the Study Final Paper.")
        artifact = visual["artifacts"][0]
        website = await (await self.client.get(artifact["url"])).read()
        created = {"repository": "owner/Research", "private": True, "created": True,
                   "url": "https://github.com/owner/Research"}
        committed = {"repository": "owner/Research", "existing": False, "verified": True, "path": "index.html",
                     "url": "https://github.com/owner/Research/blob/main/index.html"}
        with patch.object(self.service.github, "login", return_value="owner"), \
             patch.object(self.service.github, "create_repository", return_value=created) as create, \
             patch.object(self.service.github, "publish_site", side_effect=lambda repo, body, stop, **options: {
                 **committed, "repository": repo, "path": options.get("filename", "index.html"),
                 "url": f"https://github.com/{repo}/blob/main/{options.get('filename', 'index.html')}"} ) as publish:
            prompt = "Create a repository. entitled Research and in my GitHub. and push that infographic there."
            missing = await ask(prompt, owner="another-conversation")
            self.assertEqual(missing["status"], "clarification")
            create.assert_not_called()
            posted = await ask(prompt)
            self.assertEqual(posted["github_publication"]["source_sha256"], artifact["sha256"])
            self.assertEqual(publish.call_args.args[:2], ("owner/Research", website))
            self.assertTrue(publish.call_args.kwargs["require_private"])
            opened = await ask("Open my GitHub repository. Open my GitHub.")
            self.assertEqual([item["url"] for item in opened["links"]], [created["url"], committed["url"]])
            self.assertEqual(publish.call_count, 1)
            await ask("Push the infographic to my GitHub create a repository. called Research. and push it there.")
            self.assertEqual(create.call_count, 2)
            self.assertEqual(publish.call_count, 2)
            inline = await ask("Create a repository in my GitHub entitled Research and then push that infographic that you made. to that repository.")
            self.assertEqual(inline["github_publication"]["source_sha256"], artifact["sha256"])
            self.assertEqual((await ask("Push the infographic to my GitHub."))["status"], "clarification")
            self.assertEqual((await ask("my GitHub repository"))["status"], "clarification")
            resumed = await ask("Create the repository entitled Research.")
            self.assertEqual(resumed["github_publication"]["source_sha256"], artifact["sha256"])
            compound = await ask("Create an infographic based on slide three of the Study Graphical Abstract PowerPoint. "
                                 "Then create a repository in my GitHub entitled Research and push it there.",
                                 owner="fresh-compound")
            self.assertEqual(compound["github_publication"]["source_sha256"], compound["artifacts"][0]["sha256"])
            self.assertEqual({item["locator"] for item in compound["evidence"]}, {"slide 3"})
            self.assertIn(b"three independent reservoir stations", publish.call_args.args[1])
            self.assertEqual((await ask("Create an infographic from slide two of the Study Graphical Abstract PowerPoint."))["status"],
                             "clarification")
            new_chart = await ask("Create an infographic based on all the results of the LOEO.")
            self.assertEqual(create.call_count, 5)
            posted = await ask("in the repository Research in my GitHub push this infographic")
            self.assertEqual(posted["github_publication"]["source_sha256"], new_chart["artifacts"][0]["sha256"])
            self.assertEqual(publish.call_args.args[0], "owner/Research")
            self.assertRegex(publish.call_args.kwargs["filename"], r"^results-infographic-[a-f0-9]{12}\.html$")
            same = await ask("Just push this new infographic. In the same repository.")
            self.assertEqual(same["github_publication"]["repository"], "owner/Research")
            await ask("Post the infographic to our repository in my GitHub.")
            clarified = await ask("Call it Research 2.")
            self.assertEqual(clarified["github_publication"]["repository"], "owner/Research2")
            self.assertEqual(create.call_count, 5)
            self.assertEqual((await ask("Push the findings infographic to my GitHub."))["status"], "clarification")
            named = await ask("Research. The repository name is Research.")
            self.assertEqual(named["github_publication"]["repository"], "owner/Research")
            self.assertEqual(create.call_count, 5)
            create.side_effect = lambda repo, stop: {**created, "repository":repo, "url":f"https://github.com/{repo}"}
            delegated = await ask("Create a new repository, name it the way you want to name it, and push the infographic there.")
            repo = delegated["github_repository"]["repository"]
            self.assertRegex(repo, r"^owner/results-infographic-[a-f0-9]{12}$")
            self.assertEqual(delegated["github_publication"]["path"], "index.html")
            self.assertEqual(delegated["github_publication"]["source_sha256"], new_chart["artifacts"][0]["sha256"])
            retry = await ask("Push the infographic. to the GitHub account. Name the repository according to how you want to name it.")
            self.assertEqual(retry["github_publication"]["repository"], repo)
            self.assertEqual(retry["github_publication"]["path"], "index.html")
            self.assertEqual(create.call_count, 6)
            comparison_graphic = await ask("Create an infographic from that comparison.")
            compared_artifact = comparison_graphic["artifacts"][0]
            self.assertEqual((await ask("Push that infographic to my GitHub."))["status"], "clarification")
            self.assertEqual((await ask("Okay."))["answer"], "")
            sent = await ask("The repository is named Research.")
            self.assertEqual(sent["github_publication"]["repository"], "owner/Research")
            self.assertEqual(sent["github_publication"]["source_sha256"], compared_artifact["sha256"])
            self.assertRegex(publish.call_args.kwargs["filename"], r"^study-comparison-[a-f0-9]{12}\.html$")
            self.assertEqual(create.call_count, 6)
        await ask("Open the Study Graphical Abstract PowerPoint.")
        with patch("voicepi.runtime.public_citation", return_value=(doc.label, doc, link)) as locate:
            restored = await ask("Download the first reference.")
            self.assertEqual(locate.call_args.args[0].number, 1)
            self.assertTrue(restored["artifacts"][0]["name"].endswith(".pdf"))

    async def test_spoken_zip_name_resolution_and_confirmed_inventory(self):
        active = self.service.upload("StudyBoxTEST-AB432-v2.zip", bundle({"current.txt": "Current archive"}))["id"]
        alternate = self.service.upload("Separate Materials v1.zip", bundle({"other.txt": "Other archive"}))["id"]

        async def ask(question, collection=active, conversation="archive-selection"):
            identity = self.service.start({"question": question, "conversation": conversation,
                                           "collection": collection}, origin="microphone_transcript")
            for _ in range(150):
                job = self.service.get_job(identity, conversation)
                if job.stage == "completed":
                    return job.result
                if job.stage == "failed":
                    self.fail(job.error)
                await asyncio.sleep(.01)
            self.fail("Archive request did not complete")

        for name in ("studybox-test-ab432v2.zip", "studybox-test-ab432b2.zip", "StudyVoxTestAB432.zip"):
            found = await ask("What are the files in " + name + "?")
            self.assertEqual(found["archive"]["extracted_members"], ["current.txt"])
        selected = await ask("List the files in separate-materials-v1.zip.")
        self.assertEqual(selected["archive"]["extracted_members"], ["other.txt"])
        self.assertEqual(selected["selected_source"]["id"], alternate)
        for name in ("unrelated-ab432.zip", "StudyBoxTEST-AB999-v2.zip", "StudyBoxTEST-AB432-v3.zip"):
            with self.subTest(name=name):
                offered = await ask("What are the files in " + name + "?")
                self.assertEqual(offered["status"], "clarification")
                self.assertIn("StudyBoxTEST-AB432-v2.zip", offered["answer"])
                self.assertNotIn("archive", offered)
        unrelated = await ask("Use that one.", conversation="another-conversation")
        self.assertNotIn("archive", unrelated)
        confirmed = await ask("Use that one.")
        self.assertEqual(confirmed["archive"]["extracted_members"], ["current.txt"])
        self.assertEqual(confirmed["artifacts"], [])
        offered = await ask("Extract the files from studybox-test-ab432b2.zip.")
        self.assertEqual(offered["status"], "clarification")
        self.assertEqual(offered["artifacts"], [])
        self.assertEqual((await ask("muy bien"))["answer"], "")

    async def test_browser_origin_and_benchmark_path_are_bounded(self):
        response = await self.client.post("/api/turn", headers={"Origin": "https://example.com"}, json={})
        self.assertEqual(response.status, 403)
        response = await self.client.post("/ingest", json={"collection": "other", "dir": str(self.root.parent)})
        self.assertEqual(response.status, 400)

    async def test_disconnected_gmail_and_farewell_finish_without_hermes(self):
        with patch("voicepi.runtime.mail.configured", return_value=False):
            for question, status, answer in (
                ("In my Gmail, find the email with the subject ZIP FILE.", "blocked", "Gmail isn’t connected"),
                ("Gmail.", "blocked", "Gmail isn’t connected"),
                ("Okay, goodbye.", "farewell", "Goodbye."),
                ("Goodbye. Goodbye.", "farewell", "Goodbye."),
                ("Bye-bye.", "farewell", "Goodbye."),
            ):
                with self.subTest(question=question):
                    started = await self.client.post("/api/turn", json={"conversation": "owner", "question": question})
                    self.assertEqual(started.status, 202)
                    identity = (await started.json())["id"]
                    for _ in range(100):
                        response = await self.client.get(f"/api/jobs/{identity}",
                                                         headers={"X-Conversation": "owner"})
                        job = await response.json()
                        if job["stage"] == "completed":
                            break
                        await asyncio.sleep(.01)
                    self.assertEqual(job["result"]["status"], status)
                    self.assertIn(answer, job["result"]["answer"])
        self.assertEqual(self.service.hermes.calls, [])

    async def test_welcome_audio_is_cached_and_uses_the_greeting(self):
        with patch("voicepi.app.speak", new_callable=AsyncMock, return_value=b"RIFF-fixture") as say:
            for _ in range(2):
                response = await self.client.get("/api/voice/welcome", headers={"X-Conversation": "owner"})
                self.assertEqual(response.content_type, "audio/wav")
                self.assertEqual(await response.read(), b"RIFF-fixture")
            self.assertEqual(say.await_args_list, [call(GREETING), call(FAREWELL)])

    async def test_gmail_consent_links_only_read_scope_and_binds_callback(self):
        mailbox = self.service.gmail
        mailbox.directory.mkdir(mode=0o700)
        client = mailbox.directory / "client.json"
        client.write_text(json.dumps({"client_id": "test.apps.googleusercontent.com", "client_secret": "fixture"}))
        client.chmod(0o600)
        message = b"Subject: ZIP FILE\r\n\r\nFixture body\r\n"

        def google(host, path, **kwargs):
            if host == TOKEN_HOST:
                form = kwargs["form"]
                self.assertEqual(form["code"], "fake-code")
                self.assertGreaterEqual(len(form["code_verifier"]), 43)
                return {"access_token": "fixture-access", "refresh_token": "fixture-refresh", "scope": READONLY,
                        "expires_in": 3600}
            self.assertEqual(host, GMAIL_HOST)
            self.assertEqual(kwargs["token"], "fixture-access")
            if path == API + "profile?fields=emailAddress":
                return {"emailAddress": "fixture@example.com"}
            if path.startswith(API + "messages?"):
                self.assertEqual(parse_qs(urlsplit(path).query)["q"], ['subject:"ZIP FILE"'])
                return {"messages": [{"id": "abcdef123456"}]}
            if "format=metadata" in path:
                return {"payload": {"headers": [{"name": "Subject", "value": "ZIP FILE"}]}}
            self.assertIn("format=raw", path)
            return {"raw": base64.urlsafe_b64encode(message).decode().rstrip("=")}

        with patch("voicepi.gmail_oauth.google_json", side_effect=google) as request:
            headers = {"Origin": "null", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document",
                       "Sec-Fetch-Site": "same-origin"}
            denied = await self.client.post("/setup/gmail", headers={**headers, "Sec-Fetch-Site": "cross-site"},
                                            allow_redirects=False)
            self.assertEqual(denied.status, 403)
            start = await self.client.post("/setup/gmail", headers=headers, allow_redirects=False)
            self.assertEqual(start.status, 303)
            destination = urlsplit(start.headers["Location"])
            args = parse_qs(destination.query)
            self.assertEqual(destination.netloc, "accounts.google.com")
            self.assertEqual(args["scope"], [READONLY])
            self.assertEqual(args["code_challenge_method"], ["S256"])
            state = args["state"][0]
            callback = "/setup/gmail/callback?code=fake-code&state="
            wrong = await self.client.get(callback + "wrong", allow_redirects=False)
            self.assertEqual(wrong.headers["Location"], "/setup/gmail?retry=1")
            self.assertEqual(request.call_count, 0)
            cookie = {"Cookie": "voicepi_gmail_state=" + state}
            done = await self.client.get(callback + state, headers=cookie, allow_redirects=False)
            self.assertEqual(done.headers["Location"], "/setup/gmail")
            self.assertTrue(self.service.mail_configured())
            replay = await self.client.get(callback + state, headers=cookie, allow_redirects=False)
            self.assertEqual(replay.headers["Location"], "/setup/gmail?retry=1")
            selected = mailbox.search_subject("ZIP FILE")[0]
            with self.assertRaises(InputError):
                mailbox.get_message(selected["uid"], "different-account")
            parsed, raw = mailbox.get_message(selected["uid"], selected["uid_validity"])
            self.assertEqual(parsed["Subject"], "ZIP FILE")
            self.assertEqual(raw, message)

    async def test_gmail_rejects_a_token_with_send_permission(self):
        mailbox = self.service.gmail
        with patch.object(mailbox, "client", return_value={"client_id": "fixture", "client_secret": "fixture"}), \
             patch("voicepi.gmail_oauth.google_json", return_value={"scope": READONLY +
                   " https://www.googleapis.com/auth/gmail.send", "access_token": "fixture"}):
            with self.assertRaisesRegex(InputError, "limited to Gmail read"):
                mailbox.finish("fake-code", "http://127.0.0.1:18797/setup/gmail/callback", "test-verifier")
        self.assertFalse(mailbox.connected())

    async def test_gmail_search_accepts_a_no_content_response(self):
        mailbox = self.service.gmail
        with patch.object(mailbox, "_credentials", return_value=("fixture", "binding")), \
             patch("voicepi.gmail_oauth.http.client.HTTPSConnection") as connection:
            connection.return_value.getresponse.return_value.status = 204
            self.assertEqual(mailbox.search_subject("No matches"), [])
            with self.assertRaisesRegex(InputError, "HTTP 204"):
                google_json(GMAIL_HOST, API + "profile", token="fixture")

    async def test_gmail_menu_website_uses_meal_sheets_and_private_preview(self):
        from html import escape

        def sheet(rows):
            xml_rows = []
            for number, values in enumerate(rows, 1):
                cells = "".join(f'<c r="{column}{number}" t="inlineStr"><is><t>{escape(value)}</t></is></c>'
                                for column, value in values.items())
                xml_rows.append(f'<row r="{number}">{cells}</row>')
            return "<worksheet><sheetData>" + "".join(xml_rows) + "</sheetData></worksheet>"

        raw = bundle({
            "xl/workbook.xml": ('<workbook xmlns:r="urn:r"><sheets><sheet name="April 2026" r:id="r1"/>'
                                '<sheet name="Diet records" r:id="r2"/></sheets></workbook>'),
            "xl/_rels/workbook.xml.rels": ('<Relationships><Relationship Id="r1" Target="worksheets/sheet1.xml"/>'
                                           '<Relationship Id="r2" Target="worksheets/sheet2.xml"/></Relationships>'),
            "xl/worksheets/sheet1.xml": sheet([{"B":"Monday","C":"Tuesday"}, {"B":"Private birthday note"},
                                             {"A":"Breakfast","B":"Garlic rice","C":"Eggs"},
                                             {"A":"Dinner","B":"Stew & rice","C":"<script>Example</script>"}]),
            "xl/worksheets/sheet2.xml": sheet([{"A":"Internal diet records","B":"Private name"}]),
        })
        message = EmailMessage()
        message["Subject"] = "MENU"
        message.set_content("")
        message.add_attachment(raw, maintype="application", subtype="vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                               filename="Cycle Menu.xlsx")
        question = "In my Gmail, look for the message with subject menu. Generate a website featuring the One L Cycle menu."
        headers = {"X-Conversation":"menu-owner"}
        with patch.object(self.service.gmail, "connected", return_value=True), \
             patch.object(self.service.gmail, "search_subject", return_value=[{"subject":"MENU","uid":"menu",
                                                                              "uid_validity":"test"}]) as search, \
             patch.object(self.service.gmail, "get_message", return_value=(message,message.as_bytes())) as fetch:
            response = await self.client.post("/api/turn", json={"conversation":"menu-owner", "question":question})
            job = (await response.json())["id"]
            for _ in range(150):
                response = await self.client.get(f"/api/jobs/{job}", headers=headers)
                view = await response.json()
                if view["stage"] in {"completed","failed"}:
                    break
                await asyncio.sleep(.01)
            self.assertEqual(view["stage"], "completed", view)
            outcome = view["result"]
            self.assertEqual(outcome["mail_menu_site"]["menu_entries"], 4)
            self.assertEqual(outcome["mail_menu_site"]["source_sha256"], sha(raw))
            self.assertEqual(outcome["evidence"][0]["locator"], "April 2026!B3")
            artifact, = outcome["artifacts"]
            response = await self.client.get(artifact["url"], headers=headers)
            html = await response.read()
            self.assertEqual(sha(html), artifact["sha256"])
            self.assertIn(b"One L Cycle menu", html)
            self.assertIn(b"Stew &amp; rice", html)
            self.assertIn(b"&lt;script&gt;", html)
            self.assertNotIn(b"<script>", html)
            self.assertNotIn(b"Private", html)
            self.assertEqual((await self.client.get(artifact["url"], headers={"X-Conversation":"other"})).status, 400)
            self.assertEqual((await self.client.get(artifact["url"] + "?preview=wrong")).status, 400)
            preview = await self.client.get(artifact["preview_url"])
            self.assertEqual(await preview.read(), html)
            self.assertIn("sandbox", preview.headers["Content-Security-Policy"])
            self.assertNotIn(artifact["preview_url"], self.service.receipts.read_text(encoding="utf-8"))
            self.assertEqual((search.call_count, fetch.call_count), (1, 1))
            self.assertEqual(self.service.hermes.calls, [])
            publication = {"repository":"test-owner/test-menu","branch":"main","path":"index.html",
                           "commit":"a"*40,"verified":True,"existing":False,
                           "url":"https://github.com/test-owner/test-menu/blob/" + "a"*40 + "/index.html"}
            with patch.object(self.service.github, "login", return_value="test-owner"), \
                 patch.object(self.service.github, "publish_site", return_value=publication) as publish:
                request = "Push the website to my GitHub repository test-owner/test-menu."
                started = await self.client.post("/api/turn", json={"conversation":"menu-owner","question":request})
                job = (await started.json())["id"]
                for _ in range(150):
                    response = await self.client.get(f"/api/jobs/{job}", headers=headers)
                    view = await response.json()
                    if view["stage"] in {"completed","failed"}:
                        break
                    await asyncio.sleep(.01)
                self.assertEqual(view["stage"], "completed", view)
                self.assertEqual(view["result"]["github_publication"]["source_sha256"], sha(html))
                self.assertEqual(publish.call_args.args[:2], ("test-owner/test-menu", html))
                self.assertEqual(self.service.hermes.calls, [])
            created = {"repository":"test-owner/menu","private":True,"created":True,
                       "url":"https://github.com/test-owner/menu"}
            with patch.object(self.service.github, "login", return_value="test-owner"), \
                 patch.object(self.service.github, "create_repository", return_value=created) as create, \
                 patch.object(self.service.github, "publish_site",
                              return_value={**publication, "repository":"test-owner/menu"}) as publish:
                async def submit(owner, question):
                    started = await self.client.post("/api/turn", json={"conversation":owner,"question":question})
                    return (await started.json())["id"]

                async def result(owner, job):
                    for _ in range(150):
                        reply = await self.client.get(f"/api/jobs/{job}", headers={"X-Conversation":owner})
                        view = await reply.json()
                        if view["stage"] in {"completed","failed"}:
                            self.assertEqual(view["stage"], "completed", view)
                            return view["result"]
                        await asyncio.sleep(.01)
                    self.fail("Menu turn did not complete")

                async def ask(owner, question):
                    return await result(owner, await submit(owner, question))

                standalone = await ask("menu-owner", "Create a repository called menu in my GitHub, then push the website there.")
                self.assertEqual(standalone["github_repository"], created)
                self.assertEqual(standalone["github_publication"]["source_sha256"], sha(html))
                self.assertEqual(publish.call_args.args[:2], ("test-owner/menu", html))

                combined = (
                    "In my Gmail, look for the message subject menu and then create a website based on the 1L cycle menu. "
                    "And then create a repository called menu in my GitHub and push the website there.",
                    "In my Gmail, find the message with the subject menu. Then create a website based on the attachment "
                    "1L cycle menu. Then create a repository in my GitHub entitled menu and push the website you created there.",
                )
                for index, prompt in enumerate(combined):
                    owner = f"combined-{index}"
                    workflow = await ask(owner, prompt)
                    self.assertEqual(workflow["status"], "local", workflow)
                    self.assertEqual(workflow["mail_menu_site"]["subject"], "MENU")
                    self.assertEqual(workflow["github_repository"], created)
                    fresh, = workflow["artifacts"]
                    page = await self.client.get(fresh["url"], headers={"X-Conversation":owner})
                    site = await page.read()
                    self.assertEqual(sha(site), workflow["github_publication"]["source_sha256"])
                    self.assertEqual(publish.call_args.args[:2], ("test-owner/menu", site))
                    self.assertTrue(publish.call_args.kwargs["require_private"])
                self.assertEqual(create.call_count, 3)
                self.assertEqual(publish.call_count, 3)

                from threading import Event
                entered, release = Event(), Event()

                def delayed_search(subject):
                    self.assertEqual(subject, "menu")
                    if not entered.is_set():
                        entered.set()
                        release.wait(3)
                    return [{"subject":"MENU","uid":"menu","uid_validity":"test"}]

                with patch.object(self.service.gmail, "search_subject", side_effect=delayed_search):
                    await submit("split", "In my Gmail look for the message the subject is menu.")
                    self.assertTrue(await asyncio.to_thread(entered.wait, 2))
                    try:
                        follow = await submit("split", "Create a website based on the OneCycle menu.")
                    finally:
                        release.set()
                    split = await result("split", follow)
                self.assertEqual(split["mail_menu_site"]["subject"], "MENU")
                self.assertNotIn("github_repository", split)
                pushed = await ask("split", "Then create a repository called menu in my GitHub and push the website there.")
                self.assertEqual(pushed["github_publication"]["source_sha256"], split["artifacts"][0]["sha256"])

                skipped = await ask("menu-owner", "Do not create a repository named menu. Then push the website to my GitHub.")
                self.assertNotIn("github_repository", skipped)
                self.assertEqual(create.call_count, 4)
                self.assertEqual(publish.call_count, 4)

    async def test_github_connection_validates_identity_without_exposing_token(self):
        import re

        token = "github_pat_" + "testFixture1234567890" * 2
        navigation = {"Sec-Fetch-Mode":"navigate", "Sec-Fetch-Dest":"document"}
        external = {"Origin":"https://example.org"}
        embedded_open = await self.client.get("/setup/github", headers=external)
        self.assertEqual(embedded_open.status, 200)
        self.assertNotIn("Access-Control-Allow-Origin", embedded_open.headers)
        framed = await self.client.get("/setup/github", headers={**navigation, **external, "Sec-Fetch-Dest":"iframe"})
        self.assertIn("frame-ancestors 'none'", framed.headers["Content-Security-Policy"])
        page = await self.client.get("/setup/github", headers={**navigation, **external})
        self.assertEqual(page.status, 200)
        state = re.search(r'name="state" value="([^"]+)"', await page.text())[1]
        origin = str(self.client.make_url("/").origin())
        headers = {"Origin": origin, "Cookie": f"voicepi_github_setup={state}"}
        same_origin_form = {**headers, **navigation, "Origin":"null", "Sec-Fetch-Site":"same-origin"}
        with patch("voicepi.github_account.github_json", return_value={"login":"test-owner"}) as api:
            posted_from_elsewhere = await self.client.post(
                "/setup/github", data={"state":state,"token":token},
                headers={**same_origin_form,"Sec-Fetch-Site":"cross-site"},
            )
            self.assertEqual(posted_from_elsewhere.status, 403)
            wrong = await self.client.post("/setup/github", data={"state":"different","token":token},
                                           headers=same_origin_form)
            self.assertEqual(wrong.status, 400)
            self.assertEqual(api.call_count, 0)
            reply = await self.client.post("/setup/github", data={"state":state,"token":token},
                                           headers=same_origin_form, allow_redirects=False)
            self.assertEqual(reply.status, 303)
            api.assert_called_once_with("/user", token)
        connected = await self.client.get("/setup/github")
        html = await connected.text()
        self.assertIn("test-owner", html)
        self.assertNotIn(token, html)

    async def test_github_website_commit_scopes_and_verifies_bytes(self):
        import base64
        import hashlib
        from threading import Event
        from voicepi.github_account import destination

        raw = b"<!doctype html><title>Fixture menu</title>"
        blob = hashlib.sha1(f"blob {len(raw)}\0".encode() + raw, usedforsecurity=False).hexdigest()
        commit = "a" * 40
        token = "github_pat_" + "testFixture1234567890" * 2
        account = self.service.github
        repo = "test-owner/test-menu"
        self.assertEqual(destination("Push the menu website to https://github.com/Test-Owner/Test-Menu."), repo)
        self.assertEqual(destination("Push the menu website to my GitHub."), "")
        with patch.object(account, "saved", return_value={"login":"test-owner","token":token}), \
             patch("voicepi.github_account.github_json", side_effect=[
                 {"full_name":repo,"default_branch":"main"}, None, {"commit":{"sha":commit}},
                 {"sha":blob,"encoding":"base64","content":base64.b64encode(raw).decode()},
             ]) as api:
            result = account.publish_site(repo, raw, Event())
            self.assertTrue(result["verified"])
            self.assertEqual(result["commit"], commit)
            self.assertEqual(api.call_args_list[2].kwargs["payload"]["content"], base64.b64encode(raw).decode())
            self.assertTrue(api.call_args_list[3].args[0].endswith(f"?ref={commit}"))
        with patch.object(account, "saved", return_value={"login":"test-owner","token":token}), \
             patch("voicepi.github_account.github_json", side_effect=[
                 {"full_name":repo,"default_branch":"main"}, {"type":"file","sha":"b"*40},
             ]) as api:
            with self.assertRaisesRegex(InputError, "replace index.html"):
                account.publish_site(repo, raw, Event())
            self.assertFalse(any("payload" in call.kwargs for call in api.call_args_list))

    async def test_github_creation_is_explicit_private_and_retryable(self):
        from threading import Event
        from voicepi.github_account import CREATE_REPOSITORY, GitHubHTTPError

        account = self.service.github
        repo = "test-owner/menu"
        token = "github_pat_" + "testFixture1234567890" * 2
        credentials = {"login":"test-owner","token":token}
        private = {"full_name":repo,"private":True}
        self.assertIsNone(CREATE_REPOSITORY.fullmatch("Push the website to my GitHub repository test-owner/menu."))
        self.assertIsNone(CREATE_REPOSITORY.fullmatch("Can you create a private GitHub repository named menu?"))
        with patch.object(account, "saved", return_value=credentials), \
             patch("voicepi.github_account.github_json", side_effect=[None, private]) as api:
            result = account.create_repository(repo, Event())
            self.assertEqual(result, {"repository":repo,"private":True,"created":True,
                                      "url":"https://github.com/test-owner/menu"})
            self.assertEqual(api.call_args_list, [
                call("/repos/test-owner/menu", token, absent=True),
                call("/user/repos", token, method="POST", payload={"name":"menu","private":True,"auto_init":True}),
            ])
        with patch.object(account, "saved", return_value=credentials), \
             patch("voicepi.github_account.github_json", return_value=private) as api:
            self.assertFalse(account.create_repository(repo, Event())["created"])
            api.assert_called_once_with("/repos/test-owner/menu", token, absent=True)
        with patch.object(account, "saved", return_value=credentials), \
             patch("voicepi.github_account.github_json", side_effect=[None, GitHubHTTPError(403, "")]):
            with self.assertRaisesRegex(InputError, "Repository creation write access"):
                account.create_repository(repo, Event())
        with patch.object(account, "saved", return_value=credentials), \
             patch("voicepi.github_account.github_json", side_effect=GitHubHTTPError(404, "")) as api:
            with self.assertRaisesRegex(InputError, "explicitly ask to create it"):
                account.publish_site(repo, b"<!doctype html>", Event())
            api.assert_called_once_with("/repos/test-owner/menu", token)

    async def test_gmail_excel_attachments_are_saved_and_ranked_from_rows(self):
        def excel(label, rows):
            values = []
            for number, (name, amount) in enumerate(rows, 1):
                value = (f'<c r="D{number}" t="inlineStr"><is><t>{amount}</t></is></c>' if number == 1 else
                         f'<c r="D{number}"><v>{amount}</v></c>')
                values.append(f'<row r="{number}"><c r="B{number}" t="inlineStr"><is><t>{name}</t></is></c>{value}</row>')
            return bundle({
                "xl/workbook.xml": f'<workbook xmlns:r="urn:r"><sheets><sheet name="{label}" r:id="rId1"/></sheets></workbook>',
                "xl/_rels/workbook.xml.rels": '<Relationships><Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>',
                "xl/worksheets/sheet1.xml": "<worksheet><sheetData>" + "".join(values) + "</sheetData></worksheet>",
            })

        january = excel("Relief", [("Name", "Amount"), ("Example Recipient", "60.20"), ("Another Recipient", "70"),
                                    ("", "900"), ("Grand Total", "1030.20")])
        february = excel("Donations", [("Recipient", "Amount received"), ("example recipient", "20.15")])
        message = EmailMessage()
        message["Subject"] = "ASSISTANCE"
        message.set_content("Please see both attached workbooks.")
        for name, raw in (("January.xlsx", january), ("February.xlsx", february)):
            message.add_attachment(raw, maintype="application",
                                   subtype="vnd.openxmlformats-officedocument.spreadsheetml.sheet", filename=name)
        question = ("Go to my email, find the email with subject title assistance, download the two Excel files, "
                    "and tell me who got the highest donations.")

        with patch.object(self.service.gmail, "connected", return_value=True), \
             patch.object(self.service.gmail, "search_subject", return_value=[{"subject":"ASSISTANCE","uid":"msg",
                                                                              "uid_validity":"test"}]) as search, \
             patch.object(self.service.gmail, "get_message", return_value=(message, message.as_bytes())) as get:
            started = await self.client.post("/api/turn", json={"conversation":"mail-owner", "question":question,
                                                                  "allow_web":False})
            job_id = (await started.json())["id"]
            headers = {"X-Conversation":"mail-owner"}
            for _ in range(120):
                response = await self.client.get(f"/api/jobs/{job_id}", headers=headers)
                job = await response.json()
                if job["stage"] in {"completed","failed"}:
                    break
                await asyncio.sleep(.01)
            self.assertEqual(job["stage"], "completed", job)
            result = job["result"]
            self.assertEqual(result["status"], "answered", result)
            self.assertIn("Example Recipient had the highest recorded total, 80.35", result["answer"])
            self.assertEqual(result["gmail_workbooks"]["unassigned_rows"], 1)
            self.assertEqual(result["gmail_workbooks"]["named_rows"], 3)
            self.assertEqual({item["locator"] for item in result["evidence"] if item["kind"] == "document"},
                             {"Relief!B2, D2", "Donations!B2, D2"})
            for item, raw in zip(result["artifacts"], (january, february)):
                download = await self.client.get(item["url"], headers=headers)
                self.assertEqual(await download.read(), raw)
                denied = await self.client.get(item["url"], headers={"X-Conversation":"another"})
                self.assertEqual(denied.status, 400)
                self.assertEqual((await self.client.get(item["url"])).status, 400)
            search.assert_called_once_with("assistance")
            get.assert_called_once_with("msg", "test")
            self.assertEqual(self.service.hermes.calls, [])
            started = await self.client.post("/api/turn", json={
                "conversation":"mail-owner", "question":"How much was the total financial assistance?"})
            job = (await started.json())["id"]
            for _ in range(120):
                response = await self.client.get(f"/api/jobs/{job}", headers=headers)
                total = await response.json()
                if total["stage"] in {"completed","failed"}:
                    break
                await asyncio.sleep(.01)
            self.assertEqual(total["stage"], "completed", total)
            summary = total["result"]
            self.assertEqual(summary["mail_workbook_query"]["calculated_total"], "1050.35")
            self.assertEqual(summary["mail_workbook_query"]["numeric_rows"], 4)
            self.assertEqual(summary["mail_workbook_query"]["control_totals"], [{"sheet":"Relief","cell":"D5","agrees":True}])
            self.assertIn("900 without a named recipient", summary["answer"])
            search.assert_called_once_with("assistance")
            get.assert_called_once_with("msg", "test")
            self.assertEqual(self.service.hermes.calls, [])

    async def test_mail_workbook_staff_followups_keep_conversation_scope(self):
        roster = bundle({
            "xl/workbook.xml": '<workbook xmlns:r="urn:r"><sheets><sheet name="Personnel audit" r:id="rId1"/></sheets></workbook>',
            "xl/_rels/workbook.xml.rels": '<Relationships><Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>',
            "xl/worksheets/sheet1.xml": (
                '<worksheet><sheetData><row r="1">'
                '<c r="B1" t="inlineStr"><is><t>Name</t></is></c>'
                '<c r="C1" t="inlineStr"><is><t>Employee Information</t></is></c>'
                '<c r="D1" t="inlineStr"><is><t>Job Description</t></is></c></row>'
                '<row r="2"><c r="B2" t="inlineStr"><is><t>Rivera Diaz, Lena</t></is></c></row>'
                '</sheetData></worksheet>'),
        })
        assets = self.service._save_mail_attachments("staff-fixture", [("Staff checklist.xlsx", roster)])
        self.service.open_mail_workbooks["owner"] = tuple(assets)

        async def ask(question, owner):
            started = await self.client.post("/api/turn", json={"conversation":owner, "question":question})
            job = (await started.json())["id"]
            for _ in range(120):
                response = await self.client.get(f"/api/jobs/{job}", headers={"X-Conversation":owner})
                turn = await response.json()
                if turn["stage"] in {"completed","failed"}:
                    self.assertEqual(turn["stage"], "completed", turn)
                    return turn["result"]
                await asyncio.sleep(.01)
            self.fail("Staff lookup did not settle")

        overview = await ask("What information do you have regarding staff?", "owner")
        self.assertEqual(overview["mail_workbook_query"]["kind"], "staff_overview")
        self.assertNotIn("Lena", overview["answer"])
        prompt = "What information do you have regarding the staff named Lena Rivera?"
        named = await ask(prompt, "owner")
        self.assertIn("Rivera Diaz, Lena", named["answer"])
        self.assertIn("other checklist fields on that row are blank", named["answer"])
        self.assertEqual([item["locator"] for item in named["evidence"]], ["Personnel audit!B2","Personnel audit!C2:D2"])
        self.assertFalse(self.service.hermes.calls)
        private = await ask(prompt, "other")
        self.assertNotIn("Rivera Diaz, Lena", private["answer"])
        self.assertNotIn("mail_workbook_query", private)
        await ask("Goodbye.", "owner")
        self.assertNotIn("owner", self.service.open_mail_workbooks)

    async def test_gmail_pdf_exam_works_for_fused_subject_and_split_spoken_request(self):
        from io import BytesIO
        from threading import Event
        from pypdf import PdfReader
        from deploy.verify_pi import pdf

        climate = pdf("Exercise 1: Interpret the estimate) Tj 0 -23 Td (Problem. Compute the mean of 3 and 9.) Tj 0 -23 Td "
                      "(Answer and reasoning.) Tj 0 -23 Td (The mean is 6.) Tj 0 -23 Td (Page 1")
        energy = pdf("Exercise 1: Convert units) Tj 0 -23 Td (Problem. Convert 2 hours to minutes.) Tj 0 -23 Td "
                     "(Answer and reasoning.) Tj 0 -23 Td (There are 120 minutes.) Tj 0 -23 Td (Page 1")
        message = EmailMessage()
        message["Subject"] = "CS 303 EXAM"
        message.set_content("See the practice materials.")
        for name, raw in (("Climate.pdf", climate), ("Energy.pdf", energy)):
            message.add_attachment(raw, maintype="application", subtype="pdf", filename=name)
        split_ask = "Download the PDF files and create a mock exam. Include the answer key. Show it here."
        export_ask = "Generate the PDF of the mock exam and the PDF of the answer key. So I can download them."
        reached, release_search = Event(), Event()
        selection = {"subject":"CS 303 EXAM","uid":"mock-inbox","uid_validity":"test"}

        def search(subject):
            if subject.casefold() == "cs303 exam":
                if not reached.is_set():
                    reached.set()
                    release_search.wait(4)
                return []
            self.assertEqual(subject.casefold(), "cs 303 exam")
            return [selection]

        async def submit(question, owner):
            response = await self.client.post("/api/turn", json={"conversation":owner,"question":question})
            return (await response.json())["id"]

        async def result(job, owner):
            for _ in range(160):
                response = await self.client.get(f"/api/jobs/{job}", headers={"X-Conversation":owner})
                view = await response.json()
                if view["stage"] in {"completed","failed"}:
                    self.assertEqual(view["stage"], "completed", view)
                    return view["result"]
                await asyncio.sleep(.01)
            self.fail("Mock exam did not settle")

        with patch.object(self.service.gmail, "connected", return_value=True), \
             patch.object(self.service.gmail, "search_subject", side_effect=search) as search_mail, \
             patch.object(self.service.gmail, "get_message", return_value=(message,message.as_bytes())) as get_message:
            await submit("In my Gmail, find the message with subject CS303 exam.", "owner")
            self.assertTrue(await asyncio.to_thread(reached.wait, 2))
            follow = await submit(split_ask, "owner")
            release_search.set()
            exam = await result(follow, "owner")
            self.assertEqual(exam["status"], "answered", exam)
            self.assertEqual(exam["mail_exam"]["question_count"], 2)
            self.assertEqual([q["answer"] for q in exam["mock_exam"]], ["The mean is 6.", "There are 120 minutes."])
            self.assertEqual([q["source"] for q in exam["mock_exam"]], ["Climate.pdf", "Energy.pdf"])
            for artifact, source in zip(exam["artifacts"], (climate, energy)):
                downloaded = await self.client.get(artifact["url"], headers={"X-Conversation":"owner"})
                self.assertEqual(await downloaded.read(), source)
            isolated = await self.client.get(exam["artifacts"][0]["url"], headers={"X-Conversation":"other"})
            self.assertEqual(isolated.status, 400)
            mail_calls = (search_mail.call_count, get_message.call_count)
            unowned = await result(await submit(export_ask, "other"), "other")
            self.assertEqual(unowned["status"], "clarification")
            with patch("voicepi.exam_pdf.exercise_crops", return_value={}):
                exported = await result(await submit(export_ask, "owner"), "owner")
                self.assertEqual(exported["status"], "local", exported)
                self.assertNotIn("mock_exam", exported)
                self.assertEqual(exported["mail_exam_export"]["question_count"], 2)
                self.assertEqual(exported["mail_exam_export"]["source_sha256"],
                                 [artifact["sha256"] for artifact in exam["artifacts"]])
                self.assertEqual([item["name"] for item in exported["artifacts"]], ["Mock exam.pdf", "Answer key.pdf"])
                texts = []
                for item in exported["artifacts"]:
                    response = await self.client.get(item["url"], headers={"X-Conversation":"owner"})
                    raw = await response.read()
                    self.assertEqual(sha(raw), item["sha256"])
                    texts.append(" ".join(page.extract_text() for page in PdfReader(BytesIO(raw)).pages))
                    isolated = await self.client.get(item["url"], headers={"X-Conversation":"other"})
                    self.assertEqual(isolated.status, 400)
                self.assertIn("Compute the mean of 3 and 9.", texts[0])
                self.assertIn("Convert 2 hours to minutes.", texts[0])
                self.assertNotIn("The mean is 6.", texts[0])
                self.assertIn("The mean is 6.", texts[1])
                self.assertIn("There are 120 minutes.", texts[1])
                self.assertIn("Climate.pdf", texts[1])
                key_only = await result(await submit("Export the answer key as a PDF.", "owner"), "owner")
                self.assertEqual([item["name"] for item in key_only["artifacts"]], ["Answer key.pdf"])
            self.assertEqual((search_mail.call_count, get_message.call_count), mail_calls)
            await result(await submit("Goodbye.", "owner"), "owner")
            after_stop = await result(await submit(export_ask, "owner"), "owner")
            self.assertEqual(after_stop["status"], "clarification")
            direct = await submit("In my Gmail, find the message with subject CS 303 exam, download the files and create a mock exam.", "direct")
            self.assertEqual((await result(direct, "direct"))["mail_exam"]["question_count"], 2)
            self.assertEqual(self.service.hermes.calls, [])

    async def test_gmail_exam_combines_creation_and_export_and_reuses_pdf_links(self):
        from deploy.verify_pi import pdf

        message = EmailMessage()
        message["Subject"] = "CS 303 EXAM"
        message.set_content("See the practice materials.")
        source = pdf("Exercise 1: Convert units) Tj 0 -23 Td (Problem. Convert 2 hours to minutes.) Tj 0 -23 Td "
                     "(Answer and reasoning.) Tj 0 -23 Td (There are 120 minutes.) Tj 0 -23 Td (Page 1")
        message.add_attachment(source, maintype="application", subtype="pdf", filename="Notes.pdf")
        selection = {"subject":"CS 303 EXAM","uid":"mock-inbox","uid_validity":"test"}
        combined = ("In my Gmail, find the message with subject CS 303 exam, download the PDF files and create a mock exam. "
                    "Also create an answer key. For the mock exam, make sure you create the PDF for the mock exam "
                    "and also a PDF for the answer key so that I can download both.")
        follow = ("Generate a PDF based on the mock exam that you created and a PDF based on the answer key "
                  "that you created so that I can download both.")

        async def ask(question, owner):
            response = await self.client.post("/api/turn", json={"conversation":owner,"question":question})
            job = (await response.json())["id"]
            for _ in range(240):
                response = await self.client.get(f"/api/jobs/{job}", headers={"X-Conversation":owner})
                view = await response.json()
                if view["stage"] in {"completed","failed"}:
                    self.assertEqual(view["stage"], "completed", view)
                    return view["result"]
                await asyncio.sleep(.01)
            self.fail("Exam turn did not settle")

        with patch.object(self.service.gmail, "connected", return_value=True), \
             patch.object(self.service.gmail, "search_subject", return_value=[selection]) as search, \
             patch.object(self.service.gmail, "get_message", return_value=(message,message.as_bytes())) as fetch:
            together = await ask(combined, "together")
            self.assertEqual([item["name"] for item in together["artifacts"]],
                             ["Notes.pdf", "Mock exam.pdf", "Answer key.pdf"])
            self.assertEqual(together["mail_exam_export"]["question_count"], len(together["mock_exam"]))
            for index, artifact in enumerate(together["artifacts"]):
                self.assertTrue(artifact["url"].endswith(f"/{index}"))
                response = await self.client.get(artifact["url"], headers={"X-Conversation":"together"})
                self.assertEqual(response.status, 200)
                self.assertEqual(sha(await response.read()), artifact["sha256"])
            repeated = await ask(follow, "together")
            self.assertEqual(repeated["artifacts"], together["artifacts"][1:])

            inline = await ask("In my Gmail, find the message with subject CS 303 exam and download the files "
                                    "to create a mock exam with an answer key.", "steps")
            self.assertEqual([item["name"] for item in inline["artifacts"]], ["Notes.pdf"])
            separately = await ask(follow, "steps")
            self.assertEqual([item["name"] for item in separately["artifacts"]], ["Mock exam.pdf", "Answer key.pdf"])
            located = await ask("Where can I find the mock exam PDF?", "steps")
            self.assertEqual(located["artifacts"], separately["artifacts"][:1])
            self.assertTrue(located["exam_pdf_links"]["reused"])
            self.assertNotIn("mock_exam", separately)
            self.assertNotIn("mock_exam", located)
            self.assertEqual((search.call_count, fetch.call_count), (2, 2))
            retry = await ask("Let's do it again. I will give again the instructions.", "steps")
            self.assertEqual(retry["answer"], "")
            self.assertEqual(retry["status"], "local")
            self.assertEqual(self.service.hermes.calls, [])

    async def test_gmail_github_zip_is_extracted_before_answering(self):
        message = EmailMessage()
        message.set_content('Here is the ZIP: <a href="https://github.com/example/project">Project</a>', subtype="html")
        asset = "https://github.com/example/project/releases/download/test/reference.zip"
        file = bundle({"papers/final.md": "The project used 4,200 ships in 2023. The final analysis measured throughput and docking delays across all participating harbor districts over two seasons.",
                       "README.md": "Describes the fixture sources.",
                       "data/fixture.h5": b"\x89HDF\r\n\x1a\n" + b"dataset fixture"})
        release = {"assets": [{"browser_download_url": asset, "digest": "sha256:" + sha(file)}]}

        def fetch(url, headers=None, **kwargs):
            if "/releases/tags/" in url:
                return json.dumps(release).encode(), "application/json", url
            if url.startswith("https://api.github.com/"):
                return json.dumps([release]).encode(), "application/json", url
            self.assertEqual(url, asset)
            kwargs["output"].write(file)
            return len(file), "application/zip", url

        async def request(owner):
            question = "In my Gmail, find the email with the subject ‘ZIP FILE’. Follow its GitHub link, download and extract the ZIP, then summarize the project. Read to me that summary."
            response = await self.client.post("/api/turn", json={"conversation": owner, "question": question,
                                                                  "allow_web": True})
            self.assertEqual(response.status, 202)
            identity = (await response.json())["id"]
            for _ in range(120):
                progress = await self.client.get(f"/api/jobs/{identity}", headers={"X-Conversation": owner})
                job = await progress.json()
                if job["stage"] in {"completed", "failed"}:
                    break
                await asyncio.sleep(.01)
            self.assertEqual(job["stage"], "completed", job)
            return job["result"]

        with patch.object(self.service.gmail, "connected", return_value=True), \
             patch.object(self.service.gmail, "search_subject", return_value=[{"subject": "ZIP FILE", "uid": "one",
                 "uid_validity": "test"}]) as search, \
             patch.object(self.service.gmail, "get_message", return_value=(message, message.as_bytes())), \
             patch("voicepi.archive.fetch_public", side_effect=fetch):
            result = await request("owner")
            self.assertEqual(result["status"], "answered", result)
            self.assertEqual(result["evidence"][0]["archive_member"], "papers/final.md")
            receipt = result["archive"]
            self.assertEqual(receipt["download_mode"], "complete")
            self.assertEqual(receipt["downloaded_bytes"], len(file))
            self.assertFalse(receipt["reused_download"])
            self.assertIn("data/fixture.h5", receipt["extracted_members"])
            original = self.service.archives / sha(file) / "source.zip"
            self.assertEqual(original.read_bytes(), file)
            with patch.object(self.service.hermes, "ask", side_effect=BackendError("Hermes exceeded the answer deadline")):
                recovered = await request("new-conversation")
            self.assertEqual(recovered["status"], "answered")
            self.assertEqual(recovered["summary_method"], "extractive")
            self.assertIn("papers/final.md", {item["archive_member"] for item in recovered["evidence"]})
            self.assertTrue(recovered["archive"]["reused_download"])
            attachment = await self.client.get(recovered["artifacts"][0]["url"])
            self.assertEqual(await attachment.read(), file)
            self.assertEqual(search.call_args_list, [call("ZIP FILE"), call("ZIP FILE")])

    async def test_full_archive_returns_verified_zip_and_dataset_downloads(self):
        from deploy.verify_pi import pdf

        data = b"\x89HDF\r\n\x1a\n" + b"fixture dataset bytes"
        payload = bundle({"papers/final.md": "The extracted project's fleet had 4,200 ships in 2023.",
                          "papers/validation.pdf": pdf("The project evaluated three models for ship counts."),
                          "results/validation.csv": "Model,Error\nBaseline,25\nForecast,10", "data/fixture.h5": data})
        url = "https://example.com/reference.zip"

        def fetch(source, **options):
            self.assertEqual(source, url)
            options["output"].write(payload)
            options["progress"](len(payload), len(payload))
            return len(payload), "application/zip", source

        with patch("voicepi.archive.fetch_public", side_effect=fetch):
            response = await self.client.post("/api/turn", json={"conversation": "owner", "allow_web": True,
                "question": f"Download the full ZIP from {url} including the dataset."})
            identity = (await response.json())["id"]
            for _ in range(150):
                progress = await self.client.get(f"/api/jobs/{identity}", headers={"X-Conversation": "owner"})
                job = await progress.json()
                if job["stage"] in {"completed", "failed"}:
                    break
                await asyncio.sleep(.01)
        self.assertEqual(job["stage"], "completed", job)
        receipt = job["result"]["archive"]
        self.assertEqual((receipt["download_mode"], receipt["downloaded_bytes"]), ("complete", len(payload)))
        original, dataset = job["result"]["artifacts"]
        self.assertEqual(await (await self.client.get(original["url"])).read(), payload)
        self.assertEqual(await (await self.client.get(dataset["url"])).read(), data)
        self.assertEqual(self.service.hermes.calls, [])
        response = await self.client.post("/api/turn", json={"conversation": "listing-owner",
            "question": "List the files that were extracted from my reference zip file."})
        identity = (await response.json())["id"]
        for _ in range(100):
            progress = await self.client.get(f"/api/jobs/{identity}", headers={"X-Conversation": "listing-owner"})
            listing = await progress.json()
            if listing["stage"] in {"completed", "failed"}:
                break
            await asyncio.sleep(.01)
        self.assertTrue(listing["result"]["archive"]["inventory"])
        self.assertEqual(set(listing["result"]["archive"]["extracted_members"]),
                         {"papers/final.md", "papers/validation.pdf", "results/validation.csv", "data/fixture.h5"})
        response = await self.client.post("/api/turn", json={"conversation": "fresh-conversation",
            "question": "How many ships did the extracted project have?"})
        identity = (await response.json())["id"]
        for _ in range(100):
            progress = await self.client.get(f"/api/jobs/{identity}", headers={"X-Conversation": "fresh-conversation"})
            job = await progress.json()
            if job["stage"] in {"completed", "failed"}:
                break
            await asyncio.sleep(.01)
        self.assertEqual(job["result"]["status"], "answered", job)
        self.assertEqual(job["result"]["evidence"][0]["archive_member"], "papers/final.md")

        attempts = []

        def archive_comparison(instructions, raw, **options):
            value = json.loads(raw)
            if instructions == CHECK_POLICY:
                return json.dumps({"approved": list(range(len(value["claims"])))})
            records = {Path(item["archive_member"]).suffix: item for item in value["evidence"]}
            self.assertEqual(set(records), {".pdf", ".csv"})
            attempts.append(value["question"])
            # A first draft that skips the CSV must be retried with both originals.
            selected = [records[".pdf"]] if len(attempts) == 1 else list(records.values())
            return json.dumps({"status": "answered", "claims": [
                {"text": item["text"], "role": item["kind"], "supports": [{"id": item["evidence_id"], "quote": item["text"]}]}
                for item in selected]})

        with patch.object(self.service.hermes, "ask", side_effect=archive_comparison):
            response = await self.client.post("/api/turn", json={"conversation": "new-owner",
                "question": "Compare the paper and CSV results from the extracted project."})
            identity = (await response.json())["id"]
            for _ in range(100):
                progress = await self.client.get(f"/api/jobs/{identity}", headers={"X-Conversation": "new-owner"})
                job = await progress.json()
                if job["stage"] in {"completed", "failed"}:
                    break
                await asyncio.sleep(.01)
        self.assertEqual(len(attempts), 2)
        self.assertEqual({item["archive_member"] for item in job["result"]["evidence"]},
                         {"papers/validation.pdf", "results/validation.csv"})

        with patch.object(self.service.hermes, "ask", side_effect=BackendError("Test provider outage")):
            response = await self.client.post("/api/turn", json={"conversation": "offline-owner",
                "question": "Compare the paper and CSV results from the extracted project."})
            identity = (await response.json())["id"]
            for _ in range(100):
                progress = await self.client.get(f"/api/jobs/{identity}", headers={"X-Conversation": "offline-owner"})
                job = await progress.json()
                if job["stage"] in {"completed", "failed"}:
                    break
                await asyncio.sleep(.01)
        self.assertTrue(job["result"]["comparison_fallback"])
        self.assertEqual({item["archive_member"] for item in job["result"]["evidence"]},
                         {"papers/validation.pdf", "results/validation.csv"})

        response = await self.client.post("/api/turn", json={"conversation": "new-owner",
            "question": "How big is the dataset?"})
        identity = (await response.json())["id"]
        for _ in range(100):
            progress = await self.client.get(f"/api/jobs/{identity}", headers={"X-Conversation": "new-owner"})
            job = await progress.json()
            if job["stage"] in {"completed", "failed"}:
                break
            await asyncio.sleep(.01)
        self.assertEqual(job["result"]["evidence"][0]["archive_member"], "data/fixture.h5")
        self.assertIn(f"{len(data)} bytes on disk", job["result"]["answer"])

    async def test_local_web_comparison_has_citations_for_each_side(self):
        folder = self.root / "references"
        folder.mkdir()
        (folder / "fleet report.md").write_text("The local fleet count is 57 vessels.", encoding="utf-8")
        self.service.references = References(Library(self.root / "reference-fixture.sqlite3"), (folder,))
        self.service.upload("unrequested fleet.md", b"The unrelated fleet count is 999 vessels.")
        web = supplied_record("", "Public fleet report", "The public fleet count is 61 vessels.",
                              kind="external", url="https://example.com/fleet")

        def answer(instructions, raw, **options):
            value = json.loads(raw)
            if instructions == CHECK_POLICY:
                return json.dumps({"approved": list(range(len(value["claims"])))})
            claims = [{"text": item["text"], "role": item["kind"],
                       "supports": [{"id": item["evidence_id"], "quote": ("Unobserved context … " if item["kind"] == "external" else "") + item["text"]}]}
                      for item in value["evidence"] if "fleet count is" in item["text"]]
            return json.dumps({"status": "answered", "claims": claims})

        with patch.object(self.service.hermes, "ask", side_effect=answer), \
             patch("voicepi.runtime.evidence_for_public_page", return_value=[web]):
            response = await self.client.post("/api/turn", json={"conversation": "comparison", "allow_web": True,
                "question": "Compare the fleet report in my local files with the website https://example.com/fleet."})
            identity = (await response.json())["id"]
            for _ in range(150):
                progress = await self.client.get(f"/api/jobs/{identity}", headers={"X-Conversation": "comparison"})
                job = await progress.json()
                if job["stage"] in {"completed", "failed"}:
                    break
                await asyncio.sleep(.01)
        self.assertEqual(job["result"]["status"], "answered", job)
        self.assertEqual({item["source"] for item in job["result"]["evidence"]}, {"fleet report.md", "Public fleet report"})
        external = next(item for item in job["result"]["evidence"] if item.get("url"))
        self.assertEqual(external["quotes"], ["The public fleet count is 61 vessels."])

    async def test_local_music_lookup_and_range_stream_do_not_use_hermes(self):
        folder = self.root / "music"
        folder.mkdir()
        (folder / "Fixture Song.mp3").write_bytes(b"voicepi-music-fixture")
        self.service.music = Music(folder)
        response = await self.client.post("/api/turn", json={"conversation": "owner", "question": "Play Fixture Song"})
        identity = (await response.json())["id"]
        for _ in range(100):
            progress = await self.client.get(f"/api/jobs/{identity}", headers={"X-Conversation": "owner"})
            job = await progress.json()
            if job["stage"] == "completed":
                break
            await asyncio.sleep(.01)
        details = job["result"]["music"]
        self.assertEqual(details["title"], "Fixture Song")
        stream = await self.client.get(details["url"], headers={"Range": "bytes=0-6"})
        self.assertEqual((stream.status, await stream.read()), (206, b"voicepi"))
        denied = await self.client.get("/api/music/unrecognized")
        self.assertEqual(denied.status, 400)
        self.assertEqual(self.service.hermes.calls, [])

    async def test_local_pdf_navigation_reads_an_exact_sentence(self):
        from deploy.verify_pi import pdf

        directory = self.root / "pdfs"
        directory.mkdir()
        writer = PdfWriter()
        for words in ("Opening page is here.", "The first sentence. The second sentence."):
            writer.add_page(PdfReader(io.BytesIO(pdf(words))).pages[0])
        writer.write(directory / "Fixture_Work.pdf")
        self.service.pdf = LocalPDFs([directory], self.service.uploads)

        async def request(question):
            reply = await self.client.post("/api/turn", json={"conversation": "owner", "question": question})
            identity = (await reply.json())["id"]
            for _ in range(100):
                response = await self.client.get(f"/api/jobs/{identity}", headers={"X-Conversation": "owner"})
                job = await response.json()
                if job["stage"] in {"completed", "failed"}:
                    break
                await asyncio.sleep(.01)
            self.assertEqual(job["stage"], "completed", job)
            return job["result"]

        self.assertEqual((await request("Open Fixture Work"))["document"]["page"], 1)
        self.assertEqual((await request("Next page"))["document"]["page"], 2)
        combined = await request("Read page two, first sentence of Fixture Work")
        self.assertEqual(combined["evidence"][0]["quotes"], ["The first sentence."])
        file_url = combined["document"]["file_url"]
        self.assertTrue(file_url.endswith("#page=2"))
        original = await self.client.get(file_url.split("#")[0])
        self.assertEqual(original.content_type, "application/pdf")
        self.assertTrue((await original.read()).startswith(b"%PDF-"))
        read = await request("Read sentence 2")
        self.assertTrue(read["document"]["read"])
        self.assertEqual(read["evidence"][0]["quotes"], ["The second sentence."])
        self.assertEqual(read["evidence"][0]["locator"], "page 2")
        self.assertEqual((await request("Previous page"))["document"]["page"], 1)
        self.assertEqual(self.service.hermes.calls, [])

    async def test_fixed_cues_use_one_fallback_voice_if_gemini_is_unavailable(self):
        with patch("voicepi.app.speak", new_callable=AsyncMock, side_effect=BackendError("Gemini speech HTTP 429")), \
             patch("voicepi.app.local_speak", new_callable=AsyncMock, return_value=b"RIFF-offline") as say:
            response = await self.client.get("/api/voice/welcome", headers={"X-Conversation": "owner"})
            self.assertEqual((response.status, await response.read()), (200, b"RIFF-offline"))
            self.assertEqual(say.await_args_list, [call(GREETING), call(FAREWELL)])

    async def test_automatic_and_manual_speech_share_evidence_and_keep_separate_audio(self):
        upload = self.service.upload("Fixtures.zip", bundle({"count.md": "Starfall handled 4,200 ships in 2023."}))
        owner = {"X-Conversation": "speech-owner"}
        accepted = await self.client.post("/api/turn", json={"question": "How many ships did Starfall handle?",
                                                               "collection": upload["id"], "conversation": "speech-owner"})
        path = f"/api/jobs/{(await accepted.json())['id']}"
        for _ in range(100):
            progress = await self.client.get(path, headers=owner)
            before = await progress.json()
            if before["stage"] == "completed":
                break
            await asyncio.sleep(.01)
        self.assertEqual(before["stage"], "completed", before)
        self.assertTrue(before["result"]["evidence"])
        words = before["result"]["answer"]
        with patch("voicepi.app.local_speak", new_callable=AsyncMock, return_value=b"RIFF-fast") as local, \
             patch("voicepi.app.speak", new_callable=AsyncMock, return_value=b"RIFF-standard") as hosted:
            for mode, expected, engine in (("?mode=fast", b"RIFF-fast", "local"), ("", b"RIFF-standard", "hosted"),
                                           ("?mode=fast", b"RIFF-fast", "local")):
                response = await self.client.get(path + "/speech" + mode, headers=owner)
                self.assertEqual((response.status, await response.read()), (200, expected))
                self.assertEqual(response.headers["X-VoicePi-Speech-Engine"], engine)
            local.assert_awaited_once_with(words, language="")
            hosted.assert_awaited_once_with(words, full=False)
        response = await self.client.get(path, headers=owner)
        self.assertEqual((await response.json())["result"], before["result"])

    async def test_automatic_speech_falls_back_to_hosted_when_local_is_unavailable(self):
        from voicepi.app import reply_audio

        with patch("voicepi.app.local_speak", new_callable=AsyncMock,
                   side_effect=BackendError("Local voice unavailable")) as local, \
             patch("voicepi.app.speak", new_callable=AsyncMock, return_value=b"RIFF-hosted") as hosted:
            self.assertEqual(await reply_audio("A verified answer.", fast=True), (b"RIFF-hosted", "hosted"))
            local.assert_awaited_once_with("A verified answer.", language="")
            hosted.assert_awaited_once_with("A verified answer.", full=False)

    async def test_named_local_read_matches_spoken_filename_and_uses_full_audio(self):
        from reportlab.pdfgen import canvas

        folder = self.root / "named-docs"
        folder.mkdir()
        (folder / "doctest1").write_text("First line from the document.\n" * 120, encoding="utf-8")
        (folder / "doctest2").write_text("The second document describes the weather.", encoding="utf-8")
        guidance = "Do not rely on inflatable toys as safety devices."
        (folder / "beach_checklist.txt").write_text("Beach list fixture.\nBring a towel.\n" * 40 + guidance, encoding="utf-8")
        (folder / "binary").write_bytes(b"Hello\0world")
        self.service.references.roots = (folder.resolve(),)

        async def request(question, collection=None, owner="owner"):
            response = await self.client.post("/api/turn", json={"conversation": owner, "question": question,
                                                                 "collection": collection})
            identity = (await response.json())["id"]
            for _ in range(100):
                progress = await self.client.get(f"/api/jobs/{identity}", headers={"X-Conversation": owner})
                job = await progress.json()
                if job["stage"] in {"completed", "failed"}:
                    break
                await asyncio.sleep(.01)
            self.assertEqual(job["stage"], "completed", job)
            return identity, job["result"]

        identity, result = await request("Read Doc Test one for me.")
        self.assertTrue(result.get("read_full"), result)
        self.assertGreater(len(result["answer"]), 1200)
        self.assertEqual(result["evidence"][0]["source"], "doctest1")
        with patch("voicepi.app.local_speak", new_callable=AsyncMock, return_value=b"RIFF-full-text") as say:
            response = await self.client.get(f"/api/jobs/{identity}/speech", headers={"X-Conversation": "owner"})
            self.assertEqual((response.status, await response.read()), (200, b"RIFF-full-text"))
            say.assert_awaited_once_with(result["answer"], language="")
        for question in ("Read Doctor's One for me.", "read doctes1 for me"):
            _, spoken = await request(question)
            self.assertEqual({item["source"] for item in spoken["evidence"]}, {"doctest1"})
        checklist_id, checklist = await request("Read my beach list.")
        self.assertEqual(checklist["evidence"][0]["source"], "beach_checklist.txt")
        self.assertGreater(len(checklist["answer"]), 1200)
        with patch("voicepi.app.speak", new_callable=AsyncMock, side_effect=BackendError("Gemini speech HTTP 429")) as hosted, \
             patch("voicepi.app.local_speak", new_callable=AsyncMock, return_value=b"RIFF-fallback") as local:
            response = await self.client.get(f"/api/jobs/{checklist_id}/speech", headers={"X-Conversation": "owner"})
            self.assertEqual((response.status, await response.read()), (200, b"RIFF-fallback"))
            hosted.assert_awaited_once_with(checklist["answer"], full=True)
            local.assert_awaited_once_with(checklist["answer"], language="")
        self.assertEqual((await request("Read binary."))[1]["status"], "blocked")
        self.assertEqual(self.service.hermes.calls, [])
        selected = self.service.upload("Study.zip", bundle({"notes.txt":"Unrelated fixture notes."}))["id"]
        _, while_selected = await request("What is in my beach list?", selected, "selected-archive")
        self.assertEqual(while_selected["evidence"][0]["source"], "beach_checklist.txt")
        self.service.music.folder = folder
        (folder / "Fixture Song.mp3").write_bytes(b"Music fixture")
        self.assertIn("Fixture Song", (await request("What are the music files? In my folder?", selected, "selected-archive"))[1]["answer"])
        self.assertEqual((await request("Okay.", selected, "selected-archive"))[1]["answer"], "")
        shelf = folder / "Bookshelf"
        shelf.mkdir()
        book = canvas.Canvas(str(shelf / "Seaside Ecology A Field Guide.pdf"))
        book.drawString(40, 730, "Seaside Ecology. This guide explains the marine habitat and how tides influence coastal plants.")
        book.showPage()
        book.save()
        self.service.pdf.roots = (shelf,)
        self.service.folders["Bookshelf"] = shelf
        with patch.object(self.service.answers, "answer", side_effect=BackendError("Offline test")):
            _, summary = await request("In the local folder Bookshelf there is a book called Seasideecology. "
                                       "Give me a summary of that book.", selected, "selected-archive")
        self.assertEqual(summary["coverage"]["document"], "Seaside Ecology A Field Guide")
        self.assertEqual(summary["evidence"][0]["source"], "Seaside Ecology A Field Guide.pdf")

        comparison_calls = []

        def answer(instructions, raw, **options):
            value = json.loads(raw)
            if instructions == CHECK_POLICY:
                return json.dumps({"approved": list(range(len(value["claims"])))})
            self.assertIsNone(value["run_scope"])
            if "inflatable toys" in value["question"]:
                records = value["evidence"]
                self.assertEqual({item["source"] for item in records}, {"beach_checklist.txt"})
                claims = [{"text": "No.", "role": "document", "supports": [
                    {"id": item["evidence_id"], "quote": guidance} for item in records if guidance in item["text"]]}]
            else:
                self.assertEqual({item["source"] for item in value["evidence"]}, {"doctest1", "doctest2"})
                comparison_calls.append(value["question"])
                if len(comparison_calls) == 1:
                    return "Unstructured model response"
                claims = [{"text": item["text"].splitlines()[0], "role": "document", "supports": [
                    {"id": item["evidence_id"], "quote": item["text"].splitlines()[0]}]} for item in value["evidence"][:10]]
            return json.dumps({"status": "answered", "claims": claims})

        with patch.object(self.service.hermes, "ask", side_effect=answer):
            _, followup = await request("Should I rely on inflatable toys? as safety devices")
            self.assertTrue(followup["answer"].startswith("No."))
            self.assertEqual(followup["evidence"][0]["quotes"], [guidance])
            _, compared = await request("what is the difference between doctest1, doctest2 in terms of content?")
            self.assertEqual({item["source"] for item in compared["evidence"]}, {"doctest1", "doctest2"})
            self.assertEqual(len(comparison_calls), 2)

        with patch.object(self.service.hermes, "ask", side_effect=BackendError("Test provider outage")):
            _, excerpts = await request("Compare doc test one and doc test two.")
            self.assertTrue(excerpts["comparison_fallback"])
            self.assertEqual({item["source"] for item in excerpts["evidence"]}, {"doctest1", "doctest2"})
            self.assertIn("The second document describes the weather.", excerpts["answer"])

    async def test_inventory_spanish_and_other_music_take_local_paths(self):
        folder = self.root / "downloads"
        folder.mkdir()
        (folder / "report.pdf").write_bytes(b"fixture")
        (folder / ".private").write_bytes(b"fixture")
        (folder / "client_secret_fixture.json").write_bytes(b"{}")
        (folder / "subfolder").mkdir()
        self.service.folders["Downloads"] = folder
        (folder / "Fixture One.mp3").write_bytes(b"one")
        (folder / "Fixture Two.mp3").write_bytes(b"two")
        self.service.music = Music(folder)

        async def request(question):
            response = await self.client.post("/api/turn", json={"conversation": "owner", "question": question})
            identity = (await response.json())["id"]
            for _ in range(100):
                progress = await self.client.get(f"/api/jobs/{identity}", headers={"X-Conversation": "owner"})
                job = await progress.json()
                if job["stage"] in {"completed", "failed"}:
                    break
                await asyncio.sleep(.01)
            self.assertEqual(job["stage"], "completed", job)
            return job["result"]

        observed = await request("What are the files in my downloads folder?")
        self.assertEqual(observed["inventory"]["file_count"], 3)
        self.assertEqual(observed["inventory"]["folders"], ["subfolder"])
        self.assertNotIn(".private", observed["inventory"]["files"])
        self.assertNotIn("client_secret_fixture.json", observed["inventory"]["files"])
        await request("Play Fixture One")
        others = await request("List my other music.")
        self.assertIn("Fixture Two", others["answer"])
        self.assertNotIn("Fixture One", others["answer"])
        generated = "Podemos seguir la conversación en castellano."
        with patch.object(self.service.hermes, "ask", return_value=json.dumps({"message": generated})) as model:
            spanish = await request("¿Hablas castellano?")
        model.assert_called_once()
        self.assertEqual(spanish["language"], "es")
        self.assertEqual(spanish["answer"], generated)
        self.assertEqual(self.service.hermes.calls, [])

    async def test_open_document_summary_covers_pages_and_explicit_url_uses_web_only(self):
        from dataclasses import replace
        from deploy.verify_pi import pdf

        directory = self.root / "document"
        directory.mkdir()
        writer = PdfWriter()
        for index in range(12):
            writer.add_page(PdfReader(io.BytesIO(pdf(f"Page topic {index} has independently observable evidence."))).pages[0])
        writer.write(directory / "Fixture Work.pdf")
        self.service.pdf = LocalPDFs([directory], self.service.uploads)
        self.service.upload("unrelated.md", b"This summary of the entire document is unrelated.")

        def answer(instructions, raw, **options):
            value = json.loads(raw)
            if instructions == CHECK_POLICY:
                return json.dumps({"approved": list(range(len(value["claims"])))})
            evidence = value["evidence"]
            self.assertIsNone(value["run_scope"])
            if "entire document" in value["question"]:
                self.assertEqual(len(evidence), 12)
                self.assertTrue(all(item["source"] == "Fixture Work.pdf" for item in evidence))
                evidence = evidence[0:1] + evidence[6:7] + evidence[-1:]
            else:
                self.assertEqual([item["url"] for item in evidence], ["https://example.com/fixture-manual"])
                if value["question"].startswith("Search the web"):
                    self.assertIn("Fixture Manual, and tell me the topic", value["question"])
                    self.assertNotIn("Wrong", value["question"])
                    if "page opening" not in value["question"]:
                        return json.dumps({"status": "unknown"})
            return json.dumps({"status": "answered", "claims": [
                {"text": item["text"], "role": item["kind"], "supports": [{"id": item["evidence_id"], "quote": item["text"]}]}
                for item in evidence]})

        async def request(question):
            response = await self.client.post("/api/turn", json={"conversation": "owner", "question": question, "allow_web": True})
            identity = (await response.json())["id"]
            for _ in range(100):
                progress = await self.client.get(f"/api/jobs/{identity}", headers={"X-Conversation": "owner"})
                job = await progress.json()
                if job["stage"] in {"completed", "failed"}:
                    break
                await asyncio.sleep(.01)
            self.assertEqual(job["stage"], "completed", job)
            return job["result"]

        web = supplied_record("", "Official web source", "This is the external edition of the document.",
                              kind="external", url="https://example.com/fixture-manual")
        with patch.object(self.service.hermes, "ask", side_effect=answer) as model, \
             patch("voicepi.runtime.evidence_for_public_page", return_value=[web]):
            await request("Open Fixture Work")
            summary = await request("Give a summary of the entire document.")
            self.assertEqual(summary["coverage"]["pages_in_evidence"], 12)
            self.assertEqual([item["locator"] for item in summary["evidence"]], ["page 1", "page 7", "page 12"])
            prior_count = model.call_count
            fuzzy = await request("Give a summary of the encyclical letter Fixture Wark.")
            self.assertEqual(fuzzy["coverage"]["pages_in_evidence"], 12)
            self.assertGreater(model.call_count, prior_count)
            self.assertEqual([item["locator"] for item in fuzzy["evidence"]], ["page 1", "page 7", "page 12"])
            response = await request("Read https://example.com/fixture-manual and tell me about the document.")
            self.assertEqual(response["evidence"][0]["url"], "https://example.com/fixture-manual")
            page = self.service.open_pdfs["owner"]
            self.service.open_pdfs["owner"] = replace(page, web_url="https://example.com/fixture-manual")
            response = await request("Search the web for information regarding the document Wrong Manual, and tell me the topic.")
            self.assertIn("I used the open PDF’s title, Fixture Manual.", response["answer"])
            self.assertEqual(response["evidence"][0]["url"], "https://example.com/fixture-manual")

        heading = supplied_record("", "Official source", "ENCYCLICAL LETTER\nFIXTURE MANUAL\nON DOCUMENT VERIFICATION",
                                  kind="external", url="https://example.com/fixture-manual")
        with patch.object(self.service.hermes, "ask", side_effect=BackendError("Test provider outage")), \
             patch("voicepi.runtime.evidence_for_public_page", return_value=[heading]):
            response = await request("Search the web for information regarding the document Fixture Handbook.")
        self.assertIn("Its stated topic is document verification.", response["answer"])
        self.assertEqual(response["evidence"][0]["url"], heading["url"])

    async def test_numbered_pdf_presentation_and_split_official_search(self):
        from deploy.verify_pi import pdf

        folder = (self.root / "downloads").resolve()
        folder.mkdir()
        (folder / "Encyclical Letter Fixture Work.pdf").write_bytes(pdf("38. Paragraph starts with this claim. Another sentence follows."))
        slides = bundle({"ppt/slides/slide1.xml": "<sld><p><r><t>Fixture launch</t></r></p></sld>",
                         "ppt/slides/slide2.xml": "<sld><p><r><t>Program details</t></r></p></sld>"})
        (folder / "Family School Formation Program Launch_90c92def-1c55-4783-a62c-c78005c5fd11.pptx").write_bytes(slides)
        self.service.folders["Downloads"] = folder
        self.service.pdf = LocalPDFs([folder], self.service.uploads)
        self.service.references.roots = (folder,)

        async def request(question):
            r = await self.client.post("/api/turn", json={"conversation": "owner", "question": question, "allow_web": True})
            identity = (await r.json())["id"]
            for _ in range(100):
                progress = await self.client.get(f"/api/jobs/{identity}", headers={"X-Conversation": "owner"})
                job = await progress.json()
                if job["stage"] in {"completed", "failed"}:
                    break
                await asyncio.sleep(.01)
            self.assertEqual(job["stage"], "completed", job)
            return job["result"]

        located = await request("Check my downloads folder for the PDF of Fixture Work.")
        self.assertIn("Downloads folder", located["answer"])
        paragraph = await request("Read the first sentence of number 38.")
        self.assertEqual(paragraph["evidence"][0]["locator"], "paragraph 38 · page 1")
        self.assertEqual(paragraph["evidence"][0]["quotes"], ["Paragraph starts with this claim."])
        presentation = await request("Open the Family School Foundation program launch.")
        self.assertEqual([item["label"] for item in presentation["presentation"]["slides"]], ["slide 1", "slide 2"])
        response = await self.client.get(presentation["artifacts"][0]["url"])
        self.assertEqual((response.status, await response.read()), (200, slides))

        index = "https://www.vatican.va/roman_curia/congregations/cfaith/doc_doc_index.htm"
        article = "https://www.vatican.va/roman_curia/congregations/cfaith/documents/example_en.html"
        html = f'<a href="{article}">Declaration <i>Fixture</i> on Human Dignity (2 April 2024)</a>'.encode()
        with patch("voicepi.capabilities.fetch_public", return_value=(html, "text/html", index)) as fetch:
            self.assertEqual((await request("Search the web for the new declaration on"))["status"], "clarification")
            resolved = await request("the human person by the Vatican")
            fetch.assert_called_once_with(index)
        self.assertIn("2 April 2024", resolved["answer"])
        self.assertEqual(resolved["evidence"][0]["url"], index)
        self.assertEqual(resolved["links"][0]["url"], article)

        declaration = supplied_record("", "Official page", "DECLARATION FIXTURE\nON HUMAN DIGNITY", kind="external", url=article)
        with patch("voicepi.runtime.evidence_for_public_page", return_value=[declaration]) as fetch_page:
            opened = await request("Open that official declaration.")
            fetch_page.assert_called_once()
            self.assertEqual(fetch_page.call_args.args[0], article)
        self.assertEqual(opened["status"], "answered")
        self.assertEqual(opened["evidence"][0]["quotes"], ["DECLARATION FIXTURE"])

        heading = supplied_record("", "Official page", "ENCYCLICAL LETTER\nFIXTURE WORK\nON DOCUMENT VERIFICATION\n[Multimedia]",
                                  kind="external", url=article)
        with patch("voicepi.runtime.evidence_for_public_page", return_value=[heading]):
            description = await request(f"Read the official source at {article} and tell me the title and topic of the document.")
        self.assertEqual(description["answer"], "The title is Fixture Work. Its stated topic is document verification.")
        self.assertEqual(description["evidence"][0]["quotes"], ["FIXTURE WORK", "ON DOCUMENT VERIFICATION"])
        self.assertEqual(self.service.hermes.calls, [])

        writer = PdfWriter()
        for i in range(8):
            line = f"Section {i} documents a separate case where independent evidence supports the same conclusion about verification."
            writer.add_page(PdfReader(io.BytesIO(pdf(line))).pages[0])
        writer.write(folder / "Uncached Report.pdf")
        with patch.object(self.service.hermes, "ask", side_effect=BackendError("Hermes exceeded the answer deadline")):
            fallback = await request("Give a summary of Uncached Report.")
        self.assertEqual(fallback["coverage"]["method"], "extractive")
        self.assertEqual(len(fallback["evidence"]), 4)
        self.assertTrue(all(item["source"] == "Uncached Report.pdf" for item in fallback["evidence"]))

    async def test_public_search_followups_reuse_verified_sources_without_guessing(self):
        first = "https://example.com/rule-a.pdf"
        second = "https://example.org/rule-b"
        explicit = "https://example.net/third-report"
        sources = {first: "Fixture Regulations A", second: "Fixture Regulations B", explicit: "Separate Report"}
        body = {first: "Regulation A describes the terminal inspections performed at the north station.",
                second: "Regulation B covers loading operations and requires a monthly review of the dock equipment.",
                explicit: "The report describes a separate annual review of warehouse inspection procedures."}

        def fetch(url, question):
            record = supplied_record("", sources[url], body[url], kind="external", url=url)
            return [{**record, "web_title": sources[url], "locator": "page 1" if url == first else "web page opening"}]

        def answer(instructions, raw, **options):
            value = json.loads(raw)
            if instructions == CHECK_POLICY:
                return json.dumps({"approved": list(range(len(value["claims"])))})
            self.assertIsNone(value["run_scope"])
            self.assertEqual(len(value["evidence"]), 1)
            item = value["evidence"][0]
            return json.dumps({"status": "answered", "claims": [{"text": item["text"], "role": "external",
                               "supports": [{"id": item["evidence_id"], "quote": item["text"]}]}]})

        async def request(question, owner="owner", allow_web=True):
            r = await self.client.post("/api/turn", json={"conversation": owner, "question": question, "allow_web": allow_web})
            job = (await r.json())["id"]
            for _ in range(100):
                progress = await self.client.get(f"/api/jobs/{job}", headers={"X-Conversation": owner})
                value = await progress.json()
                if value["stage"] in {"completed", "failed"}:
                    break
                await asyncio.sleep(.01)
            self.assertEqual(value["stage"], "completed", value)
            return value["result"]

        matches = [{"title": sources[url], "url": url} for url in (first, second)]
        def fetch_document(url, **options):
            raw = body[url].encode()
            return PublicDocument(url, "text/plain", raw, ".txt", sources[url], "", None)

        with patch("voicepi.runtime.web_search", return_value=matches), \
             patch("voicepi.runtime.evidence_for_public_page", side_effect=fetch) as read, \
             patch("voicepi.runtime.PublicDocument.fetch", side_effect=fetch_document) as document_read, \
             patch.object(self.service.hermes, "ask", side_effect=answer):
            found = await request("Search the web for Fixture Regulations.")
            self.assertEqual([link["url"] for link in found["links"]], [first, second])
            self.assertEqual((await request("Open it."))["status"], "clarification")
            self.assertEqual(read.call_count, 2)
            opened = await request("Open the second search result.")
            self.assertEqual(opened["evidence"][0]["url"], second)
            summary = await request("Summarize that document.")
            self.assertEqual(summary["evidence"][0]["url"], second)
            self.assertEqual(summary["answer"], body[second])
            self.assertEqual((await request("What does it recommend?", allow_web=False))["status"], "blocked")
            self.assertEqual((await request("Open that official declaration.", owner="different"))["status"], "clarification")
            await request(f"Open {explicit}")
            summary = await request("What is it about?")
            self.assertEqual(summary["evidence"][0]["url"], explicit)
            self.assertEqual([item.args[0] for item in read.call_args_list], [first, second, second, explicit, explicit])
            self.assertEqual([item.args[0] for item in document_read.call_args_list], [second])

    async def test_web_overviews_and_downloads_follow_the_verified_document(self):
        reference = "https://en.wikipedia.org/?curid=37"
        original = "https://example.edu/archive/field-report.pdf"
        title = "The Field Report"
        prose = (
            "The inspectors first measured the sediment levels and stream flow at the northern field station. "
            "The second team reviewed seasonal variations in nitrate levels at monitoring sites along the river. "
            "The downstream readings showed consistent improvement after the city replaced leaky water pipes. "
            "The researchers recommended additional water sampling to confirm that the improvement persists."
        )
        raw = ("%PDF-1.7\nfixture document").encode()
        html = ('<title>The Field Report</title><div class="hatnote">This article is about the anthology. '
                'See the included report for the full document.</div><p>' + prose + '</p>'
                '<h2>References</h2><p>Unrelated reference commentary and publication details go here.</p>').encode()
        markup = PublicMarkup(html, reference)
        documents = {reference: PublicDocument(reference, "text/html", html, ".html", title, markup.prose(), markup),
                     original: PublicDocument(original, "application/pdf", raw, ".pdf", title, "", None)}

        async def request(question, owner="owner", allow_web=True):
            response = await self.client.post("/api/turn", json={"conversation": owner, "question": question,
                                                               "allow_web": allow_web})
            job = (await response.json())["id"]
            for _ in range(100):
                progress = await self.client.get(f"/api/jobs/{job}", headers={"X-Conversation": owner})
                value = await progress.json()
                if value["stage"] in {"completed", "failed"}:
                    break
                await asyncio.sleep(.01)
            self.assertEqual(value["stage"], "completed", value)
            return value["result"]

        source = supplied_record("", title, prose, kind="external", url=reference)
        with patch("voicepi.runtime.web_search", return_value=[{"title": title, "url": reference}]), \
             patch("voicepi.runtime.evidence_for_public_page", return_value=[source]), \
             patch("voicepi.runtime.PublicDocument.fetch", side_effect=lambda url, **opts: documents[url]) as fetch, \
             patch("voicepi.runtime.related_documents", return_value=[original]) as discover, \
             patch("voicepi.runtime.matches_document_title", return_value=True), \
             patch.object(self.service.hermes, "ask", side_effect=BackendError("offline")) as model:
            found = await request("Search the web for The Field Report.")
            self.assertIn("Wikipedia", found["answer"])
            summary = await request("Summarize the document.")
            self.assertEqual(summary["summary_method"], "extractive")
            self.assertGreaterEqual(len(summary["evidence"]), 3)
            self.assertNotIn("anthology", summary["answer"])
            self.assertIn("researchers recommended", summary["answer"])
            self.assertTrue(all(item["url"] == reference for item in summary["evidence"]))
            model.reset_mock()
            saved = await request("Download it.")
            model.assert_not_called()
            discover.assert_called_once_with(title, "document", documents[reference])
            self.assertEqual(saved["evidence"][0]["url"], original)
            artifact = saved["artifacts"][0]
            self.assertEqual(artifact["name"], title + ".pdf")
            self.assertEqual(artifact["sha256"], sha(raw))
            download = await self.client.get(artifact["url"])
            self.assertEqual(await download.read(), raw)
            self.assertTrue(download.headers["Content-Disposition"].startswith("attachment;"))
            self.assertEqual((await request("Download the essay.", allow_web=False))["status"], "blocked")
            self.assertEqual((await request("Download it.", owner="different"))["status"], "clarification")
            await request("Download " + original, owner="different")
            self.assertEqual(fetch.call_args.args[0], original)

    def test_first_sentence_skips_page_continuation_and_footnote_glyphs(self):
        page = PDFPage(Path("fixture.pdf"), "Fixture", 10, 40, "digest",
                       "as a cost of production. \ue08335\ue084 Work is a fundamental good. One next sentence.")
        self.assertEqual(read_sentences(page, -1), "Work is a fundamental good.")


class BridgeTests(unittest.IsolatedAsyncioTestCase):
    async def test_completed_goodbye_stops_even_without_a_model_tool_call(self):
        from google.genai import types

        for words, finished, turn_complete in (("Goodbye.", True, False), ("Goodbye! Have a great day.", None, True),
                                               ("Bye-bye.", True, False)):
            with self.subTest(words=words, finished=finished, turn_complete=turn_complete):
                messages = [types.LiveServerMessage(server_content=types.LiveServerContent(
                    input_transcription=types.Transcription(text=words, finished=finished),
                    turn_complete=turn_complete,
                ))]
                events, turns = [], []

                class Session:
                    @asynccontextmanager
                    async def connect(self, **kwargs):
                        yield self

                    async def receive(self):
                        while messages:
                            yield messages.pop(0)

                class Browser:
                    closed = False

                    async def send_json(self, event):
                        events.append(event)

                    async def __aiter__(self):
                        yield await asyncio.Future()

                def start(turn, *, origin):
                    turns.append((turn, origin))
                    return "farewell-job"

                runtime = SimpleNamespace(start=start)
                await asyncio.wait_for(bridge(Browser(), runtime, {"conversation": "owner"},
                                              SimpleNamespace(live=Session()), types), timeout=3)
                self.assertEqual(events[0], {"type": "ready", "greeting": GREETING})
                self.assertEqual(turns[0][0]["question"], words)
                self.assertEqual(turns[0][1], "microphone_transcript")
                self.assertEqual(len(turns), 1)
                self.assertEqual(events[-1], {"type": "turn", "id": "farewell-job", "text": words,
                                              "farewell": True, "origin": "microphone_transcript"})

    async def test_generated_text_never_becomes_a_spoken_request(self):
        from google.genai import types

        def call(number, text):
            return types.LiveServerMessage(tool_call=types.LiveServerToolCall(function_calls=[
                types.FunctionCall(id=number, name="handle_spoken_turn", args={"utterance":text}),
            ]))

        def speech(text, complete=False, finished=None):
            return types.LiveServerMessage(server_content=types.LiveServerContent(
                input_transcription=types.Transcription(text=text, finished=finished),
                turn_complete=complete,
            ))

        turns, events, acknowledged = [], [], []
        false_reply = "I cannot access your emails, download files, or analyze personal data."
        embellished = "Goodbye! Have a great day."

        class Session:
            @asynccontextmanager
            async def connect(self, **kwargs):
                yield self

            async def send_tool_response(self, *, function_responses):
                acknowledged.extend(response.id for response in function_responses)

            async def receive(self):
                yield call("1", false_reply)
                yield types.LiveServerMessage(server_content=types.LiveServerContent(
                    output_transcription=types.Transcription(text=false_reply, finished=True), turn_complete=True,
                ))
                self_test.assertEqual(turns, [])
                yield speech("Go to my email, ")
                yield call("2", "Look up a completely different account.")
                self_test.assertEqual(turns, [])
                yield speech("find the email with the subject title assistance.", complete=True)
                yield call("3", embellished)
                yield speech("Goodbye.", finished=True)

        class Browser:
            closed = False

            async def send_json(self, event):
                events.append(event)

            async def __aiter__(self):
                yield await asyncio.Future()

        def start(turn, *, origin):
            turns.append((turn["question"], origin))
            return str(len(turns))

        self_test = self
        await asyncio.wait_for(bridge(Browser(), SimpleNamespace(start=start), {"conversation":"owner"},
                                      SimpleNamespace(live=Session()), types), timeout=3)
        self.assertEqual(acknowledged, ["1","2","3"])
        self.assertEqual(turns, [
            ("Go to my email, find the email with the subject title assistance.", "microphone_transcript"),
            ("Goodbye.", "microphone_transcript"),
        ])
        self.assertNotIn(false_reply, [event.get("text") for event in events])
        self.assertNotIn(embellished, [event.get("text") for event in events])


if __name__ == "__main__":
    unittest.main()
