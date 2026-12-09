"""Study notes (the Notes tab), with the model replaced by a fake.

The fake writes notes from the page-marked source text in each prompt, and
makes the mistakes real models make: an invented fact, a citation to the wrong
page, a definition and a formula the document doesn't contain, output that
can't be parsed, and outages. The tests check that every page is read, that
nothing is silently lost, and that what the PDF doesn't say is labelled.
"""
import io
import json
import re
import time
import zipfile
import xml.etree.ElementTree as ET

import pytest
from fastapi.testclient import TestClient

import config
import main
import notes_export
import study_notes
from chunking import chunk_pages
from gemini_client import AIError
from pdf_factory import make_pdf
from pdf_processing import Page

MOTION = (
    "Chapter 1 Motion\n"
    "Velocity is the rate of change of displacement with time. Average speed is calculated with the formula "
    "v = d / t, where d is distance and t is time. A car that travels 120 kilometres in 2 hours has an average "
    "speed of 60 kilometres per hour. Acceleration describes how quickly velocity changes over time. Motion is "
    "always described relative to a chosen frame of reference, such as the ground or a moving train."
)
FORCES = (
    "Chapter 2 Forces\n"
    "Newton's second law states that force equals mass times acceleration, written F = m * a. Friction is a "
    "force that opposes motion between two surfaces in contact. The newton is the unit of force, named after "
    "Isaac Newton. Balanced forces leave the motion of an object unchanged, while unbalanced forces change it. "
    "Air resistance is a kind of friction that acts on objects moving through the air."
)
ENERGY = (
    "Chapter 3 Energy\n"
    "Kinetic energy is the energy an object has because of its motion. It is calculated with KE = 0.5 * m * v^2. "
    "Energy cannot be created or destroyed, only changed from one form to another. This is the law of "
    "conservation of energy. Potential energy is stored energy that depends on the position of an object, "
    "for example a book resting on a high shelf."
)
REFERENCES = "References\n" + "\n".join(
    f"[{i}] Smith, J. and Jones, K. ({2000 + i}). Physics for schools, vol. {i}. Journal of Physics Teaching, "
    f"pp. {i}-{i + 9}. doi:10.1000/jpt.{i}" for i in range(1, 9)
)
PAGES = [MOTION, FORCES, None, ENERGY, REFERENCES]  # page 3 is blank (like a scanned image); page 5 is references

calls: list[str] = []


def source_pages(prompt: str) -> dict[int, str]:
    """{page: text} of the page-marked source text in a prompt."""
    body = prompt.split("Source text", 1)[1]
    found = re.findall(r"\[Page (\d+)\]\n(.*?)(?=\n\n\[Page \d+\]|\Z)", body, re.S)
    return {int(p): t.strip() for p, t in found}


def sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+", text.replace("\n", " ")) if len(s.split()) > 3]


