"""Quiz and key-point endpoints, with the model replaced by fakes.

The fakes read the study text in the prompt and answer the way a model
would, including the mistakes small models make (general-knowledge
questions, broken option lists, invented formulas), so these tests check
that only grounded, well-formed items reach the student.
"""
import json
import re

import pytest
from fastapi.testclient import TestClient

import main
import study_tools
from gemini_client import AIError
from pdf_factory import make_pdf, study_guide_pdf

PHYSICS_PAGES = [
    "Chapter 1. Motion. Velocity is the rate of change of displacement with time. "
    "Average speed is calculated with the formula v = d / t, where d is distance and t is time. "
    "A car that travels 120 kilometres in 2 hours has an average speed of 60 kilometres per hour.",
    "Chapter 2. Forces. Newton's second law states that force equals mass times acceleration, "
    "written F = m * a. Friction is a force that opposes motion between two surfaces in contact. "
    "The newton is the unit of force, named after Isaac Newton.",
    "Chapter 3. Energy. Kinetic energy is the energy an object has because of its motion. "
    "It is calculated with KE = 0.5 * m * v^2. Energy cannot be created or destroyed, only changed "
    "from one form to another. This is the law of conservation of energy.",
]

calls: list[dict] = []


def study_text(prompt: str) -> tuple[str, str]:
    """(page label, text) of the passage the prompt asks about."""
    match = re.search(r"\((pages? [\d-]+)\):\n(.*)\Z", prompt, re.S)
    return match.group(1), match.group(2)


def sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=\.)\s+", text.replace("\n", " ")) if len(s.split()) >= 6]


def grounded_questions(prompt: str) -> str:
    """Questions a good model would write: taken from the passage itself."""
    count = int(re.search(r"Write (\d+) multiple-choice", prompt).group(1))
    _, text = study_text(prompt)
    questions = []
    for s in sentences(text)[:count]:
        words = s.rstrip(".").split()
        questions.append({
            "question": f"According to the text, which statement about {' '.join(words[:7])} is correct?",
            "options": [
                s,
                "Purple elephants migrate to Saturn every winter.",
                "Volcanic glass is made entirely of frozen seawater.",
                "Bicycles were invented on the planet Mars.",
            ],
            "answer": 0,
            "explanation": f"The text says: {s}",
        })
    return json.dumps({"questions": questions})


@pytest.fixture(autouse=True)
def no_answer_check(monkeypatch):
    """The answer check is a second model call; its own test turns it on.

    Passages are kept short here: the test documents repeat a few topic
    sentences, so long passages would leave the fakes too few distinct ones."""
    import config

    monkeypatch.setattr(config, "QUIZ_ANSWER_CHECK", False)
    monkeypatch.setattr(config, "QUIZ_PASSAGE_CHARS", 1600)
    monkeypatch.setattr(config, "QUIZ_QUESTIONS_PER_CALL", 3)


@pytest.fixture
def fake_model(monkeypatch):
    calls.clear()

    def fake(prompt, **kwargs):
        calls.append({"prompt": prompt, **kwargs})
        if "multiple-choice" in prompt:
            return grounded_questions(prompt)
        return json.dumps(good_key_points(prompt))

    monkeypatch.setattr(study_tools, "call_model", fake)
    return calls


def good_key_points(prompt: str) -> dict:
    _, text = re.search(r"\((pages? [\d-]+)\)", prompt).group(1), prompt.split("Text:\n", 1)[1]
    first = sentences(text)
    return {
        "topic": "Motion, forces and energy",
        "points": first[:3] + ["The French Revolution began in 1789 with the storming of the Bastille."],
        "definitions": [
            {"term": "Velocity", "definition": "the rate of change of displacement with time"},
            {"term": "Photosynthesis", "definition": "how plants turn light into food"},
        ],
        "formulas": [
            {"formula": "v = d / t", "meaning": "average speed"},
            {"formula": "E = mc^2", "meaning": "mass-energy equivalence"},
        ],
        "facts": ["The newton is the unit of force, named after Isaac Newton."],
        "keywords": ["friction", "kinetic energy", "quantum entanglement"],
    }


