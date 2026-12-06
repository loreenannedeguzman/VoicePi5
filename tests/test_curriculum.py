import io
import base64
import hashlib
import tempfile
import time
import unittest
import zipfile
from threading import Event
from unittest.mock import AsyncMock, patch

from aiohttp.test_utils import TestClient, TestServer
from reportlab.pdfgen import canvas

from voicepi.answer import Answers, Scope
from voicepi.app import make_app
from voicepi.curriculum import Catalog, Course, Page, course_selection, curriculum_intent, curriculum_requests, read_catalog, term_selection
from voicepi.curriculum_analysis import analyze, requested
from voicepi.github_account import artifact_publication
from voicepi.runtime import VoicePi
from voicepi.teaching import catalog_outline, checked_lessons, lookup_arxiv, powerpoint, render_pdf, with_reading_labs


def catalog_pdf():
    output = io.BytesIO()
    file = canvas.Canvas(output)
    file.drawString(35, 760, "SECOND YEAR - FIRST SEMESTER (6 UNITS)")
    file.drawString(35, 730, "Course Code          Course Title                                             Units       Pre-requisite")
    for y, code, title, requires in [
        (700, "PHY 201", "Thermodynamics", "PHY 101"),
        (670, "PHY 202", "Electromagnetism", "PHY 201"),
        (640, "PHY 101", "Experimental Physics", "None"),
    ]:
        for x, value in [(35, code), (135, title), (390, "3"), (435, requires)]:
            file.drawString(x, y, value)
    file.save()
    return output.getvalue()


