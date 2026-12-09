"""Checks applied to chat answers, keyword stemming, and summary coverage."""
import rag
from keyword_search import BM25, stem, tokenize

HITS = [
    {"text": "The mantle is about 2,900 kilometres thick and made of hot rock.", "page": 3, "score": 0.8, "chunk_index": 2},
    {"text": "Plate tectonics moves continents a few centimetres a year.", "page": 5, "score": 0.6, "chunk_index": 4},
]


def test_a_wrong_citation_is_moved_to_the_page_that_supports_it():
    answer, pages = rag.verify_citations("The mantle is about 2,900 kilometres thick (page 5).", HITS)
    assert answer == "The mantle is about 2,900 kilometres thick (page 3)." and pages == [3]


def test_a_citation_to_a_page_that_was_not_retrieved_is_corrected():
    answer, pages = rag.verify_citations("- Continents move a few centimetres a year (page 9).", HITS)
    assert answer == "- Continents move a few centimetres a year (page 5)." and pages == [5]


def test_a_citation_nothing_supports_is_removed():
    answer, pages = rag.verify_citations("Volcanoes erupt lava regularly (page 3).", HITS)
    assert answer == "Volcanoes erupt lava regularly." and pages == []


def test_sentences_with_invented_numbers_are_dropped():
    answer, pages = rag.verify_citations(
        "The mantle is about 3,500 kilometres thick (page 3). Continents move a few centimetres a year (page 5).", HITS)
    assert answer == "Continents move a few centimetres a year (page 5)." and pages == [5]


def test_an_answer_made_only_of_invented_numbers_is_not_given(monkeypatch):
    monkeypatch.setattr(rag, "retrieve_for_chat", lambda *a: HITS)
    monkeypatch.setattr(rag, "call_model", lambda prompt, **k: "The mantle is 3,500 kilometres thick (page 3).")
    result = rag.answer_question("a" * 32, "How thick is the mantle?")
    assert result["answer"] == rag.NOT_FOUND_ANSWER and result["pages"] == []


def test_numbers_from_the_question_or_written_as_words_are_allowed():
    hits = [{"text": "Earth has two main types of crust.", "page": 2, "score": 0.9, "chunk_index": 0}]
    assert rag.verify_citations("Earth has 2 main types of crust (page 2).", hits)[1] == [2]
    assert rag.verify_citations("In 1912 the theory was proposed.", hits, "What happened in 1912?")[0]


def test_answers_cite_their_pages_first(monkeypatch):
    monkeypatch.setattr(rag, "retrieve_for_chat", lambda *a: HITS)
    monkeypatch.setattr(rag, "call_model", lambda prompt, **k: "Continents move a few centimetres a year (page 5).")
    result = rag.answer_question("a" * 32, "How fast do continents move?")
    assert result["pages"] == [5] and result["sources"][0]["page"] == 5


def test_page_ranges_and_lists_are_understood():
    assert rag._cited_pages("as shown (pages 3-5) and (page 9) and (pages 2, 7)") == [3, 4, 5, 9, 2, 7]


def test_plural_forms_match_in_keyword_search():
    assert stem("laws") == "law" and stem("properties") == "property" and stem("boxes") == "box"
    assert stem("process") == "process" and stem("gas") == "gas" and stem("kestrel-7") == "kestrel-7"
    bm25 = BM25(["Newton's three laws of motion", "Cooking pasta in salted water"])
    scores = bm25.scores("What is Newton's first law?")
    assert scores[0] > 0 and scores[1] == 0
    assert "property" in tokenize("Physical properties of minerals")


def test_the_summary_draws_from_every_part_of_each_section():
    rows = [{"text": f"Topic {i} sentence about subject {i}.", "page": i + 1, "chunk_index": i,
             "embedding": [1.0, 0.0] if i < 18 else [0.0, 1.0]} for i in range(20)]
    text = rag._representative_text(rows, budget=200)
    # Picking only chunks near the overall average took the first five; the
    # chosen chunks must reach the end of the section, where the topic changes.
    chosen = [int(t.split()[1]) for t in text.split("\n")]
    assert chosen[0] <= 3 and chosen[-1] >= 15
