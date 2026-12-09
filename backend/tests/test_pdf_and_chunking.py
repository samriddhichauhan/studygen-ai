"""Extraction and chunking: no model or database needed."""
import pytest

from chunking import chunk_pages, chunk_text, split_sentences
from pdf_factory import NEEDLES, make_pdf, study_guide_pdf
from pdf_processing import Page, PdfProcessingError, clean_text, extract_pdf


# ---- extraction ----
def test_every_page_is_extracted_with_its_page_number():
    doc = extract_pdf(study_guide_pdf(30))
    assert doc.page_count == 30
    assert [p.number for p in doc.pages] == list(range(1, 31))
    for number, needle in NEEDLES.items():
        assert needle.split(",")[0] in doc.pages[number - 1].text.replace("\n", " ")


def test_metadata_is_preserved():
    doc = extract_pdf(make_pdf(["Some text that is long enough to count."], title="My Notes", author="Sam"))
    assert doc.metadata["title"] == "My Notes"
    assert doc.metadata["author"] == "Sam"


def test_pages_without_text_are_reported():
    text = "This page has plenty of readable text on it."
    doc = extract_pdf(make_pdf([text, None, text, None]))
    assert doc.page_count == 4
    assert [p.number for p in doc.pages] == [1, 3]
    assert doc.pages_without_text == [2, 4]
    assert doc.likely_scanned  # half the pages are empty


def test_fully_blank_pdf_has_no_text():
    doc = extract_pdf(make_pdf([None, None, None]))
    assert not doc.has_text
    assert doc.likely_scanned
    assert doc.pages_without_text == [1, 2, 3]


def test_corrupt_pdf_raises_clear_error():
    with pytest.raises(PdfProcessingError):
        extract_pdf(b"%PDF-1.4\nthis is not really a pdf")


def test_clean_text_joins_hyphenated_words_and_spaces():
    assert clean_text("photo-\nsynthesis   is\n\n\n\nfun") == "photosynthesis is\n\nfun"


# ---- chunking ----
LONG_TEXT = " ".join(f"Sentence number {i} talks about topic {i % 7} in some detail." for i in range(60))


def test_chunks_respect_the_size_limit():
    for chunk in chunk_text(LONG_TEXT, size=300, overlap=60):
        assert len(chunk) <= 300


def test_consecutive_chunks_overlap():
    chunks = chunk_text(LONG_TEXT, size=300, overlap=60)
    assert len(chunks) > 3
    for previous, current in zip(chunks, chunks[1:]):
        last_sentence = split_sentences(previous)[-1]
        assert last_sentence in current, "the next chunk should repeat the end of the previous one"


def test_no_text_is_lost():
    chunks = chunk_text(LONG_TEXT, size=300, overlap=60)
    joined = " ".join(chunks)
    for sentence in split_sentences(LONG_TEXT):
        assert sentence in joined


def test_very_long_sentence_is_split_at_word_boundaries():
    sentence = "word " * 400
    chunks = chunk_text(sentence, size=200, overlap=0)
    assert len(chunks) > 1
    assert all(len(c) <= 200 for c in chunks)
    assert all(c.split() == ["word"] * len(c.split()) for c in chunks)


def test_chunks_keep_page_numbers_and_never_cross_pages():
    pages = [Page(1, "Alpha fact. " * 50), Page(2, "Beta fact. " * 50), Page(5, "Gamma fact. " * 50)]
    chunks = chunk_pages(pages, size=200, overlap=40)
    assert {c.page for c in chunks} == {1, 2, 5}
    for c in chunks:
        word = {1: "Alpha", 2: "Beta", 5: "Gamma"}[c.page]
        assert set(c.text.replace(".", "").split()) == {word, "fact"}
    assert [c.index for c in chunks] == list(range(len(chunks)))


# ---------------------------------------------------------------------------
# Section headings
# ---------------------------------------------------------------------------

from chunking import is_heading  # noqa: E402  (grouped with the heading tests)


@pytest.mark.parametrize("line, heading", [
    ("Chapter 3: Newton's Laws", True),
    ("UNIT 2 Cells and Tissues", True),
    ("2.4 Friction and Drag", True),
    ("KINEMATICS", True),
    ("1. Measure the mass of the trolley", False),   # a list step
    ("Speed tells us how fast an object moves.", False),
    ("12  34  56  78", False),                         # a table row
    ("F = m x a", False),                              # a formula
    ("Chapter one describes motion in detail", False),
])
def test_headings_are_recognised_strictly(line, heading):
    assert is_heading(line) is heading


def test_chunks_carry_their_section_heading_across_pages():
    pages = [Page(1, "Chapter 1: Motion\nSpeed is distance over time.\n2.1 Velocity\nVelocity has a direction."),
             Page(2, "It changes whenever the object turns.")]
    chunks = chunk_pages(pages)
    assert [(c.page, c.section) for c in chunks] == [
        (1, "Chapter 1: Motion"), (1, "2.1 Velocity"), (2, "2.1 Velocity")]
    # No text is lost, and the heading is searched with the text under it.
    joined = " ".join(c.text for c in chunks)
    for word in ("Motion", "Speed", "Velocity", "direction", "turns"):
        assert word in joined
    assert chunks[2].search_text.startswith("2.1 Velocity\n")


def test_a_section_is_found_by_its_heading():
    import rag

    pages = [
        "Chapter 1: Photosynthesis\nPlants turn light into chemical energy in their leaves.",
        "Chapter 2: Respiration\nCells release energy from glucose.",
        "Chapter 3: Osmosis\nWater moves across a membrane from a dilute to a concentrated solution.",
        "It stops when both sides are equally concentrated.",
    ]
    info, _ = rag.ingest_pdf(make_pdf(pages), "biology.pdf")
    hits = rag.retrieve(info["document_id"], "What does the osmosis chapter say about when it stops?")
    assert hits and hits[0]["page"] in (3, 4)
    assert any(h["page"] == 4 and h["section"] == "Chapter 3: Osmosis" for h in hits)
