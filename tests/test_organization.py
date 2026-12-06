import io
import unittest

from reportlab.pdfgen import canvas

from voicepi.curriculum import Catalog, Course, Page
from voicepi.organization import read_chart, report
from voicepi.references import inventory_request


def science_chart():
    output = io.BytesIO()
    pdf = canvas.Canvas(output, pagesize=(510, 510))
    pdf.drawString(40, 485, "Coastal Institute Organizational Chart")
    for x, y, title, identity in [
        (140, 390, "Chancellor", "Dr. Avery Shore — Ph.D. Physics"),
        (140, 310, "Vice Chancellor for Academic Affairs", "Dr. Harvey Rill — Ph.D. Education"),
        (140, 230, "Dean, School of Marine Science", "Dr. Casey Reed — Ph.D. Oceanography"),
        (35, 100, "Department Chair, Coastal Ecology", "Dr. Jordan Bay — Ph.D. Ecology"),
        (270, 100, "Department Chair, Marine Chemistry", "Dr. Morgan Cove — Ph.D. Chemistry"),
    ]:
        pdf.roundRect(x, y, 200, 44, 4, stroke=1, fill=0)
        pdf.drawString(x + 6, y + 29, title)
        pdf.drawString(x + 6, y + 13, identity)
    for points in [[(240, 390), (240, 354)], [(240, 310), (240, 274)],
                   [(240, 230), (240, 180), (130, 180), (130, 144)]]:
        connector = pdf.beginPath()
        connector.moveTo(*points[0])
        for point in points[1:]:
            connector.lineTo(*point)
        pdf.drawPath(connector)
    pdf.save()
    return output.getvalue()


class OrganizationTests(unittest.TestCase):
    def test_direct_reports_come_from_chart_connectors(self):
        chart = read_chart("Institute map.pdf", science_chart())
        answer, pages, _ = report(chart, "Who reports to the Chancellor?", None)
        self.assertIn("Dr. Harvey Rill", answer)
        self.assertNotIn("Dr. Casey Reed", answer)
        self.assertTrue(all(page.locator == "page 1" for page in pages))

    def test_document_content_is_not_folder_inventory(self):
        self.assertEqual(inventory_request(
            "Using the curriculum and organizational chart, identify the Dean. "
            "What academic qualifications are listed in the documents?"
        ), "")
        for phrase in ("What are the files in my Documents folder?",
                       "What are the files in my document folder?",
                       "Check what are the files inside my Documents folder",
                       "List the contents of Documents"):
            self.assertEqual(inventory_request(phrase), "Documents")
        self.assertEqual(inventory_request("In my Downloads folder check what are the files inside"), "Downloads")
        self.assertEqual(inventory_request("What are the files in ME4 documents?"), "")

    def test_chart_connectors_and_course_associations_use_different_evidence(self):
        chart = read_chart("Institute map.pdf", science_chart())
        ecology, chemistry = sorted(chart.school, key=lambda node: node.unit)
        self.assertEqual([node.name for node in chart.chain(ecology)],
                         ["Dr. Avery Shore", "Dr. Harvey Rill", "Dr. Casey Reed", "Dr. Jordan Bay"])
        self.assertNotIn(chemistry, chart.parent)
        course_page = Page("Marine curriculum.pdf", "page 2", "fixture", "MS 204 Applied Marine Chemistry")
        course = Course("MS 204", "Applied Marine Chemistry", 3, "None", ("2", "1"), course_page,
                        "Seawater composition and analytical methods.", course_page)
        catalog = Catalog(courses={course.code: course})
        text, evidence, tables = report(chart, "Compare the curriculum and organizational chart for the "
                                        "School of Marine Science. Who are the department chairs?", catalog)
        self.assertIn("Dr. Morgan Cove", text)
        self.assertIn("course ownership remains undetermined", text)
        rows = {row[0]: row for row in tables[0][1]}
        self.assertIn("without a visible connector", rows["Marine Chemistry"][4])
        self.assertIn("MS 204", rows["Marine Chemistry"][5])
        self.assertEqual({page.source for page in evidence}, {"Institute map.pdf", "Marine curriculum.pdf"})