def fake_notes(prompt: str) -> str:
    pages = source_pages(prompt)
    topics, definitions, formulas = [], [], []
    for page, text in pages.items():
        lines = sentences(re.sub(r"^Chapter \d \w+", "", text))
        heading = re.match(r"(Chapter \d \w+)", text)
        content = "\n".join(f"- {s} (p. {page})" for s in lines)
        topics.append({
            "heading": heading.group(1) if heading else f"Page {page}",
            "pages": [page, page],
            "content": content,
            "added_explanation": "",
            "takeaways": [f"{lines[0]} (p. {page})"] if lines else [],
        })
    first = min(pages)
    # A real model's mistakes: an invented fact, a wrong page, a made-up term and formula.
    topics[0]["content"] += "\n- The moon is made of green cheese according to 9999 lunar surveys. (p. %d)" % first
    if 1 in pages and 2 in pages:
        topics[0]["content"] += "\n- Friction is a force that opposes motion between two surfaces in contact. (p. 1)"
    if 1 in pages:
        definitions.append({"term": "Velocity", "definition": "the rate of change of displacement with time", "page": 1})
        formulas.append({"formula": "v = d / t", "meaning": "average speed",
                         "variables": [{"symbol": "d", "meaning": "distance"}, {"symbol": "t", "meaning": "time"}], "page": 1})
    definitions.append({"term": "Quantum flux", "definition": "a ripple in spacetime caused by dark matter", "page": first})
    formulas.append({"formula": "E = m * c^2", "meaning": "mass-energy equivalence", "variables": [], "page": first})
    return json.dumps({
        "title": f"Notes for pages {min(pages)}-{max(pages)}",
        "overview": "This part explains the ideas on these pages.",
        "topics": topics,
        "definitions": definitions,
        "formulas": formulas,
        "facts": [{"text": s, "page": p} for p, t in pages.items() for s in sentences(t)[:1]],
        "keywords": ["velocity", "force", "energy"],
        "short_answer_points": [{"text": sentences(t)[-1], "page": p} for p, t in pages.items() if sentences(t)],
        "long_answer_questions": [],
        "exam_questions": [{"question": "What is friction?", "answer": "A force that opposes motion between two surfaces in contact.", "page": 2}] if 2 in pages else [],
        "common_mistakes": ["Students often confuse speed with velocity."],
    })


@pytest.fixture
def fake_model(monkeypatch):
    calls.clear()

    def fake(prompt, **kwargs):
        calls.append(prompt)
        return fake_notes(prompt)

    monkeypatch.setattr(study_notes, "call_model", fake)
    monkeypatch.setattr(study_notes, "TRANSIENT_WAIT", 0)
    # One chapter per part, so a multi-part document is tested with three short pages.
    monkeypatch.setattr(config, "NOTES_DETAILED_PART_CHARS", 500)
    monkeypatch.setattr(config, "NOTES_CONCISE_PART_CHARS", 500)
    return fake


@pytest.fixture(scope="module")
def client():
    with TestClient(main.app) as c:
        yield c


def upload(client, data, name="physics.pdf"):
    r = client.post("/upload-pdf?summarize=false", files={"file": (name, data, "application/pdf")})
    assert r.status_code == 200
    return r.json()["document_id"]


def write(document_id: str, mode: str = "detailed") -> dict:
    """Run a notes job to the end, in this thread."""
    job = study_notes._Job(document_id, mode)
    study_notes._run(job)
    assert job.status == "done", job.error
    return study_notes._results[(document_id, mode)]


def all_text(notes: dict) -> str:
    return "\n".join([s["markdown"] for s in notes["sections"]] + [notes["exam"]["markdown"], notes["report"]["markdown"]])


# ---------------------------------------------------------------------------
# Reading the whole document
# ---------------------------------------------------------------------------
def test_every_page_with_text_is_sent_to_the_model_and_the_rest_is_reported(client, fake_model):
    doc = upload(client, make_pdf(PAGES))
    notes = write(doc)

    sent = {p for prompt in calls for p in source_pages(prompt)}
    assert sent == {1, 2, 4}, "every page with text, and only those, reaches the model"
    assert len(notes["sections"]) == 3, "one part per chapter (small part budget)"
    assert [s["pages"] for s in notes["sections"]] == [{"start": p, "end": p} for p in (1, 2, 4)]

    report = notes["report"]
    assert report["pages_processed"] == [1, 2, 4]
    assert report["pages_without_text"] == [3]
    assert report["pages_skipped"] == [{"page": 5, "reason": "a list of references"}]
    assert report["pages_failed"] == []
    text = report["markdown"]
    assert "3 of 5" in text and "no readable text" in text and "references" in text


def test_later_parts_know_what_came_before(client, fake_model):
    doc = upload(client, make_pdf(PAGES))
    write(doc)
    second = next(p for p in calls if "[Page 2]" in p)
    assert "part 2 of 3" in second
    assert "Chapter 1 Motion" in second, "the previous part's topics are passed on"
    assert "- Chapter 3 Energy (p. 4)" in second, "the whole document's outline is passed on"


