"""Flashcards, AI Explain, practice mode and progress tracking.

The Gemini model is replaced by fakes that build their output from the text in
the prompt (so grounding checks see real document text) plus some made-up
items that the checks must reject.
"""
import json
import random
import re

import pytest
from fastapi.testclient import TestClient

import flashcards
import main
import practice
import rag
import study_db
from pdf_factory import study_guide_pdf

ABSURD = ["Purple elephants dance on the moon every night", "Bicycles were invented by deep sea fish",
          "Volcanic glass is made of melted cheese"]


@pytest.fixture(scope="module")
def client():
    with TestClient(main.app) as c:
        yield c


def upload(client, pages=12):
    r = client.post("/upload-pdf?summarize=false",
                    files={"file": ("guide.pdf", study_guide_pdf(pages, needles={}), "application/pdf")})
    assert r.status_code == 200
    return r.json()["document_id"]


def sentences_after(prompt: str, marker: str) -> list[str]:
    text = prompt.split(marker, 1)[1].split(":\n", 1)[1]
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if len(s.split()) >= 6 and not s.startswith("Chapter")]


# ---------------------------------------------------------------------------
# Flashcards
# ---------------------------------------------------------------------------
@pytest.fixture
def card_model(monkeypatch):
    calls = []

    def fake(prompt, **kwargs):
        calls.append(prompt)
        n = int(re.search(r"Make (\d+) study flashcards", prompt).group(1))
        cards = [{"front": "What do purple elephants eat on the moon?", "back": ABSURD[0]}]
        for s in sentences_after(prompt, "Text (")[: n - 1]:
            cards.append({"front": "What does the text say about " + " ".join(s.split()[:5]) + "?", "back": s})
        return json.dumps({"topic": "Earth science basics", "cards": cards})

    monkeypatch.setattr(flashcards, "call_model", fake)
    return calls


def test_flashcards_are_generated_grounded_and_stored(client, card_model):
    doc = upload(client)
    r = client.post(f"/documents/{doc}/flashcards", json={"count": 10})
    assert r.status_code == 200, r.text
    body = r.json()
    cards = body["cards"]
    assert 1 <= len(cards) <= 10
    assert len(card_model) <= 5, "one Gemini request per section, at most FLASHCARDS_MAX_SECTIONS"
    assert not any("elephants" in c["back"] for c in cards), "ungrounded cards are rejected"
    for c in cards:
        assert c["front"] and c["back"] and c["page"] >= 1 and c["topic"]
        assert c["bookmarked"] is False and c["review_count"] == 0
    # Stored: the deck can be read back.
    stored = client.get(f"/documents/{doc}/flashcards").json()["cards"]
    assert [c["id"] for c in stored] == [c["id"] for c in cards]


def test_repeated_topics_are_told_apart_by_pages(client, card_model):
    doc = upload(client)
    cards = client.post(f"/documents/{doc}/flashcards", json={"count": 10}).json()["cards"]
    topics = {c["topic"] for c in cards}
    assert len(topics) > 1 and any("page" in t for t in topics)


def test_bookmark_review_and_regeneration_keeps_bookmarked_cards(client, card_model):
    doc = upload(client)
    cards = client.post(f"/documents/{doc}/flashcards", json={"count": 10}).json()["cards"]
    first, second = cards[0], cards[1]

    r = client.patch(f"/flashcards/{first['id']}", json={"bookmarked": True})
    assert r.status_code == 200 and r.json()["bookmarked"] is True
    r = client.post(f"/flashcards/{second['id']}/review", json={"result": "learning"})
    assert r.json()["review_count"] == 1 and r.json()["last_result"] == "learning"
    client.post(f"/flashcards/{second['id']}/review", json={"result": "known"})
    assert client.get(f"/documents/{doc}/flashcards").json()["cards"][1]["review_count"] == 2

    saved = client.get("/flashcards", params={"bookmarked": True, "document_id": doc}).json()["cards"]
    assert [c["id"] for c in saved] == [first["id"]]
    assert saved[0]["document_name"] == "guide.pdf"

    regenerated = client.post(f"/documents/{doc}/flashcards", json={"count": 10}).json()["cards"]
    assert first["id"] in [c["id"] for c in regenerated], "bookmarked cards survive a new deck"
    assert second["id"] not in [c["id"] for c in regenerated]
    fronts = [c["front"].lower() for c in regenerated]
    assert len(fronts) == len(set(fronts)), "the kept card isn't added twice"