class CurriculumTests(unittest.TestCase):
    def test_unfamiliar_multi_part_question_finds_each_source(self):
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as archive:
            archive.writestr("Canal gate operations.md", "Canal gate inspections are scheduled at dawn.")
            archive.writestr("Embankment safety.md", "The embankment evacuation trigger is a new tension crack.")
            archive.writestr("Reservoir chemistry.md", "Laboratory samples are cooled to four degrees Celsius.")
        with tempfile.TemporaryDirectory() as root:
            service = VoicePi(root)
            collection = service.upload("Reservoir Handbook.zip", stream.getvalue())["id"]
            scope = Scope(collection, "ops", False)
            question = ("When are the canal gate inspections scheduled and who signs the inspection sheet? "
                        "Next, explain the embankment evacuation trigger in the case of visible surface damage. "
                        "Finally, describe how the laboratory samples are cooled before they leave the reservoir.")
            initial = service.search(scope, "canal gate inspections", 1)
            result = service._compound_document_records(scope, question, initial)
            self.assertEqual({item["source"].rsplit("/", 1)[-1] for item in result},
                             {"Canal gate operations.md", "Embankment safety.md", "Reservoir chemistry.md"})

    def test_multi_part_report_uses_unfamiliar_catalog_values_and_distinct_branches(self):
        source = Page("Study Catalog.pdf", "page 4", "test", "Synthetic catalog")
        courses = [
            Course("OP 101", "Introduction to Optics", 3, "None", ("1", "1"), source, "Light and lenses.", source),
            Course("OP 201", "Wave Propagation", 4, "OP 101", ("2", "1"), source, "Diffraction and interference.", source),
            Course("OP 202", "Optical Instrumentation", 3, "OP 101", ("2", "2"), source, "Detectors and calibration.", source),
            Course("OP 301", "Computational Imaging", 5, "OP 201", ("3", "1"), source, "Inverse reconstruction.", source),
        ]
        catalog = Catalog(courses={course.code: course for course in courses}, terms={
            course.term: (f"Year {course.term[0]} term {course.term[1]}", course.units) for course in courses
        }, categories={"OP": ("Optics Core", 4, 15)}, units=18, overview_page=source)
        prompt = ("Trace the progression from Wave Propagation to Computational Imaging. Identify course prerequisites. "
                  "Which courses list OP 201 as a prerequisite? Which courses depend directly on OP 101?")
        self.assertTrue(requested(prompt))
        report = analyze(catalog, prompt)
        text = "\n".join(report.sections)
        self.assertIn("OP 201 is a direct prerequisite for OP 301", text)
        self.assertIn("OP 101 is a direct prerequisite for OP 201 — Wave Propagation and OP 202", text)
        self.assertIn("OP 201 — Wave Propagation → OP 301 — Computational Imaging", text)
        allocation = analyze(catalog, "What percentage of the program credits is from Optics Core?")
        self.assertIn("15 of 18 units, or 83.3%", allocation.sections[0])

    def test_recent_syllabus_readings_are_grounded_in_course_topics_and_pdf(self):
        from pypdf import PdfReader

        page = Page("Marine Science Catalog.pdf", "page 7", "test", "Synthetic catalog")
        course = Course("MS 230", "Introduction to Marine Ecology", 4, "MS 101", ("2", "1"), page,
                        "Coral bleaching; seagrass restoration.", page)
        entries = [{"title": title, "abstract": abstract, "date": published, "authors": ("R. Example",),
                    "url": f"https://arxiv.org/abs/2612.0000{number}v1"}
                   for number, (title, abstract, published) in enumerate([
                       ("Coral bleaching in shallow water", "A comparison of reef survey methods.", "2026-12-03"),
                       ("Seagrass recovery", "Seagrass restoration under controlled conditions.", "2026-12-02"),
                       ("Leisure on the coast", "Visitor interviews about tourism.", "2026-12-04"),
                       ("Earlier coral bleaching records", "Survey of shallow habitats.", "2025-04-03"),
                   ])]
        with patch("voicepi.teaching.atom_papers", return_value=(entries, "2026-12-05T01:00:00+00:00")) as search:
            readings = lookup_arxiv(course, Event())
        self.assertTrue(any("coral" in call.args[0]["search_query"] for call in search.call_args_list))
        self.assertEqual(search.call_args.args[0]["sortBy"], "submittedDate")
        self.assertEqual([item["url"] for item in readings], [entry["url"] for entry in entries[:2]])
        assignment = "Compare restored and untreated seagrass plots using the same monitoring interval."
        readings = with_reading_labs(readings, {"reading_labs": [
            {"reading": 1, "quote": "This sentence was invented for the test.", "task": assignment},
            {"reading": 2, "quote": entries[1]["abstract"], "task": assignment},
        ]})
        self.assertNotIn("lab_task", readings[0])
        self.assertEqual(readings[1]["lab_task"], assignment)
        draft = catalog_outline(course, readings, as_syllabus=True)
        pdf = PdfReader(io.BytesIO(render_pdf(draft, course.label)))
        text = " ".join(item.extract_text() for item in pdf.pages)
        self.assertIn("Proposed syllabus", text)
        self.assertIn("Coral bleaching in shallow water", text)
        self.assertIn("Reading lab 2", text)
        self.assertIn("Lab task", text)
        self.assertIn(assignment, " ".join(text.split()))
        self.assertNotIn("Reading lab 1", text)
        self.assertEqual({link.get_object()["/A"]["/URI"] for item in pdf.pages for link in item.get("/Annots", [])},
                         {entry["url"] for entry in entries[:2]})
        topics = ["Reference reefs", "Heat stress", "Data recording", "Evaluating restoration"]
        lessons = [{"title": title, "objective": "Explain the exercise and justify the method.",
                    "explanation": "Analyze a classroom survey of shallow habitats.",
                    "example": "Apply the measurement to an illustrative reef.",
                    "activity": "Record the samples and compare the results.",
                    "check": "Explain a limitation of the measured data."} for title in topics]
        self.assertTrue(checked_lessons({"lessons": lessons}, source_figures_only=True))
        lessons[0]["example"] = "The authors trained on millions of survey records."
        self.assertFalse(checked_lessons({"lessons": lessons}, source_figures_only=True))

    def test_extract_unfamiliar_catalog_and_resolve_dependencies(self):
        catalog = read_catalog([("Physics Course Catalog.pdf", catalog_pdf())])
        self.assertEqual(catalog.courses["PHY 202"].title, "Electromagnetism")
        self.assertEqual(catalog.dependencies("PHY 202", recursive=True), {
            "PHY 202": ["PHY 201"], "PHY 201": ["PHY 101"], "PHY 101": [],
        })
        self.assertEqual(course_selection(catalog, "What are the prerequisites for PHY 2?"), ["PHY 201", "PHY 202"])
        self.assertEqual(term_selection("What are the subjects for year 2 semester 1?"), ("2", "1"))
        self.assertEqual(curriculum_intent("Using materials from the internet, generate a syllabus for PHY202."), "syllabus")
        self.assertEqual(curriculum_intent("Which courses are in Foundational Science?"), "subjects")
        self.assertEqual([intent for _, intent in curriculum_requests(
            "What should the capstone demonstrate and how well do the courses support the program objectives?"
        )], ["capstone", "alignment"])
        outline = catalog_outline(catalog.courses["PHY 202"], [])
        self.assertIn("Prerequisites: PHY 201", outline)
        self.assertIn("Electromagnetism", outline)

    def test_powerpoint_uses_the_selected_lesson_text(self):
        from pptx import Presentation

        course = read_catalog([("Physics Course Catalog.pdf", catalog_pdf())]).courses["PHY 202"]
        lesson = {"title": "Fields in a capacitor", "objective": "Compute field strength from potential difference.",
                  "explanation": "Use a uniform field between ideal parallel plates.",
                  "example": "A 12 V potential difference across 2 mm gives 6,000 V/m.",
                  "activity": "Change the plate separation and compute the field again.",
                  "check": "Explain what happens when the separation doubles."}
        self.assertFalse(checked_lessons({"lessons": [lesson] * 5}))
        deck = Presentation(io.BytesIO(powerpoint(course, lesson)))
        self.assertEqual(len(deck.slides), 5)
        self.assertIn(lesson["example"], [shape.text for shape in deck.slides[2].shapes if shape.has_text_frame])

    def test_commit_prior_generated_file_and_confirm_github_readback(self):
        with tempfile.TemporaryDirectory() as root:
            service = VoicePi(root)
            collection = service.upload("Physics Course Catalog.pdf", catalog_pdf())["id"]

            def ask(question, owner="course-owner"):
                job = service.get_job(service.start({"question": question, "collection": collection,
                                                     "conversation": owner}), owner)
                deadline = time.monotonic() + 5
                while job.stage not in {"completed", "failed", "cancelled"} and time.monotonic() < deadline:
                    time.sleep(.02)
                self.assertEqual(job.stage, "completed", job.error)
                return job.result

            with patch.object(service.hermes, "ask", return_value='{"lessons":[]}'):
                artifact = ask("Generate a teaching outline for PHY202.")["artifacts"][0]
            raw = service.artifact(artifact["id"], artifact["name"]).read_bytes()
            blob = hashlib.sha1(f"blob {len(raw)}\0".encode() + raw, usedforsecurity=False).hexdigest()
            repository = "test-owner/Laboratory-Notes"
            info = {"full_name": repository, "private": True, "default_branch": "main"}
            revision = "e" * 40
            name = "/contents/PHY%20202%20course%20outline.md"
            with patch.object(service.hermes, "ask", side_effect=AssertionError("Publishing invoked generation")), \
                 patch.object(service.github, "saved", return_value={"login": "test-owner", "token": "test"}), \
                 patch("voicepi.github_account.github_json", side_effect=[
                     None, info, info, None, {"commit": {"sha": revision}},
                     {"sha": blob, "encoding": "base64", "content": base64.b64encode(raw).decode()},
                 ]) as api:
                prompt = ("Create a repository called Laboratory Notes in my GitHub. "
                          "And commit that teaching outline you made for PHY202.")
                self.assertEqual(ask(prompt, "unrelated")["status"], "clarification")
                api.assert_not_called()
                result = ask(prompt)
                self.assertTrue(result["github_publication"]["verified"])
                self.assertEqual(result["github_publication"]["source_sha256"], artifact["sha256"])
                self.assertEqual(result["github_publication"]["committed_sha256"], artifact["sha256"])
                self.assertEqual(api.call_args_list[1].kwargs["payload"]["private"], True)
                self.assertEqual(api.call_args_list[4].args[0], "/repos/" + repository + name)
                self.assertEqual(base64.b64decode(api.call_args_list[4].kwargs["payload"]["content"]), raw)
                self.assertTrue(api.call_args_list[5].args[0].endswith(name + "?ref=" + revision))

    def test_allow_slug_in_combined_request_and_resume_pending_pdf(self):
        prompt = ("Develop a syllabus for PHY202. Generate a downloadable PDF. Then create a private repository "
                  "on my GitHub account named Physics Notes, using physics-teaching as the GitHub repository name. "
                  "Push the PDF you just generated to that repository. Verify that the committed file matches.")
        self.assertEqual(artifact_publication(prompt)["name"], "physics-teaching")
        followup = "Create the repository experiments archive and push the PDF there."
        self.assertIsNone(artifact_publication(followup))
        self.assertEqual(artifact_publication(followup, pending=True)["name"], "experiments-archive")
        with tempfile.TemporaryDirectory() as root:
            service = VoicePi(root)
            collection = service.upload("Physics Course Catalog.pdf", catalog_pdf())["id"]

            def ask(question):
                owner = "physics-owner"
                job = service.get_job(service.start({"question": question, "collection": collection,
                                                     "conversation": owner}), owner)
                deadline = time.monotonic() + 8
                while job.stage not in {"completed", "failed", "cancelled"} and time.monotonic() < deadline:
                    time.sleep(.02)
                self.assertEqual(job.stage, "completed", job.error)
                return job.result

            with patch.object(service.hermes, "ask", return_value='{"lessons":[]}'):
                question = "Develop a syllabus for PHY202. Generate a downloadable PDF and push the PDF to GitHub."
                result = ask(question)
                self.assertEqual(result["status"], "clarification")
                artifact, = result["artifacts"]
                self.assertTrue(artifact["name"].endswith(".pdf"))
            raw = service.artifact(artifact["id"], artifact["name"]).read_bytes()
            self.assertTrue(raw.startswith(b"%PDF-"))
            repo = "test-owner/experiments-archive"
            receipt = {"repository": repo, "path": artifact["name"], "existing": False, "verified": True,
                       "url": f"https://github.com/{repo}/blob/main/"}
            with patch.object(service.hermes, "ask", side_effect=AssertionError("Resume must reuse the PDF")), \
                 patch.object(service.github, "login", return_value="test-owner"), \
                 patch.object(service.github, "create_repository", return_value={"repository": repo, "private": True,
                                                                                  "created": True, "url": receipt["url"]}), \
                 patch.object(service.github, "publish_file", return_value=receipt) as publish:
                result = ask(followup)
                self.assertEqual(result["github_publication"]["source_sha256"], artifact["sha256"])
                self.assertEqual(publish.call_args.args[:3], (repo, artifact["name"], raw))
                self.assertTrue(publish.call_args.kwargs["require_private"])

    def test_unknown_question_searches_more_within_selected_collection(self):
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as files:
            for index in range(12):
                files.writestr(f"Intake note {index}.md",
                               f"East intake winter sealant inspection briefing number {index}.")
            files.writestr("Field appendix.md", "Use the A17 sealant on the east intake during winter operation.")
        with tempfile.TemporaryDirectory() as root:
            service = VoicePi(root)
            collection = service.upload("Facility Notes.zip", archive.getvalue())["id"]
            calls = []
            def synthesize(question, scope, *, records, **_):
                calls.append(records)
                result = Answers._empty("unknown", "I don't know")
                if len(calls) > 1:
                    appendix = next(item for item in records if item["source"].endswith("Field appendix.md"))
                    result = Answers._empty("answered", "The winter sealant is A17.")
                    result["evidence"] = scope.add([appendix])
                return result
            with patch.object(service.answers, "answer", side_effect=synthesize):
                job_id = service.start({"question": "Which sealant is specified for the east intake during winter operation?",
                                        "collection": collection, "conversation": "facility"})
                job = service.get_job(job_id, "facility")
                deadline = time.monotonic() + 5
                while job.stage not in {"completed", "failed", "cancelled"} and time.monotonic() < deadline:
                    time.sleep(.02)
                self.assertEqual(job.stage, "completed", job.error)
            self.assertEqual(len(calls), 2)
            self.assertIn("A17", job.result["answer"])
            self.assertTrue(job.result["evidence"][0]["source"].endswith("Field appendix.md"))

    def test_short_archive_question_preserves_both_source_requests(self):
        from deploy.verify_pi import pdf

        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as files:
            files.writestr("Tank limits.pdf", pdf("The operating limit for tank VA-718 is 360 litres."))
            files.writestr("Connections.csv", "Tank,Assigned valve\nVA-718,Mercury valve\n")
        with tempfile.TemporaryDirectory() as root:
            service = VoicePi(root)
            collection = service.upload("Maintenance.zip", archive.getvalue())["id"]

            def synthesize(question, scope, *, records, **_):
                self.assertTrue(any(item["source"].endswith("Tank limits.pdf") and "360 litres" in item["text"]
                                    for item in records))
                self.assertTrue(any(item["source"].endswith("Connections.csv") and "Mercury valve" in item["text"]
                                    for item in records))
                return Answers._empty("answered", "360 litres. Mercury valve.")

            with patch.object(service.answers, "answer", side_effect=synthesize) as model:
                job_id = service.start({"question": "What is the tank limit for VA-718, and which valve is assigned?",
                                        "collection": collection, "conversation": "maintenance", "allow_web": False})
                job = service.get_job(job_id, "maintenance")
                deadline = time.monotonic() + 5
                while job.stage not in {"completed", "failed", "cancelled"} and time.monotonic() < deadline:
                    time.sleep(.02)
                self.assertEqual(job.stage, "completed", job.error)
            model.assert_called_once()
            self.assertIn("Mercury valve", job.result["answer"])