@pytest.fixture(scope="module")
def client():
    with TestClient(main.app) as c:
        yield c


def upload(client, data, name="notes.pdf"):
    r = client.post("/upload-pdf?summarize=false", files={"file": (name, data, "application/pdf")})
    assert r.status_code == 200
    return r.json()["document_id"]


# ---------------------------------------------------------------------------
# Quiz
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("count", [5, 10, 15])
def test_quiz_has_requested_number_of_valid_questions(client, fake_model, count):
    doc = upload(client, study_guide_pdf(30))
    r = client.post(f"/documents/{doc}/quiz", json={"num_questions": count, "difficulty": "easy"})
    assert r.status_code == 200
    body = r.json()
    assert body["requested"] == count and body["difficulty"] == "easy"
    assert len(body["questions"]) == count
    for i, q in enumerate(body["questions"], start=1):
        assert q["id"] == i
        assert len(q["options"]) == 4 and len(set(q["options"])) == 4
        assert 0 <= q["answer"] <= 3
        assert q["explanation"] and q["difficulty"] == "easy"
        assert 1 <= q["page"] <= 30
        # The correct option is the document's own sentence, from the cited page.
        assert "elephants" not in q["options"][q["answer"]]
    assert all(c["json_mode"] for c in calls)


def unique_pages(n: int) -> list[str]:
    """Pages that each say something different (the study guide repeats topics)."""
    syllables = ["ka", "lo", "mi", "ru", "te", "vo", "zen", "pa"]
    pages = []
    for i in range(1, n + 1):
        name = (syllables[i % 8] + syllables[(i // 8) % 8] + "ria").capitalize()
        river = (syllables[(i * 3) % 8] + syllables[(i + 5) % 8] + "dale").capitalize()
        pages.append(
            f"Chapter {i}. The {name} observatory was built beside the {river} river in {1800 + i}. "
            f"Its telescope mirror measures {i + 2} metres across and tracks {i * 7} comets every year."
        )
    return pages


def test_quiz_questions_cover_the_whole_document(client, fake_model):
    doc = upload(client, make_pdf(unique_pages(30)))
    body = client.post(f"/documents/{doc}/quiz", json={"num_questions": 15, "difficulty": "medium"}).json()
    pages = [q["page"] for q in body["questions"]]
    assert min(pages) <= 5 and max(pages) >= 25, pages
    assert pages == sorted(pages), "questions follow the document's order"


def test_quiz_options_are_shuffled_and_answer_follows(client, fake_model):
    doc = upload(client, study_guide_pdf(30))
    body = client.post(f"/documents/{doc}/quiz", json={"num_questions": 15, "difficulty": "easy"}).json()
    # The fake always puts the right answer first; the API must not.
    assert len({q["answer"] for q in body["questions"]}) > 1


def test_difficulty_is_passed_to_the_model(client, fake_model):
    doc = upload(client, study_guide_pdf(10))
    client.post(f"/documents/{doc}/quiz", json={"num_questions": 5, "difficulty": "hard"})
    assert all("Difficulty HARD" in c["prompt"] for c in calls)


def test_general_knowledge_questions_are_rejected(client, monkeypatch):
    doc = upload(client, study_guide_pdf(10))

    def off_topic(prompt, **kwargs):
        return json.dumps({"questions": [{
            "question": "What is the capital city of France?",
            "options": ["Paris", "Berlin", "Madrid", "Rome"],
            "answer": 0,
            "explanation": "Paris is the capital of France.",
        }]})

    monkeypatch.setattr(study_tools, "call_model", off_topic)
    r = client.post(f"/documents/{doc}/quiz", json={"num_questions": 5, "difficulty": "easy"})
    assert r.status_code == 502
    assert "couldn't write questions" in r.json()["detail"]


def test_malformed_questions_are_rejected(client, monkeypatch):
    doc = upload(client, make_pdf(PHYSICS_PAGES))
    s = "Friction is a force that opposes motion between two surfaces in contact."
    good = {"question": "What does friction do according to the text?", "answer": "B", "explanation": s,
            "options": ["A) It speeds objects up", f"B) {s}", "C) It creates energy", "D) It removes mass"]}
    bad = [
        {**good, "options": good["options"][:3]},                               # three options
        {**good, "options": [s, s, "x y z", "a b c"], "answer": 0},             # duplicate options
        {**good, "answer": 7},                                                  # no such option
        {**good, "options": [s, "All of the above", "x y", "z w"], "answer": 0},
        "not a question",
    ]

    def model(prompt, **kwargs):
        return "Sure! Here is the quiz:\n```json\n" + json.dumps({"questions": bad + [good]}) + "\n```"

    monkeypatch.setattr(study_tools, "call_model", model)
    body = client.post(f"/documents/{doc}/quiz", json={"num_questions": 5, "difficulty": "easy"}).json()
    questions = body["questions"]
    assert len(questions) == 1, "duplicates of the one valid question are dropped too"
    q = questions[0]
    assert q["options"][q["answer"]] == s, "letter answers and 'B)' labels are understood"
    assert q["page"] == 2


def test_quiz_validation_and_errors(client, fake_model, monkeypatch):
    doc = upload(client, study_guide_pdf(5))
    assert client.post(f"/documents/{doc}/quiz", json={"num_questions": 7}).status_code == 422
    assert client.post(f"/documents/{doc}/quiz", json={"difficulty": "impossible"}).status_code == 422
    assert client.post("/documents/" + "0" * 32 + "/quiz", json={}).status_code == 404

    def down(prompt, **kwargs):
        raise AIError("Could not reach the Gemini API.", 503)

    monkeypatch.setattr(study_tools, "call_model", down)
    r = client.post(f"/documents/{doc}/quiz", json={})
    assert r.status_code == 503 and "Gemini" in r.json()["detail"]


# ---------------------------------------------------------------------------
# Key points
# ---------------------------------------------------------------------------
def test_key_points_keep_only_what_the_document_says(client, fake_model):
    doc = upload(client, make_pdf(PHYSICS_PAGES, title="Physics notes"))
    r = client.post(f"/documents/{doc}/key-points")
    assert r.status_code == 200
    body = r.json()
    sections = body["sections"]

    # The document has chapters, so the notes follow them, one per page here.
    assert [s["title"] for s in sections] == [f"Chapter {i}: Motion, forces and energy" for i in (1, 2, 3)]
    assert [s["pages"] for s in sections] == [{"start": i, "end": i} for i in (1, 2, 3)]

    chapter1, chapter2 = sections[0], sections[1]
    assert "Velocity is the rate of change" in " ".join(p["text"] for p in chapter1["points"])
    everything = json.dumps(body)
    assert "French Revolution" not in everything, "outside knowledge is dropped"
    assert "E = mc^2" not in everything, "invented formulas are dropped"
    assert "Photosynthesis" not in everything, "terms the document doesn't define are dropped"

    assert [d["term"] for d in chapter1["definitions"]] == ["Velocity"]
    assert chapter1["definitions"][0]["page"] == 1
    assert [f["formula"] for f in chapter1["formulas"]] == ["v = d / t"]
    assert chapter1["formulas"][0]["page"] == 1
    newton = {"text": "The newton is the unit of force, named after Isaac Newton.", "page": 2}
    assert newton in chapter2["points"] and chapter2["facts"] == [], "a fact repeating a point is shown once"

    keywords = {k["term"]: k["pages"] for k in body["keywords"]}
    assert keywords["friction"] == [2]
    assert keywords["kinetic energy"] == [3]
    assert "quantum entanglement" not in keywords


def test_documents_without_chapters_are_split_by_pages(client, fake_model):
    from pdf_factory import COOKING_PAGES

    doc = upload(client, make_pdf(COOKING_PAGES))
    sections = client.post(f"/documents/{doc}/key-points").json()["sections"]
    assert [s["title"] for s in sections] == ["Motion, forces and energy"]  # the model's topic
    assert sections[0]["pages"] == {"start": 1, "end": 3}


def test_long_documents_are_split_into_sections(client, fake_model):
    doc = upload(client, study_guide_pdf(30))
    body = client.post(f"/documents/{doc}/key-points").json()
    prompts = [c["prompt"] for c in calls]
    assert len(prompts) == 6, "30 chapters are combined into 6 sections"
    assert "(pages 1-5)" in prompts[0] and "(pages 26-30)" in prompts[-1], "every part of the document is read"
    titles = [s["title"] for s in body["sections"]]
    assert titles[0].startswith("Chapters 1–5") and titles[-1].startswith("Chapters 26–30")


def test_key_points_are_cached_until_refreshed(client, fake_model):
    doc = upload(client, make_pdf(PHYSICS_PAGES))
    first = client.post(f"/documents/{doc}/key-points").json()
    n = len(calls)
    assert client.post(f"/documents/{doc}/key-points").json() == first
    assert len(calls) == n
    client.post(f"/documents/{doc}/key-points?refresh=true")
    assert len(calls) > n


def test_key_points_errors(client, monkeypatch):
    doc = upload(client, make_pdf(PHYSICS_PAGES))
    monkeypatch.setattr(study_tools, "call_model", lambda prompt, **kw: "I am not JSON")
    r = client.post(f"/documents/{doc}/key-points")
    assert r.status_code == 502 and "key points" in r.json()["detail"]

    assert client.post("/documents/" + "0" * 32 + "/key-points").status_code == 404

    client.delete(f"/documents/{doc}")
    assert client.post(f"/documents/{doc}/key-points").status_code == 404


def test_questions_survive_output_cut_off_by_the_token_limit(client, monkeypatch):
    doc = upload(client, make_pdf(PHYSICS_PAGES))
    s = "Friction is a force that opposes motion between two surfaces in contact."
    complete = {"question": "What does friction do according to the text?", "answer": 1, "explanation": s,
                "options": ["It speeds objects up", s, "It creates energy", "It removes mass"]}
    cut_off = '{"questions": [' + json.dumps(complete) + ', {"question": "What is the unit of fo'

    monkeypatch.setattr(study_tools, "call_model", lambda prompt, **kw: cut_off)
    body = client.post(f"/documents/{doc}/quiz", json={"num_questions": 5, "difficulty": "easy"}).json()
    assert [q["question"] for q in body["questions"]] == [complete["question"]]


def test_study_calls_use_the_longer_timeout(client, fake_model):
    doc = upload(client, make_pdf(PHYSICS_PAGES))
    client.post(f"/documents/{doc}/quiz", json={"num_questions": 5})
    client.post(f"/documents/{doc}/key-points")
    assert calls and all(c["read_timeout"] == main.config.STUDY_READ_TIMEOUT for c in calls)


def quiz_with(client, monkeypatch, questions):
    doc = upload(client, make_pdf(PHYSICS_PAGES))
    monkeypatch.setattr(study_tools, "call_model", lambda prompt, **kw: json.dumps({"questions": questions}))
    return client.post(f"/documents/{doc}/quiz", json={"num_questions": 5, "difficulty": "easy"})


def test_correct_and_wrong_answers_shape(client, monkeypatch):
    r = quiz_with(client, monkeypatch, [{
        "question": "What is the unit of force?",
        "correct_answer": "The newton",
        "wrong_answers": ["The joule", "The watt", "The metre"],
        "explanation": "The text says the newton is the unit of force, named after Isaac Newton.",
    }])
    q = r.json()["questions"][0]
    assert sorted(q["options"]) == ["The joule", "The metre", "The newton", "The watt"]
    assert q["options"][q["answer"]] == "The newton"
    assert q["page"] == 2


def test_question_with_two_true_options_is_rejected(client, monkeypatch):
    r = quiz_with(client, monkeypatch, [{
        "question": "What does the text say about friction and force?",
        "correct_answer": "Friction is a force that opposes motion",
        # True according to the text, so the question would have two right answers.
        "wrong_answers": ["The newton is the unit of force, named after Isaac Newton",
                          "Friction makes objects weightless", "Friction only exists in space"],
        "explanation": "Friction is a force that opposes motion between two surfaces in contact.",
    }])
    assert r.status_code == 502


def test_empty_explanations_are_replaced_with_the_source_sentence(client, monkeypatch):
    r = quiz_with(client, monkeypatch, [{
        "question": "What is kinetic energy?",
        "correct_answer": "The energy an object has because of its motion",
        "wrong_answers": ["Energy stored in food", "The energy of light", "Heat lost by friction"],
        "explanation": "Correct answer, see text.",
    }])
    q = r.json()["questions"][0]
    assert q["explanation"].startswith('The text says: "Kinetic energy is the energy an object has')
    assert q["page"] == 3


def test_invented_formulas_and_definitions_with_familiar_words_are_dropped(client, monkeypatch):
    """Found with the real model: 'Friction = μN' (its letters all occur in the
    text) and a textbook definition of a term the PDF uses but never defines."""
    doc = upload(client, make_pdf(PHYSICS_PAGES))

    def model(prompt, **kwargs):
        return json.dumps({
            "topic": "Forces",
            "points": ["Friction is a force that opposes motion between two surfaces in contact."],
            "definitions": [
                {"term": "Friction", "definition": "a force that opposes motion between two surfaces in contact"},
                {"term": "force", "definition": "a push or pull that can change an object's shape"},
            ],
            "formulas": [
                {"formula": "F = m*a", "meaning": "Newton's second law"},  # written without spaces: still found
                {"formula": "Friction = μN", "meaning": "friction force"},
            ],
            "facts": [],
            "keywords": [],
        })

    monkeypatch.setattr(study_tools, "call_model", model)
    sections = client.post(f"/documents/{doc}/key-points").json()["sections"]
    chapter2 = next(s for s in sections if s["title"].startswith("Chapter 2"))
    assert [d["term"] for d in chapter2["definitions"]] == ["Friction"]
    assert [f["formula"] for f in chapter2["formulas"]] == ["F = m*a"]
    assert chapter2["formulas"][0]["page"] == 2
    assert all(f["formula"] != "Friction = μN" for s in sections for f in s["formulas"])


def test_repeated_topics_are_told_apart_by_pages(client, fake_model, monkeypatch):
    import config

    monkeypatch.setattr(config, "KEYPOINTS_SECTION_CHARS", 300)  # several sections from a short PDF
    pages = [p.split(".", 1)[1] for p in PHYSICS_PAGES]  # no chapter headings
    doc = upload(client, make_pdf(pages))
    titles = [s["title"] for s in client.post(f"/documents/{doc}/key-points").json()["sections"]]
    assert len(titles) > 1
    assert len(set(titles)) == len(titles), titles
    assert all("(page" in t for t in titles), titles


def test_one_page_documents_get_several_attempts(client, monkeypatch):
    """Found with the real model: a one-page note made one call, and when its
    only question was rejected the quiz failed."""
    doc = upload(client, make_pdf([PHYSICS_PAGES[1]]))
    s = "Friction is a force that opposes motion between two surfaces in contact."
    replies = iter([
        {"question": "Which statement is true?", "correct_answer": s,
         "wrong_answers": [s, "It removes mass", "It creates energy"], "explanation": s},  # rejected
        {"question": "What does friction oppose according to the text?", "correct_answer": "Motion between two surfaces",
         "wrong_answers": ["Gravity", "Light", "Sound"], "explanation": s},
    ])
    calls = []

    def model(prompt, **kwargs):
        calls.append(prompt)
        return json.dumps({"questions": [next(replies, {})]})

    monkeypatch.setattr(study_tools, "call_model", model)
    r = client.post(f"/documents/{doc}/quiz", json={"num_questions": 5, "difficulty": "easy"})
    assert r.status_code == 200
    assert len(r.json()["questions"]) == 1
    assert len(calls) == 4, "2 planned calls (3 questions each) plus 2 spares, all on the only passage"


def test_questions_whose_answer_the_passage_contradicts_are_dropped(client, monkeypatch):
    """Found with the real model: 'Which process do archaea use to convert light?
    Photosynthesis' from a page saying photosynthesis is NOT found in archaea.
    One extra call per batch answers the questions from the passage."""
    import config

    monkeypatch.setattr(config, "QUIZ_ANSWER_CHECK", True)
    doc = upload(client, make_pdf(PHYSICS_PAGES))
    s = "Friction is a force that opposes motion between two surfaces in contact."
    question = {"question": "What does friction oppose according to the text?", "correct_answer": "Motion between two surfaces",
                "wrong_answers": ["Gravity", "Light waves", "Sound waves"], "explanation": s}
    reader_picks = {"answer": "Motion between two surfaces"}
    checked = []

    def model(prompt, **kwargs):
        if prompt.startswith("Answer each quiz question"):
            checked.append(prompt)
            options = re.findall(r"^([A-D])\) (.*)$", prompt, re.M)
            return json.dumps({"answers": [next(letter for letter, text in options if text == reader_picks["answer"])]})
        return json.dumps({"questions": [question]})

    monkeypatch.setattr(study_tools, "call_model", model)
    ask = lambda: client.post(f"/documents/{doc}/quiz", json={"num_questions": 5, "difficulty": "easy"})

    r = ask()
    assert r.status_code == 200 and len(r.json()["questions"]) == 1
    assert checked, "every question is answered from the passage"
    assert all(p.count("Question 1:") == 1 for p in checked)

    reader_picks["answer"] = "Gravity"  # the passage leads to a different option
    r = ask()
    assert r.status_code == 502


def test_reference_lists_are_not_quizzed():
    assert study_tools._is_reference_list(
        'Smith J, et al. (2001). "Arsenic fuels photosynthesis". Science. doi:10.1126/x. PMID 123.'
    )
    assert not study_tools._is_reference_list("Friction converts kinetic energy into heat.[12]")


@pytest.mark.parametrize("reply, kept", [
    ("B", True),
    ("B) Motion", True),
    ("The correct option is B) Cyanobacteria.", True),  # real phi replies
    ("The correct answer is C) Type I (RCI", False),
    ("The answer is: D", False),
    ('{"questions": []}', True),  # unusable reply: the other checks stand
])
def test_answer_check_reads_the_ways_small_models_reply(monkeypatch, reply, kept):
    monkeypatch.setattr(study_tools, "call_model", lambda *a, **k: reply)
    question = {"question": "q", "options": ["a", "b", "c", "d"], "answer": 1}
    assert study_tools.answer_check(question, [{"text": "t", "page": 1}]) is kept


def test_key_points_skip_reference_lists_and_headings(client, monkeypatch):
    """Found with a real Wikipedia PDF: sections made of the reference list got
    titles and 'facts' from cited papers, and some facts were bare headings."""
    references = (
        'Smith J, et al. (1999). "Chaos theory in weather prediction". Physics Today. doi:10.1063/1.1. '
        "Retrieved 3 May 2020. Jones K (2004). \"Oscillations and chaos\". ISBN 978-0-00-000000-0."
    )
    doc = upload(client, make_pdf(PHYSICS_PAGES + [references]))
    prompts = []

    def model(prompt, **kwargs):
        prompts.append(prompt)
        return json.dumps({
            "topic": "Forces",
            "points": ["Friction is a force that opposes motion between two surfaces in contact."],
            "facts": ["Newton's first law of motion"],  # a heading, not a fact
            "definitions": [], "formulas": [], "keywords": [],
        })

    monkeypatch.setattr(study_tools, "call_model", model)
    body = client.post(f"/documents/{doc}/key-points").json()
    assert not any("Chaos theory" in p for p in prompts), "the reference list is not sent to the model"
    assert all(s["pages"]["end"] <= 3 for s in body["sections"])
    assert all(s["facts"] == [] for s in body["sections"])


@pytest.mark.parametrize("text, statement", [
    # Real model output: headings given as "facts" or "points" ...
    ("Newton's first law of motion", False),
    ("Energy transfer in antenna chlorophyll", False),
    ("Carbon fixation and export of stable products", False),
    ("Transfer of electrons in photochemical reactions", False),
    # ... and real statements, which must be kept.
    ("It is measured in joules (J).", True),
    ("Friction converts kinetic energy into heat.", True),
    ("Temperature affects the rate of photosynthesis", True),
    ("Newton published his three laws of motion in 1687.", True),
    ("Inertia resists changes in motion.", True),
])
def test_headings_are_not_taken_as_facts(text, statement):
    assert study_tools._is_statement(text) is statement


def test_one_answer_check_call_covers_a_whole_batch(client, monkeypatch):
    """Quota: the check costs one call per batch of questions, not one per question."""
    import config

    monkeypatch.setattr(config, "QUIZ_ANSWER_CHECK", True)
    monkeypatch.setattr(config, "QUIZ_QUESTIONS_PER_CALL", 5)
    doc = upload(client, study_guide_pdf(10))
    calls = {"write": 0, "check": 0}

    def model(prompt, **kwargs):
        if prompt.startswith("Answer each quiz question"):
            calls["check"] += 1
            # A careful reader: picks the option that isn't one of the absurd distractors.
            answers = []
            for block in prompt.split("\nQuestion ")[1:]:
                options = re.findall(r"^([A-D])\) (.*)$", block, re.M)
                absurd = ("Purple elephants", "Volcanic glass is made", "Bicycles were invented")
                answers.append(next(l for l, t in options if not t.startswith(absurd)))
            return json.dumps({"answers": answers})
        calls["write"] += 1
        return grounded_questions(prompt)

    monkeypatch.setattr(study_tools, "call_model", model)
    r = client.post(f"/documents/{doc}/quiz", json={"num_questions": 5, "difficulty": "easy"})
    assert r.status_code == 200
    assert len(r.json()["questions"]) == 5
    assert calls["check"] == calls["write"], "one check call per generation call"


def test_batch_answer_check_drops_only_the_contradicted_question(monkeypatch):
    questions = [{"question": f"q{i}", "options": ["a", "b", "c", "d"], "answer": 1} for i in range(3)]
    monkeypatch.setattr(study_tools, "call_model", lambda *a, **k: json.dumps({"answers": ["B", "D", "B) b"]}))
    assert study_tools.answer_check_batch(questions, [{"text": "t", "page": 1}]) == [True, False, True]
    monkeypatch.setattr(study_tools, "call_model", lambda *a, **k: "not json")
    assert study_tools.answer_check_batch(questions, [{"text": "t", "page": 1}]) == [True] * 3, "unusable reply: other checks stand"


def test_reworded_questions_with_the_same_answer_are_duplicates():
    """Found with Gemini: the same fact asked twice in different words."""
    def q(text, answer):
        return {"question": text, "options": [answer, "x y", "z w", "u v"], "answer": 0}

    first = q("How does an object's kinetic energy change if its speed is doubled?", "It becomes four times larger.")
    again = q("If an object's speed is doubled, what happens to its kinetic energy according to the formula?", "It becomes four times larger.")
    other = q("What is the efficiency of a filament bulb?", "About 5 percent")
    assert study_tools._is_duplicate(again, [first])
    assert not study_tools._is_duplicate(other, [q("What is the efficiency of an LED bulb?", "About 40 percent")])
    assert not study_tools._is_duplicate(q("What type of energy does a moving car have?", "Kinetic energy"),
                                         [q("What energy is calculated with KE = 0.5 * m * v^2?", "Kinetic energy")])