# ---------------------------------------------------------------------------
# Checking against the text
# ---------------------------------------------------------------------------
def test_statements_the_pdf_does_not_support_are_labelled_not_presented_as_the_pdfs(client, fake_model):
    doc = upload(client, make_pdf(PAGES))
    notes = write(doc)
    motion = notes["sections"][0]
    topic = motion["topics"][0]

    assert "moon" not in topic["content"], "an invented fact is not left among the PDF's statements"
    assert any("moon" in a for a in topic["ai"]), "...but it is not silently dropped either"
    assert "> **AI explanation (not from the PDF):** The moon" in motion["markdown"]

    assert "Velocity is the rate of change of displacement with time. (p. 1)" in topic["content"]
    definitions = {d["term"]: d for d in motion["definitions"]}
    assert definitions["Velocity"]["ai"] is False and definitions["Velocity"]["page"] == 1
    assert definitions["Quantum flux"]["ai"] is True
    formulas = {f["formula"]: f for f in motion["formulas"]}
    assert formulas["v = d / t"]["ai"] is False and formulas["v = d / t"]["page"] == 1
    assert formulas["E = m * c^2"]["ai"] is True
    assert "*(AI-written form: check it against the PDF)*" in motion["markdown"]
    assert notes["report"]["ai_marked"] >= 3


def test_page_references_are_checked(client, fake_model, monkeypatch):
    # One part for the whole document, so a statement can be cited to the wrong page.
    monkeypatch.setattr(config, "NOTES_DETAILED_PART_CHARS", 20000)
    doc = upload(client, make_pdf(PAGES))
    notes = write(doc)
    content = notes["sections"][0]["topics"][0]["content"]
    # The fake cites the friction sentence (from page 2) as page 1.
    assert "Friction is a force that opposes motion between two surfaces in contact. (p. 2)" in content
    assert "contact. (p. 1)" not in content
    assert notes["report"]["citations_corrected"] >= 1


def test_wrong_table_rows_are_marked_and_number_tables_carry_a_check_note():
    part = study_notes.Part(0, [1], {1: "Results: model A scored 24.6 and model B scored 2.3 · 1019 in Table 2. Model C scored 41.0."})
    part.chunks = [(1, part.texts[1])]
    checker = study_notes.Checker(part, [{"page": 1, "text": part.texts[1], "embedding": [1.0] * 384}])
    table = "| Model | Score | Cost |\n| --- | --- | --- |\n| A | 24.6 | - |\n| B | 2.3 * 10^19 | - |\n| C | 41.0 | - |\n| D | 77.7 | - |"
    content, removed = study_notes.check_content(table, checker)
    assert "| A | 24.6 |" in content and "| B | 2.3 * 10^19 |" in content, "flattened powers (1019) still match"
    assert "| D *(unverified: numbers not found in the PDF text)* | 77.7 |" in content, "a row with an invented number stays in the table, marked"
    assert "> **Check against the PDF:**" in content and "on p. 1" in content
    assert removed == []


def test_values_quoted_from_a_flattened_table_are_labelled():
    # Table 3 of a real paper, as PDF extraction returns it: rows and columns run together.
    flattened = ("Table 3: Variations on the model: the head count, PPL, BLEU and params of each model. base 6 512 2048 8 64 64 0.1 0.1 100K 4.92 25.8 65 (A) 1 512 512 "
                 "5.29 24.9 4 128 128 5.00 25.5 16 32 32 4.91 25.8 32 16 16 5.01 25.4 (B) 16 5.16 25.1 58 32 5.01 25.4 60 "
                 "We vary the number of attention heads in rows (A). Bigger models are better.")
    part = study_notes.Part(0, [9], {9: flattened})
    checker = study_notes.Checker(part, [{"page": 9, "text": flattened, "embedding": [1.0] * 384}])
    content, _ = study_notes.check_content(
        "- With 1 head the model gives PPL 5.29, BLEU 24.9 and 58 params. (p. 9)\n- Bigger models are better. (p. 9)",
        checker)
    first, second = content.split("\n")
    assert first.endswith("*(check the values against the table on p. 9)*"), "which value is in which row can't be checked"
    assert second == "- Bigger models are better. (p. 9)"
    assert checker.tables_checked == 1


