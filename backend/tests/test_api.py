"""HTTP endpoints, with the Gemini model replaced by a fake so results are deterministic."""
import pytest
from fastapi.testclient import TestClient

import main
import rag
from gemini_client import AIError
from pdf_factory import NEEDLES, QUESTIONS, make_pdf, study_guide_pdf

prompts: list[str] = []


@pytest.fixture
def fake_model(monkeypatch):
    prompts.clear()

    def fake(prompt, **kwargs):
        prompts.append(prompt)
        return "- fake model output"

    monkeypatch.setattr(rag, "call_model", fake)
    return prompts


@pytest.fixture
def model_down(monkeypatch):
    def down(prompt, **kwargs):
        raise AIError("Could not reach the Gemini API.", 503)

    monkeypatch.setattr(rag, "call_model", down)


@pytest.fixture(scope="module")
def client():
    with TestClient(main.app) as c:
        yield c


def upload(client, data, name="guide.pdf"):
    return client.post("/upload-pdf", files={"file": (name, data, "application/pdf")})


def test_upload_indexes_the_whole_pdf(client, fake_model):
    r = upload(client, study_guide_pdf(30))
    assert r.status_code == 200
    body = r.json()
    assert len(body["document_id"]) == 32
    assert body["page_count"] == 30
    assert body["pages_with_text"] == 30
    assert body["chunk_count"] >= 30
    assert body["metadata"]["title"] == "Earth Science Study Guide"
    assert body["summary"] == "- fake model output"
    assert body["summary_error"] is None
    assert body["text_truncated"] is True
    # Fields the existing frontend relies on are still present.
    assert {"filename", "extracted_text", "summary", "summary_error"} <= body.keys()


def test_summary_covers_the_whole_document(client, fake_model):
    upload(client, study_guide_pdf(30))
    section_prompts = [p for p in prompts if "Summarize this part" in p]
    assert len(section_prompts) >= 2, "a long PDF is summarised in sections"
    assert "pages 1-" in section_prompts[0]
    assert "-30)" in section_prompts[-1], "the last section reaches the last page"
    assert "Combine these notes" in prompts[-1]


def test_upload_without_summary_then_summary_endpoint(client, fake_model):
    r = client.post(
        "/upload-pdf?summarize=false",
        files={"file": ("guide.pdf", study_guide_pdf(30), "application/pdf")},
    )
    body = r.json()
    assert body["document_id"] and body["summary"] is None and body["summary_error"] is None
    assert prompts == [], "no model calls during a fast upload"

    r = client.post(f"/documents/{body['document_id']}/summary")
    assert r.status_code == 200 and r.json()["summary"] == "- fake model output"
    calls = len(prompts)
    client.post(f"/documents/{body['document_id']}/summary")
    assert len(prompts) == calls, "the summary is cached"

    assert client.post(f"/documents/{'e' * 32}/summary").status_code == 404


def test_summary_endpoint_reports_model_errors(client, monkeypatch):
    doc_id = client.post(
        "/upload-pdf?summarize=false",
        files={"file": ("g.pdf", study_guide_pdf(3, needles={}), "application/pdf")},
    ).json()["document_id"]

    def down(prompt, **kwargs):
        raise AIError("The AI model took too long to respond.", 504)

    monkeypatch.setattr(rag, "call_model", down)
    r = client.post(f"/documents/{doc_id}/summary")
    assert r.status_code == 504
    assert "summary" not in r.json()


@pytest.mark.parametrize("position", ["beginning", "middle", "end"])
def test_ask_returns_answer_with_page_references(client, fake_model, position):
    doc_id = upload(client, study_guide_pdf(30)).json()["document_id"]
    question, page, expected = QUESTIONS[position]
    prompts.clear()

    r = client.post("/ask", json={"document_id": doc_id, "question": question})
    assert r.status_code == 200
    body = r.json()
    assert body["answer"] == "- fake model output"
    assert page in body["pages"]
    assert body["sources"][0]["page"] == page
    assert expected in body["sources"][0]["excerpt"]
    # The model was given the right page's text.
    assert NEEDLES[page].split(",")[0] in prompts[0]


def test_unanswerable_question_says_not_found(client, fake_model):
    doc_id = upload(client, study_guide_pdf(30)).json()["document_id"]
    prompts.clear()
    r = client.post("/ask", json={"document_id": doc_id, "question": "Who painted the Mona Lisa?"})
    assert r.status_code == 200
    assert r.json() == {"answer": rag.NOT_FOUND_ANSWER, "sources": [], "pages": []}
    assert prompts == []


def test_chat_makes_one_model_call_per_question(client, monkeypatch):
    """Each call uses free-tier quota: a question costs exactly one."""
    doc_id = upload(client, study_guide_pdf(30)).json()["document_id"]
    calls = []

    def model(prompt, **kwargs):
        calls.append(prompt)
        return "It gets 23 millimetres a year (page 29)"  # no full stop: still accepted

    monkeypatch.setattr(rag, "call_model", model)
    r = client.post("/ask", json={"document_id": doc_id, "question": QUESTIONS["end"][0]})
    assert r.json()["answer"] == "It gets 23 millimetres a year (page 29)"
    assert len(calls) == 1


