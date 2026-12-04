"""End-to-end with the real local model. Skipped when Ollama is not running.

These check grounding: the facts are invented, so the model can only get
them right by reading the retrieved pages.
"""
import pytest

import rag
from pdf_factory import QUESTIONS

pytestmark = pytest.mark.ollama


@pytest.mark.parametrize("position", ["beginning", "middle", "end"])
def test_real_model_answers_from_the_document(study_guide_id, position):
    question, page, expected = QUESTIONS[position]
    result = rag.answer_question(study_guide_id, question)
    print(f"\n[{position}] Q: {question}\nA: {result['answer']}\npages: {result['pages']}")
    assert page in result["pages"]
    assert expected in result["answer"], f"answer should contain {expected!r}"