def test_flashcard_validation_and_errors(client, card_model):
    doc = upload(client, pages=3)
    assert client.post(f"/documents/{doc}/flashcards", json={"count": 7}).status_code == 422
    assert client.post(f"/documents/{'e' * 32}/flashcards", json={"count": 10}).status_code == 404
    assert client.patch("/flashcards/999999", json={"bookmarked": True}).status_code == 404
    assert client.post("/flashcards/999999/review", json={"result": "known"}).status_code == 404
    card = client.post(f"/documents/{doc}/flashcards", json={"count": 10}).json()["cards"][0]
    assert client.post(f"/flashcards/{card['id']}/review", json={"result": "maybe"}).status_code == 422
    assert client.get("/documents/not-an-id/flashcards").status_code == 404


def test_no_usable_cards_is_a_clear_error(client, monkeypatch):
    doc = upload(client, pages=3)
    monkeypatch.setattr(flashcards, "call_model", lambda p, **k: json.dumps({"cards": [{"front": "What is love?", "back": ABSURD[1]}]}))
    r = client.post(f"/documents/{doc}/flashcards", json={"count": 10})
    assert r.status_code == 502 and "couldn't write flashcards" in r.json()["detail"]


# ---------------------------------------------------------------------------
# AI Explain
# ---------------------------------------------------------------------------
@pytest.fixture
def explain_model(monkeypatch):
    prompts = []

    def fake(prompt, **kwargs):
        prompts.append(prompt)
        return "Plates are big pieces of the Earth's shell that move, like $x$ rafts (page 1)."

    monkeypatch.setattr(rag, "call_model", fake)
    return prompts


@pytest.mark.parametrize("style", ["simple", "detailed", "examples", "steps"])
def test_explain_uses_the_selection_style_and_context(client, explain_model, style):
    doc = upload(client)
    selection = "Where plates pull apart, new crust forms at mid-ocean ridges."
    r = client.post(f"/documents/{doc}/explain", json={"text": selection, "style": style, "page": 1})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["style"] == style
    assert "$" not in body["explanation"], "LaTeX markers are removed"
    assert 1 in body["pages"]
    prompt = explain_model[-1]
    assert selection in prompt
    assert rag.EXPLAIN_STYLES[style] in prompt
    assert "[Page 1]" in prompt and "Plate tectonics describes" in prompt, "the page's text is context"
    assert len(explain_model) == 1, "one Gemini request"


def test_explain_follow_up_includes_question_and_history(client, explain_model):
    doc = upload(client)
    history = [{"role": "user", "text": "Explain: new crust forms at mid-ocean ridges"},
               {"role": "assistant", "text": "New crust is made where plates separate."}]
    r = client.post(f"/documents/{doc}/explain", json={
        "text": "new crust forms at mid-ocean ridges", "style": "simple",
        "question": "Why does it happen there?", "history": history})
    assert r.status_code == 200
    prompt = explain_model[-1]
    assert "follow-up question: Why does it happen there?" in prompt
    assert "Tutor: New crust is made where plates separate." in prompt


def test_explain_validation(client, explain_model):
    doc = upload(client, pages=3)
    assert client.post(f"/documents/{doc}/explain", json={"text": "ok", "style": "simple"}).status_code == 422
    assert client.post(f"/documents/{doc}/explain", json={"text": "   a    ", "style": "simple"}).status_code == 400
    assert client.post(f"/documents/{doc}/explain", json={"text": "plates move", "style": "poem"}).status_code == 422
    assert client.post(f"/documents/{doc}/explain", json={"text": "x" * 4001}).status_code == 422
    assert client.post(f"/documents/{'e' * 32}/explain", json={"text": "plates move"}).status_code == 404
    assert explain_model == []


def test_explain_reports_ai_errors(client, monkeypatch):
    from gemini_client import QUOTA_MESSAGE, AIError

    doc = upload(client, pages=3)

    def quota(prompt, **kwargs):
        raise AIError(QUOTA_MESSAGE, 429)

    monkeypatch.setattr(rag, "call_model", quota)
    r = client.post(f"/documents/{doc}/explain", json={"text": "plates move over the mantle"})
    assert r.status_code == 429 and r.json()["detail"] == QUOTA_MESSAGE