# ---------------------------------------------------------------------------
# Failures are reported, never silently dropped
# ---------------------------------------------------------------------------
def test_a_failed_part_is_reported_and_can_be_regenerated(client, fake_model, monkeypatch):
    doc = upload(client, make_pdf(PAGES))

    def flaky(prompt, **kwargs):
        calls.append(prompt)
        if "[Page 2]" in prompt:
            raise AIError("Gemini is temporarily unavailable. Please try again in a moment.", 503)
        return fake_notes(prompt)

    monkeypatch.setattr(study_notes, "call_model", flaky)
    notes = write(doc)
    assert sum("[Page 2]" in p for p in calls) == 2, "a busy model gets one more try after a pause"
    statuses = [s["status"] for s in notes["sections"]]
    assert statuses == ["ok", "failed", "ok"], "the other parts are still written"
    report = notes["report"]
    assert report["pages_failed"] == [2] and report["pages_processed"] == [1, 4]
    assert report["failed_sections"][0]["index"] == 1
    assert "temporarily unavailable" in notes["sections"][1]["markdown"]
    assert "could not be processed" in report["markdown"]

    monkeypatch.setattr(study_notes, "call_model", lambda prompt, **kw: fake_notes(prompt))
    fixed = study_notes.regenerate_section(doc, "detailed", 1)
    assert [s["status"] for s in fixed["sections"]] == ["ok", "ok", "ok"]
    assert fixed["report"]["pages_failed"] == [] and fixed["report"]["pages_processed"] == [1, 2, 4]
    assert "Newton's second law" in fixed["sections"][1]["markdown"]
    assert fixed["sections"][0]["markdown"] == notes["sections"][0]["markdown"], "other sections are kept"


def test_quota_errors_stop_further_requests(client, fake_model, monkeypatch):
    doc = upload(client, make_pdf(PAGES))
    sent = []

    def no_quota(prompt, **kwargs):
        sent.append(prompt)
        raise AIError("Gemini free-tier quota exceeded. Please try again later.", 429)

    monkeypatch.setattr(study_notes, "call_model", no_quota)
    job = study_notes._Job(doc, "concise")
    study_notes._run(job)
    assert len(sent) == 1, "no more requests once the quota is used up"
    assert job.status == "failed" and "quota" in job.error


def test_unreadable_output_is_retried_in_halves(client, fake_model, monkeypatch):
    monkeypatch.setattr(config, "NOTES_DETAILED_PART_CHARS", 20000)  # one part with three pages
    doc = upload(client, make_pdf(PAGES))

    def truncates_long_parts(prompt, **kwargs):
        calls.append(prompt)
        if len(source_pages(prompt)) > 1 and "missed material" not in prompt:
            return '{"title": "cut off'
        return fake_notes(prompt)

    monkeypatch.setattr(study_notes, "call_model", truncates_long_parts)
    notes = write(doc)
    section = notes["sections"][0]
    assert section["status"] == "ok"
    headings = [t["heading"] for t in section["topics"]]
    assert headings == ["Chapter 1 Motion", "Chapter 2 Forces", "Chapter 3 Energy"]


def test_missed_passages_get_a_fill_in_request(client, fake_model, monkeypatch):
    monkeypatch.setattr(config, "NOTES_DETAILED_PART_CHARS", 20000)
    doc = upload(client, make_pdf(PAGES))

    def skips_energy(prompt, **kwargs):
        calls.append(prompt)
        data = json.loads(fake_notes(prompt))
        if "missed material" not in prompt:
            data["topics"] = [t for t in data["topics"] if "Energy" not in t["heading"]]
        return json.dumps(data)

    monkeypatch.setattr(study_notes, "call_model", skips_energy)
    notes = write(doc)
    fill_in = [p for p in calls if "missed material" in p]
    assert len(fill_in) == 1 and "[Page 4]" in fill_in[0] and "[Page 1]" not in fill_in[0]
    assert "Kinetic energy is the energy an object has" in notes["sections"][0]["markdown"]
    assert notes["report"]["weak_pages"] == []