class CurriculumSpeechTests(unittest.IsolatedAsyncioTestCase):
    async def test_read_aloud_uses_the_student_summary(self):
        import asyncio
        from pathlib import Path

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            service = VoicePi(root / "data")
            collection = service.upload("Physics Course Catalog.pdf", catalog_pdf())["id"]
            async with TestClient(TestServer(make_app(service, root))) as client:
                created = await client.post("/api/turn", json={
                    "question": "Explain the entire program across every semester. "
                                "Finally summarize the curriculum for an incoming student. Read your summary aloud.",
                    "collection": collection, "conversation": "student",
                })
                self.assertEqual(created.status, 202)
                identity = (await created.json())["id"]
                for _ in range(100):
                    status = service.get_job(identity, "student").view()
                    if status["stage"] in {"completed", "failed", "cancelled"}:
                        break
                    await asyncio.sleep(.02)
                reply = status["result"]
                self.assertEqual(reply["table"]["total"], 1)
                self.assertTrue(reply["table_after_intro"])
                self.assertTrue(reply["speech_text"])
                self.assertLess(len(reply["speech_text"]), len(reply["answer"]))
                with patch("voicepi.app.reply_audio", new_callable=AsyncMock, return_value=(b"RIFFfixture", "hosted")) as audio:
                    response = await client.get(f"/api/jobs/{identity}/speech", headers={"X-Conversation": "student"})
                self.assertEqual(response.status, 200)
                self.assertEqual(await response.read(), b"RIFFfixture")
                audio.assert_awaited_once_with(reply["speech_text"], language="", read_full=False, fast=False)
                self.assertIn('"event": "summary_audio_served"', service.receipts.read_text(encoding="utf-8"))