# ---------------------------------------------------------------------------
# Practice mode
# ---------------------------------------------------------------------------
@pytest.fixture
def practice_model(monkeypatch):
    calls = {"generate": 0, "verify": 0}

    def fake(prompt, **kwargs):
        if prompt.startswith("Answer each question"):
            calls["verify"] += 1
            return "{}"  # no usable answers: questions are kept
        calls["generate"] += 1
        asks = dict((t.replace(" ", "_"), int(n)) for n, t in
                    re.findall(r"(\d+) (multiple choice|true false|short answer)", prompt.split("using ONLY")[0]))
        sentences = sentences_after(prompt, "Study text (")
        rng = random.Random(len(prompt))
        out = []
        for _ in range(asks.get("multiple_choice", 0)):
            s = rng.choice(sentences)
            out.append({"type": "multiple_choice", "question": "According to the text, which is correct about "
                        + " ".join(s.split()[:5]) + "?", "correct_answer": s[:240], "wrong_answers": ABSURD,
                        "explanation": "x"})
        for i in range(asks.get("true_false", 0)):
            s = rng.choice(sentences)
            out.append({"type": "true_false", "statement": s, "answer": i % 2 == 0, "explanation": "y", "topic": "Layer facts"})
        for _ in range(asks.get("short_answer", 0)):
            s = rng.choice(sentences)
            words = s.rstrip(".").split()
            out.append({"type": "short_answer", "question": "What does the text say about " + " ".join(words[:4]) + "?",
                        "answer": " ".join(words[4:12]), "explanation": "z"})
        out.append({"type": "true_false", "statement": ABSURD[0], "answer": True})  # must be rejected
        return json.dumps({"topic": "Earth science", "questions": out})

    monkeypatch.setattr(practice, "call_model", fake)
    return calls


def test_practice_mixes_the_requested_types(client, practice_model):
    doc = upload(client)
    r = client.post(f"/documents/{doc}/practice", json={"count": 6, "difficulty": "easy",
                                                       "types": ["mcq", "true_false", "short"]})
    assert r.status_code == 200, r.text
    qs = r.json()["questions"]
    assert 1 <= len(qs) <= 6
    assert {q["type"] for q in qs} <= {"mcq", "true_false", "short"}
    assert len({q["type"] for q in qs}) >= 2
    assert not any("elephants" in q["question"] for q in qs)
    for q in qs:
        assert q["topic"] and q["page"] >= 1 and q["explanation"] and q["difficulty"] == "easy"
        if q["type"] == "mcq":
            assert len(q["options"]) == 4 and 0 <= q["answer"] < 4
        elif q["type"] == "true_false":
            assert isinstance(q["answer"], bool)
        else:
            assert isinstance(q["answer"], str) and q["answer"]
    # At most one check request per batch (none when a batch has only short answers).
    assert 1 <= practice_model["verify"] <= practice_model["generate"]


def test_practice_with_only_short_answers_needs_no_check_request(client, practice_model):
    doc = upload(client)
    r = client.post(f"/documents/{doc}/practice", json={"count": 3, "types": ["short"]})
    assert r.status_code == 200
    assert {q["type"] for q in r.json()["questions"]} == {"short"}
    assert practice_model["verify"] == 0


def test_practice_validation(client, practice_model):
    doc = upload(client, pages=3)
    for bad in ({"count": 2}, {"count": 21}, {"types": []}, {"types": ["essay"]}, {"difficulty": "extreme"}):
        assert client.post(f"/documents/{doc}/practice", json=bad).status_code == 422, bad
    assert client.post(f"/documents/{'e' * 32}/practice", json={}).status_code == 404


def test_verify_drops_questions_the_model_answers_differently(monkeypatch):
    passage = [{"text": "The troposphere is the lowest layer of the atmosphere.", "page": 2}]
    items = [
        {"type": "mcq", "question": "Q1", "options": ["a", "b", "c", "d"], "answer": 1},
        {"type": "true_false", "question": "The troposphere is the highest layer.", "answer": True},
        {"type": "true_false", "question": "The troposphere is the lowest layer.", "answer": True},
        {"type": "short", "question": "Q4", "answer": "troposphere"},
    ]
    monkeypatch.setattr(practice, "call_model", lambda p, **k: '{"answers": ["B", "false", "true"]}')
    assert practice.verify(items, passage) == [True, False, True, True]


@pytest.mark.parametrize("answer, verdict", [
    ("the stratosphere contains the ozone layer", "correct"),
    ("Ozone layer is in the stratosphere", "correct"),
    ("the ozone layer", "partial"),
    ("troposphere", "incorrect"),
    ("I don't know", "incorrect"),
    ("", "incorrect"),
])
def test_short_answers_are_graded_locally(client, answer, verdict):
    r = client.post("/practice/grade", json={"reference": "The stratosphere contains the ozone layer", "answer": answer})
    assert r.status_code == 200
    assert r.json()["verdict"] == verdict, r.json()


