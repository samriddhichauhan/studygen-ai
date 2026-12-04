"""Retrieval with the real embedding model and a real (temporary) ChromaDB."""
import time

import pytest

import rag
import vector_store
from pdf_factory import NEEDLES, QUESTIONS, study_guide_pdf


@pytest.mark.parametrize("position", ["beginning", "middle", "end"])
def test_top_result_is_the_page_with_the_answer(study_guide_id, position):
    question, page, expected = QUESTIONS[position]
    hits = rag.retrieve(study_guide_id, question)
    assert hits, "something relevant should be retrieved"
    top = hits[0]
    assert top["page"] == page, f"expected page {page}, got {[h['page'] for h in hits]}"
    assert expected in top["text"]


@pytest.mark.parametrize("position", ["beginning", "middle", "end"])
def test_answer_sentence_reaches_the_prompt(study_guide_id, position):
    question, page, _ = QUESTIONS[position]
    prompt = rag.build_prompt(question, rag.retrieve(study_guide_id, question))
    assert f"[Page {page}]" in prompt
    assert NEEDLES[page].split(",")[0] in prompt
    assert question in prompt


def test_exact_names_are_found_by_hybrid_search(study_guide_id):
    # Generic earthquake paragraphs appear on several pages; only page 15
    # mentions Kestrel-7. Pure semantic search ranked page 2 first here.
    hits = rag.retrieve(study_guide_id, "Tell me about Kestrel-7")
    assert hits[0]["page"] == 15


def test_bm25_prefers_rare_exact_terms():
    from keyword_search import BM25, tokenize

    assert "kestrel-7" in tokenize("Station Kestrel-7 recorded 5.8") and "5.8" in tokenize("magnitude 5.8")
    index = BM25(["earthquakes and magnitude in general", "station kestrel-7 recorded magnitude 5.8"])
    general, specific = index.scores("What magnitude did Kestrel-7 record?")
    assert specific > general


def test_document_is_fully_indexed(study_guide_id):
    info = vector_store.document_info(study_guide_id)
    assert info["page_count"] == 30
    assert info["chunk_count"] >= 30
    pages = {c["page"] for c in vector_store.all_chunks(study_guide_id)}
    assert pages == set(range(1, 31))


def test_unrelated_question_retrieves_nothing(study_guide_id):
    assert rag.retrieve(study_guide_id, "Who won the football World Cup final?") == []


def test_unrelated_question_is_not_sent_to_the_model(study_guide_id, monkeypatch):
    def fail(prompt, **kwargs):
        raise AssertionError("the model must not be called without relevant context")

    monkeypatch.setattr(rag, "call_ollama", fail)
    result = rag.answer_question(study_guide_id, "What is the best pizza topping?")
    assert result == {"answer": rag.NOT_FOUND_ANSWER, "sources": [], "pages": []}


def test_context_budget_is_respected(study_guide_id):
    hits = rag.retrieve(study_guide_id, "glaciers ice valleys", k=20)
    assert sum(len(h["text"]) for h in hits) <= rag.config.MAX_CONTEXT_CHARS + 1000


# ---- isolation ----
def test_documents_are_isolated(study_guide_id, cooking_id):
    # The cooking fact is not in the study guide, and vice versa.
    for hit in vector_store.query(study_guide_id, rag.embeddings.embed_query("saffron risotto"), 50):
        assert "saffron" not in hit["text"].lower()
    for hit in vector_store.query(cooking_id, rag.embeddings.embed_query("Halvard Glacier"), 50):
        assert "halvard" not in hit["text"].lower()

    # Each document still finds its own content.
    assert "7 grams" in rag.retrieve(cooking_id, "How much saffron is in the risotto?")[0]["text"]
    assert "412" in rag.retrieve(study_guide_id, "How far did the Halvard Glacier retreat?")[0]["text"]


def test_unknown_and_malformed_ids_are_rejected():
    with pytest.raises(vector_store.DocumentNotFound):
        rag.retrieve("0" * 32, "anything")
    for bad in ["", "../etc", "doc_x", "A" * 32, "1234"]:
        with pytest.raises(vector_store.DocumentNotFound):
            rag.retrieve(bad, "anything")


def test_deleted_document_cannot_be_queried():
    info, _ = rag.ingest_pdf(study_guide_pdf(3, needles={}), "tmp.pdf")
    assert vector_store.delete_document(info["document_id"])
    with pytest.raises(vector_store.DocumentNotFound):
        rag.retrieve(info["document_id"], "glaciers")


# ---- large documents ----
@pytest.mark.slow
def test_large_document_finds_a_fact_deep_inside():
    needle = {
        250: "The Tarsk aquifer beneath the Orla basin holds an estimated 9.4 cubic kilometres of groundwater."
    }
    started = time.perf_counter()
    info, _ = rag.ingest_pdf(study_guide_pdf(300, needles=needle), "big.pdf")
    elapsed = time.perf_counter() - started
    try:
        assert info["page_count"] == 300
        assert info["chunk_count"] >= 300
        hits = rag.retrieve(info["document_id"], "How much groundwater does the Tarsk aquifer hold?")
        assert hits[0]["page"] == 250
        assert "9.4" in hits[0]["text"]
        print(f"\n300-page PDF: {info['chunk_count']} chunks indexed in {elapsed:.1f}s")
    finally:
        vector_store.delete_document(info["document_id"])