# ---------------------------------------------------------------------------
# Plan details
# ---------------------------------------------------------------------------
def test_page_text_is_rebuilt_from_overlapping_chunks_without_repeats():
    text = " ".join(f"Sentence number {i} explains one more idea about the topic." for i in range(60))
    chunks = chunk_pages([Page(7, text)], size=300, overlap=120)
    assert len(chunks) > 5
    rows = [{"page": c.page, "text": c.text} for c in chunks]
    assert study_notes.page_texts(rows)[7] == text


def test_references_at_the_end_of_a_page_are_trimmed_and_later_pages_skipped():
    conclusion = "7 Conclusion In this work we presented a new model for translation. " * 4
    refs = " ".join(f"[{i}] Ann Author and Bob Writer. A paper title. arXiv preprint arXiv:16{i:02d}.0001, 2016." for i in range(1, 15))
    appendix = "Attention Visualizations Figure 3 shows how the attention heads follow long-distance dependencies " * 3
    texts, skipped, trimmed = study_notes.split_references({9: conclusion + "References " + refs, 10: refs, 11: appendix})
    assert texts[9].startswith("7 Conclusion") and "arXiv" not in texts[9]
    assert skipped == {10: "a list of references"} and trimmed == [9]
    assert 11 in texts, "an appendix after the references is kept"


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------
def test_notes_endpoints_report_progress_then_the_notes(client, fake_model):
    doc = upload(client, make_pdf(PAGES))
    r = client.post(f"/documents/{doc}/notes", json={"mode": "concise"})
    assert r.status_code == 200
    assert r.json()["status"] in ("running", "done")
    for _ in range(100):
        state = client.get(f"/documents/{doc}/notes?mode=concise").json()
        if state["status"] != "running":
            break
        assert state["progress"]["total"] in (0, 3)
        time.sleep(0.1)
    assert state["status"] == "done", state
    assert len(state["notes"]["sections"]) == 3
    n = len(calls)
    again = client.post(f"/documents/{doc}/notes", json={"mode": "concise"}).json()
    assert again["status"] == "done" and len(calls) == n, "finished notes are reused"

    r = client.post(f"/documents/{doc}/notes/sections/1/regenerate", json={"mode": "concise"})
    assert r.status_code == 200 and r.json()["notes"]["sections"][1]["status"] == "ok"
    assert client.post(f"/documents/{doc}/notes/sections/9/regenerate", json={"mode": "concise"}).status_code == 404
    assert client.get(f"/documents/{doc}/notes?mode=detailed").json()["status"] == "none"
    assert client.post(f"/documents/{doc}/notes", json={"mode": "brief"}).status_code == 422


def test_notes_are_private_to_their_learner(client, fake_model):
    doc = upload(client, make_pdf(PAGES))
    other = {"X-StudyGen-Learner": "someone-else-1234567890"}
    assert client.post(f"/documents/{doc}/notes", json={"mode": "detailed"}, headers=other).status_code == 404
    assert client.get(f"/documents/{doc}/notes", headers=other).status_code == 404


# ---------------------------------------------------------------------------
# Word export
# ---------------------------------------------------------------------------
NOTES_MD = """# Physics: detailed study notes

## Contents

1. Motion (p. 1)
   - Velocity

## 1. Motion & <Speed>
*Page 1*

Velocity is the **rate of change** of *displacement* with `time`. (p. 1)

### 1.1 Formulas (p. 1)

- `v = d / t` — average speed (p. 1)
  - `d`: distance
  - `t`: time

3. Measure the distance.
4. Measure the time.

| Term | Meaning | Page |
| --- | --- | --- |
| **Velocity** | rate of change \\| displacement | 1 |

> **AI explanation (not from the PDF):** Think of a car's speedometer.

1. **What is velocity?**
   *Answer:* The rate of change of displacement. (p. 1)
"""