def test_numbers_in_the_expected_answer_are_required(client):
    r = client.post("/practice/grade", json={"reference": "412 metres", "answer": "about 300 metres"})
    assert r.json()["verdict"] != "correct"
    r = client.post("/practice/grade", json={"reference": "412 metres", "answer": "412 m"})
    assert r.json()["verdict"] in ("correct", "partial")


# ---------------------------------------------------------------------------
# Progress
# ---------------------------------------------------------------------------
def attempts(topic, right, wrong, page=3, qtype="mcq"):
    return ([{"question": f"{topic} q{i}", "topic": topic, "qtype": qtype, "correct": True, "page": page} for i in range(right)]
            + [{"question": f"{topic} w{i}", "topic": topic, "qtype": qtype, "correct": False, "page": page} for i in range(wrong)])


def test_progress_tracks_sessions_cards_and_weak_topics(client, card_model):
    doc = upload(client)
    before = client.get("/progress").json()["overall"]

    r = client.post("/progress/sessions", json={"document_id": doc, "mode": "quiz", "difficulty": "medium",
                                                "attempts": attempts("Volcanoes", 1, 3, page=4) + attempts("Glaciers", 2, 0)})
    assert r.status_code == 200 and r.json()["correct"] == 3 and r.json()["total"] == 6
    client.post("/progress/sessions", json={"document_id": doc, "mode": "practice", "difficulty": "easy",
                                            "attempts": attempts("Rivers", 3, 1, qtype="short")})
    cards = client.post(f"/documents/{doc}/flashcards", json={"count": 10}).json()["cards"]
    client.post(f"/flashcards/{cards[0]['id']}/review", json={"result": "known"})
    client.post(f"/flashcards/{cards[1]['id']}/review", json={"result": "learning"})
    client.patch(f"/flashcards/{cards[2]['id']}", json={"bookmarked": True})

    p = client.get("/progress", params={"document_id": doc}).json()
    o = p["overall"]
    assert o["quizzes"] == 1 and o["practice_sessions"] == 1
    assert o["questions_attempted"] == 10 and o["questions_correct"] == 6 and o["accuracy"] == 0.6
    assert o["quiz_accuracy"] == 0.5 and o["practice_accuracy"] == 0.75
    assert o["flashcards_reviewed"] == 2 and o["flashcards_known"] == 1 and o["flashcards_bookmarked"] == 1
    assert 0 < o["learning_progress"] < 1

    weak = {w["topic"]: w for w in p["weak_topics"]}
    assert "Volcanoes" in weak and "Glaciers" not in weak and "Rivers" not in weak
    assert weak["Volcanoes"]["accuracy"] == 0.25 and weak["Volcanoes"]["pages"] == [4]
    assert "page 4" in weak["Volcanoes"]["suggestion"]
    assert any(w["learning_cards"] == 1 for w in p["weak_topics"]), "a card still being learnt marks its topic"

    [d] = p["by_document"]
    assert d["name"] == "guide.pdf" and d["sessions"] == 2 and d["questions"] == 10 and d["flashcards"] == len(cards)
    assert len(p["daily"]) == 14 and p["daily"][-1]["questions"] == 10 and p["daily"][-1]["reviews"] == 2
    assert [s["mode"] for s in p["recent_sessions"]] == ["quiz", "practice"]
    kinds = {e["kind"] for e in p["recent_activity"]}
    assert {"quiz", "practice", "review", "flashcards_generated"} <= kinds

    after = client.get("/progress").json()["overall"]
    assert after["questions_attempted"] == before["questions_attempted"] + 10


def test_progress_is_persistent_in_sqlite(client):
    doc = upload(client, pages=3)
    client.post("/progress/sessions", json={"document_id": doc, "mode": "quiz", "attempts": attempts("Soil", 1, 1)})
    import config, sqlite3
    with sqlite3.connect(config.STUDY_DB_PATH) as db:
        assert db.execute("SELECT COUNT(*) FROM question_attempts WHERE document_id = ?", (doc,)).fetchone()[0] == 2
        assert db.execute("PRAGMA user_version").fetchone()[0] == study_db.SCHEMA_VERSION


