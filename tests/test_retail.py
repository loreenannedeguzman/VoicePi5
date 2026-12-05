import json
from threading import Event
import unittest
from unittest.mock import patch

from voicepi.extract import ExcelCell, InputError
from voicepi import retail


class RetailTests(unittest.TestCase):
    def product(self, name="Fizz Bottle 500ml", pack="500ml", sku="L100", price=2500):
        return {"name": name, "pack": pack, "sku": sku, "brand": "Fizz", "category": "Drinks",
                "subcategory": "Soda", "price": price}

    def test_catalog_resolution_and_different_column_orders(self):
        sources = ["Bundle.zip/7-11_Store_Inventory.xlsx", "Bundle.zip/Mighty_Mart_Inventory.xlsx", "Bundle.zip/contacts.xlsx"]
        self.assertEqual(retail.select_sources(sources, "Compare 7-Eleven and Mighty Mart inventory workbooks"), sources[:2])
        def row(values):
            return [ExcelCell(f"{chr(65 + i)}1", value, None, "s") for i, value in enumerate(values)]
        schemas = [row(["SKU", "Product Name", "Category", "Unit Price (PHP)", "Total Qty"]),
                   row(["Retail Price PHP", "Product Category", "Item Code", "Stock on Hand", "Item Description"])]
        self.assertEqual(retail._schema(schemas[0])["price"], "D")
        self.assertEqual(retail._schema(schemas[1])["price"], "A")

    def test_match_requires_unique_agreement_and_keeps_pack_conflicts(self):
        a, b = self.product(), self.product("Fizz PET 0.5L", "0.5L", "R280", 3000)
        c = self.product("Fizz Bottle 500ml", "1L", "R782")
        pairs, unmatched = retail.compare([({}, [a]), ({}, [b, c])])
        self.assertEqual(len(pairs), 1)
        self.assertEqual((pairs[0]["delta"], pairs[0]["percent"]), (500, 20.0))
        self.assertEqual(unmatched[0]["status"], "Uncertain")
        pairs, unmatched = retail.compare([({}, [a, dict(a, sku="L949")]), ({}, [b])])
        self.assertEqual(pairs, [])
        self.assertEqual(len(unmatched), 3)

    def test_public_pack_matching_and_refresh_failure(self):
        product = self.product()
        for title, expected in [("Fizz Pet 500 ml", "Exact specification"),
                                ("Fizz Original Bottle 500ml", "Approximate"),
                                ("Fizz Pet 1L", None), ("Fizz 6 x 500ml Bottle", None),
                                ("Fizz Can 500ml", None), ("Other Fizzler Bottle 500ml", None)]:
            self.assertEqual(retail._listing_match(product, {"name": title}), expected)
        offer = {"name": "Fizz Pet 500 ml", "permalink": "https://shopmetro.ph/product/fizz-pet/",
                 "type": "simple", "is_in_stock": True,
                 "prices": {"price": "2700", "currency_code": "PHP", "currency_minor_unit": 2}}
        pairs, _ = retail.compare([({}, [product]), ({}, [dict(product, price=3000)])])
        report = {"pairs": pairs}
        with patch.object(retail, "fetch_public", return_value=(json.dumps([offer]).encode(), "application/json", retail.STORE_API)):
            retail.refresh(report, Event())
        self.assertEqual(retail.findings(report)["market_counts"], {"above": 1, "below": 1})
        with patch.object(retail, "fetch_public", side_effect=InputError("Source unavailable")):
            retail.refresh(report, Event())
        self.assertTrue(report["market"]["offers"]["1"]["stale"])
        self.assertEqual(retail.findings(report)["exact"], 0)