def test_word_export_is_a_valid_document_with_the_formatting():
    data = notes_export.to_docx("Physics notes", NOTES_MD)
    z = zipfile.ZipFile(io.BytesIO(data))
    assert {"[Content_Types].xml", "word/document.xml", "word/styles.xml", "word/numbering.xml"} <= set(z.namelist())
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    doc = ET.fromstring(z.read("word/document.xml"))  # well-formed XML (& and < escaped)
    ET.fromstring(z.read("word/numbering.xml"))
    ET.fromstring(z.read("word/styles.xml"))

    styles = [p.get(f"{{{ns['w']}}}val") for p in doc.iterfind(".//w:pStyle", ns)]
    assert styles.count("Title") == 1 and "Heading1" in styles and "Heading2" in styles
    assert "Quote" in styles and "ListParagraph" in styles
    text = "".join(t.text or "" for t in doc.iterfind(".//w:t", ns))
    assert "Motion & <Speed>" in text and "rate of change | displacement" in text
    assert "**" not in text and "`" not in text, "Markdown markers become formatting"
    assert len(doc.findall(".//w:tbl", ns)) == 1
    assert doc.find(".//w:b", ns) is not None and doc.find(".//w:i", ns) is not None
    assert doc.find(".//w:br", ns) is not None, "an answer under its question stays in the same item"
    numbering = z.read("word/numbering.xml").decode()
    assert 'w:startOverride w:val="3"' in numbering, "a numbered list keeps its starting number"
    nested = [p for p in doc.iterfind(".//w:ilvl", ns) if p.get(f"{{{ns['w']}}}val") == "1"]
    assert nested, "nested bullets are indented"


def test_word_export_endpoint(client):
    r = client.post("/notes/export/docx", json={"title": "Física: notes", "markdown": NOTES_MD})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/vnd.openxmlformats-officedocument.wordprocessingml")
    assert 'filename="Fsica notes.docx"' in r.headers["content-disposition"]
    zipfile.ZipFile(io.BytesIO(r.content)).testzip()
    assert client.post("/notes/export/docx", json={"title": "x", "markdown": ""}).status_code == 422


def test_a_topic_is_headed_once_and_marked_where_it_continues():
    def topic(heading, page, text):
        return {"heading": heading, "pages": [page, page], "content": f"- {text} (p. {page})", "ai": [], "takeaways": []}

    sections = [
        {"topics": [topic("4 Why Self-Attention", 6, "First half."), topic("5 Training", 7, "Training."),
                    topic("4 Why Self-Attention (continued)", 7, "Second half."), topic("6 Results", 8, "Start.")]},
        {"topics": [topic("6 Results", 8, "The rest of the results."), topic("7 Conclusion", 10, "End.")]},
    ]
    for _ in range(2):  # assembling again (after regenerating a section) changes nothing
        study_notes._join_topics(sections)
    first, second = sections
    assert [t["heading"] for t in first["topics"]] == ["4 Why Self-Attention", "5 Training", "6 Results"]
    assert first["topics"][0]["content"] == "- First half. (p. 6)\n\n- Second half. (p. 7)"
    assert first["topics"][0]["pages"] == [6, 7]
    assert [t["heading"] for t in second["topics"]] == ["6 Results (continued)", "7 Conclusion"]


def test_multiplication_signs_are_not_read_as_emphasis_in_the_word_file():
    body, _ = notes_export.markdown_to_body("- Complexity is **O(k * n * d + n * d^2)** for *separable* convolutions, k * n.")
    assert "<w:b/></w:rPr><w:t xml:space=\"preserve\">O(k * n * d + n * d^2)</w:t>" in body
    assert "<w:i/></w:rPr><w:t xml:space=\"preserve\">separable</w:t>" in body
    assert "k * n." in body