def test_progress_survives_expiry_and_is_removed_on_delete(client, card_model):
    import vector_store

    doc = upload(client, pages=3)
    client.post(f"/documents/{doc}/flashcards", json={"count": 10})
    client.post("/progress/sessions", json={"document_id": doc, "mode": "quiz", "attempts": attempts("Soil", 1, 1)})
    vector_store.delete_document(doc)  # what expiry does
    p = client.get("/progress", params={"document_id": doc}).json()
    assert p["overall"]["questions_attempted"] == 2 and p["by_document"][0]["name"] == "guide.pdf"
    assert client.get(f"/documents/{doc}/flashcards").json()["cards"], "cards stay available"
    # Results can still be recorded for a known document...
    r = client.post("/progress/sessions", json={"document_id": doc, "mode": "quiz", "attempts": attempts("Soil", 1, 0)})
    assert r.status_code == 200

    assert client.delete(f"/documents/{doc}").status_code == 200
    # Deleted means gone: the document is unknown, and nothing of it is left in progress.
    assert client.get("/progress", params={"document_id": doc}).status_code == 404
    assert client.get(f"/documents/{doc}/flashcards").status_code == 404
    assert all(d["document_id"] != doc for d in client.get("/progress").json()["by_document"])
    assert client.delete(f"/documents/{doc}").status_code == 404


def test_session_validation(client):
    doc = upload(client, pages=3)
    ok = {"document_id": doc, "mode": "practice", "attempts": attempts("Soil", 1, 0)}
    assert client.post("/progress/sessions", json=ok).status_code == 200
    assert client.post("/progress/sessions", json={**ok, "attempts": []}).status_code == 422
    assert client.post("/progress/sessions", json={**ok, "mode": "exam"}).status_code == 422
    assert client.post("/progress/sessions", json={**ok, "document_id": "e" * 32}).status_code == 404
    assert client.post("/progress/sessions", json={**ok, "document_id": "../x"}).status_code == 404
    bad_attempt = {**ok, "attempts": [{"question": "q", "qtype": "essay", "correct": True}]}
    assert client.post("/progress/sessions", json=bad_attempt).status_code == 422
    assert client.get("/progress", params={"document_id": "nope"}).status_code == 404


def test_quiz_questions_carry_a_topic(monkeypatch):
    import study_tools

    def fake(prompt, **kwargs):
        if prompt.startswith("Answer each"):
            return "{}"
        s = sentences_after(prompt, "Study text (")[0]
        return json.dumps({"topic": "Plate tectonics", "questions": [{
            "question": "According to the text, which is correct about " + " ".join(s.split()[:5]) + "?",
            "correct_answer": s[:240], "wrong_answers": ABSURD, "explanation": "x"}]})

    monkeypatch.setattr(study_tools, "call_model", fake)
    info, _ = rag.ingest_pdf(study_guide_pdf(3, needles={}), "t.pdf")
    quiz = study_tools.generate_quiz(info["document_id"], 5, "easy", seed=1)
    assert quiz["questions"] and all(q["topic"] == "Plate tectonics" for q in quiz["questions"])


def test_practice_questions_keep_their_own_topic(client, practice_model):
    """A question's own topic is used for weak-topic tracking; the passage topic when it has none."""
    doc = upload(client)
    r = client.post(f"/documents/{doc}/practice", json={"count": 6, "types": ["mcq", "true_false"]})
    assert r.status_code == 200
    for q in r.json()["questions"]:
        assert q["topic"] == ("Layer facts" if q["type"] == "true_false" else "Earth science")


def test_weak_topics_follow_recent_performance(client):
    """A topic the student has since mastered is no longer weak; the worst topics come first."""
    doc = upload(client, pages=3)

    def session(topic, results):
        r = client.post("/progress/sessions", json={"document_id": doc, "mode": "practice", "attempts": [
            {"question": f"{topic} {i}", "topic": topic, "correct": ok, "page": 2} for i, ok in enumerate(results)]})
        assert r.status_code == 200

    session("Glaciers", [False] * 6)          # weak: 0 of 6
    session("Erosion", [False, True])         # weak but with less evidence: 1 of 2
    session("Volcanoes", [False] * 4)         # weak at first...
    session("Volcanoes", [True] * 8)          # ...then 8 right in a row
    weak = {w["topic"]: w for w in client.get("/progress", params={"document_id": doc}).json()["weak_topics"]}
    assert "Volcanoes" not in weak
    assert list(weak)[:2] == ["Glaciers", "Erosion"]
    assert weak["Glaciers"]["pages"] == [2] and weak["Glaciers"]["total_attempts"] == 6

    session("Glaciers", [True] * 5)           # improving, still weak over the latest 8 (5 of 8)
    glaciers = next(w for w in client.get("/progress", params={"document_id": doc}).json()["weak_topics"]
                    if w["topic"] == "Glaciers")
    assert glaciers["attempts"] == 8 and glaciers["correct"] == 5 and glaciers["improving"] is True
    assert "latest 8" in glaciers["reason"]
