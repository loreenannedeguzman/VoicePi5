from io import BytesIO
from threading import Event
from unittest import TestCase
from unittest.mock import patch
from xml.sax.saxutils import escape
from zipfile import ZipFile

from voicepi import retail, retail_expansion


class ExpansionTests(TestCase):
    def test_expansion_is_a_distinct_intent_on_a_retail_followup(self):
        followup = "Analyze the branch directory, inventory prices and build an expansion dashboard with a scenario modeller."
        self.assertTrue(retail.requested(followup))
        self.assertTrue(retail_expansion.requested(followup))
        self.assertTrue(retail_expansion.requested("Plan expansion with 3 more stores", has_inventory=True))
        self.assertFalse(retail_expansion.requested("Build a dashboard comparing inventory prices", has_inventory=True))

    def test_network_uses_profile_region_and_never_exports_contact_fields(self):
        raw = BytesIO()
        texts = ["Branch Directory (Fictional)", "1 branches · Fictional entries", "001 · Sample Shop [TEST-001]",
                 "Region / Island: Northern Mindanao / Mindanao", "Contacts: fictitious@example.invalid",
                 "Store Profile: Kiosk (45 sqm) · Hours 7:00 AM – 11:00 PM (16 hrs) · Staff 6",
                 "Opened: 2026-01-01 · Coordinates 14.0, 121.0",
                 "Logistics: Distribution center: Visayas DC · Delivery route RT-12"]
        paragraphs = "".join(f"<w:p><w:r><w:t>{escape(line)}</w:t></w:r></w:p>" for line in texts)
        with ZipFile(raw, "w") as doc:
            doc.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                         f"<w:body>{paragraphs}</w:body></w:document>")
        network = retail_expansion.network("retail/Branch directory.docx", raw.getvalue(), Event())
        self.assertTrue(network["fictional"])
        branch = network["profiles"][0]
        self.assertEqual((branch["region"], branch["hours"], branch["staff"], branch["distribution_center"]),
                         ("Northern Mindanao", 16, 6, "Visayas DC"))
        self.assertNotIn("example.invalid", str(network))
        self.assertNotIn("121.0", str(network))
        prompt = retail_expansion.BRANCH_LOCATION_QUERY.fullmatch("What are the branches is Mindanao?")
        area, matches = retail_expansion.branches_in(network, prompt["place"])
        self.assertEqual((area, [item["code"] for item in matches]), ("Mindanao", ["TEST-001"]))
        self.assertIsNone(retail_expansion.branches_in(network, "Mindanao", "Other Shop"))

    def test_revenue_subtotal_reports_incomplete_rows(self):
        subtotal, missing = retail.sales_estimate([
            {"price": 575, "sold_30d": 2}, {"price": None, "sold_30d": 5}, {"price": None, "sold_30d": 0},
        ])
        self.assertEqual(f"{subtotal:.2f}", "11.50")
        self.assertEqual(missing, 1)

    def test_expansion_costs_mark_previous_references_stale_on_failure(self):
        event = Event()
        report = {}
        with patch.object(retail_expansion, "_tariff", return_value={"value": 10.65, "url": "https://www.meralco.com.ph/test.pdf"}), \
             patch.object(retail_expansion, "_wage", side_effect=OSError("network down")):
            retail_expansion.refresh_costs(report, event)
        self.assertEqual(report["operating_costs"]["offers"]["electricity"]["status"], "Verified")
        self.assertEqual(report["operating_costs"]["offers"]["labor"]["status"], "Unavailable")
        with patch.object(retail_expansion, "_tariff", side_effect=OSError("network down")), \
             patch.object(retail_expansion, "_wage", side_effect=OSError("network down")):
            retail_expansion.refresh_costs(report, event)
        tariff = report["operating_costs"]["offers"]["electricity"]
        self.assertEqual((tariff["value"], tariff["status"]), (10.65, "Stale"))