def test_follow_up_question_uses_the_conversation(client, fake_model):
    """'Why did it shrink so much?' only makes sense after the glacier question."""
    doc_id = upload(client, study_guide_pdf(30)).json()["document_id"]
    first, page, _ = QUESTIONS["beginning"]
    history = [
        {"role": "user", "text": first},
        {"role": "assistant", "text": "It retreated 412 metres between 1990 and 2020 (page 2)."},
    ]
    prompts.clear()
    r = client.post("/ask", json={"document_id": doc_id, "question": "Why did it shrink so much?", "history": history})
    assert r.status_code == 200
    assert page in r.json()["pages"], "the follow-up finds the page the conversation is about"
    assert len(prompts) == 1, "a follow-up still costs one model call"
    assert "Conversation so far:" in prompts[0]
    assert f"Student: {first}" in prompts[0]
    assert "Tutor: It retreated 412 metres" in prompts[0]
    assert NEEDLES[page].split(",")[0] in prompts[0]


def test_only_recent_history_is_sent_to_the_model(client, fake_model):
    doc_id = upload(client, study_guide_pdf(30)).json()["document_id"]
    history = [{"role": "user" if i % 2 == 0 else "assistant", "text": f"message number {i}"} for i in range(12)]
    history[-1]["text"] = "A" * 3000
    prompts.clear()
    client.post("/ask", json={"document_id": doc_id, "question": QUESTIONS["end"][0], "history": history})
    assert "message number 5" not in prompts[0]
    assert "message number 6" in prompts[0] and "message number 10" in prompts[0]
    assert "A" * rag.HISTORY_ANSWER_CHARS in prompts[0] and "A" * (rag.HISTORY_ANSWER_CHARS + 1) not in prompts[0]


def test_question_without_history_has_no_conversation_section(client, fake_model):
    doc_id = upload(client, study_guide_pdf(30)).json()["document_id"]
    prompts.clear()
    client.post("/ask", json={"document_id": doc_id, "question": QUESTIONS["middle"][0], "history": []})
    assert "Conversation so far" not in prompts[0]


def test_history_is_validated(client):
    bad = {"document_id": "a" * 32, "question": "why?", "history": [{"role": "system", "text": "hi"}]}
    assert client.post("/ask", json=bad).status_code == 422
    too_many = {"document_id": "a" * 32, "question": "why?", "history": [{"role": "user", "text": "x"}] * 21}
    assert client.post("/ask", json=too_many).status_code == 422


def test_unknown_document_is_404(client):
    r = client.post("/ask", json={"document_id": "f" * 32, "question": "hello"})
    assert r.status_code == 404
    r = client.post("/ask", json={"document_id": "../../etc", "question": "hello"})
    assert r.status_code == 404


def test_legacy_context_requests_still_work(client, fake_model):
    r = client.post("/ask", json={"context": "Plants make glucose.", "question": "What do plants make?"})
    assert r.status_code == 200
    assert r.json()["answer"] == "- fake model output"
    assert "Plants make glucose." in prompts[-1]


def test_ask_validation(client):
    assert client.post("/ask", json={"question": "  ", "document_id": "a" * 32}).status_code == 400
    assert client.post("/ask", json={"question": "hi"}).status_code == 400
    assert client.post("/ask", json={"document_id": "a" * 32}).status_code == 422


def test_blank_or_scanned_pdf(client, fake_model):
    r = upload(client, make_pdf([None, None]), "scan.pdf")
    assert r.status_code == 200
    body = r.json()
    assert body["document_id"] is None
    assert body["summary"] is None
    assert "scanned" in body["summary_error"]
    assert prompts == []


def test_partly_scanned_pdf_warns_about_missing_pages(client, fake_model):
    text = "Volcanoes form where magma reaches the surface of the Earth."
    r = upload(client, make_pdf([text, None, text, None, None]))
    body = r.json()
    assert body["document_id"]
    assert body["pages_without_text"] == [2, 4, 5]
    assert "page 2, 4, 5" in body["warnings"][0]


def test_upload_works_while_the_model_is_down(client, model_down):
    r = upload(client, study_guide_pdf(5, needles={}))
    assert r.status_code == 200
    body = r.json()
    assert body["document_id"], "the document is still indexed for later questions"
    assert body["summary"] is None
    assert "Could not reach the Gemini API" in body["summary_error"]

    r = client.post("/ask", json={"document_id": body["document_id"], "question": "What are glaciers?"})
    assert r.status_code == 503
    assert "answer" not in r.json()


def test_document_info_and_delete(client, fake_model):
    doc_id = upload(client, study_guide_pdf(3, needles={})).json()["document_id"]
    info = client.get(f"/documents/{doc_id}").json()
    assert info["page_count"] == 3 and info["filename"] == "guide.pdf"
    assert client.delete(f"/documents/{doc_id}").status_code == 200
    assert client.get(f"/documents/{doc_id}").status_code == 404
    assert client.post("/ask", json={"document_id": doc_id, "question": "glaciers"}).status_code == 404


def test_upload_rejections(client):
    assert upload(client, b"hello", "notes.txt").status_code == 400
    assert upload(client, b"not a pdf", "fake.pdf").status_code == 400
    assert upload(client, b"", "empty.pdf").status_code == 400
    assert upload(client, b"%PDF-1.4\ngarbage", "bad.pdf").status_code == 400
    r = upload(client, study_guide_pdf(1, needles={}), "../../evil.pdf")
    assert r.json()["filename"] == "evil.pdf"


def test_latex_math_markers_are_removed_from_answers():
    """Gemini writes "$W = m * g$"; the frontend renders Markdown, not LaTeX."""
    assert rag.plain_math("The formula is $W = m * g$ (page 4).") == "The formula is W = m * g (page 4)."
    assert rag.plain_math(r"$$F = m \times a$$") == "F = m × a"
