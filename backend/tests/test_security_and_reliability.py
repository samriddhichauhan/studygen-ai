"""Ownership between learners, document expiry, duplicate uploads, unreadable
PDFs, database migrations and HTTP hardening. No Gemini requests are made."""
import io
import sqlite3
import time

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader, PdfWriter

import config
import embeddings
import main
import rag
import study_db
import vector_store
from pdf_factory import COOKING_PAGES, make_pdf, study_guide_pdf

ALICE = {"X-StudyGen-Learner": "alice-0000000000000001"}
BOB = {"X-StudyGen-Learner": "bob-00000000000000000002"}


@pytest.fixture(scope="module")
def client():
    with TestClient(main.app) as c:
        yield c


def upload(client, data=None, headers=None, name="guide.pdf"):
    data = data or study_guide_pdf(4, needles={})
    return client.post("/upload-pdf?summarize=false", files={"file": (name, data, "application/pdf")},
                       headers=headers or {})


def encrypted_pdf(user_password: str) -> bytes:
    writer = PdfWriter()
    for page in PdfReader(io.BytesIO(make_pdf(COOKING_PAGES[:2]))).pages:
        writer.add_page(page)
    writer.encrypt(user_password=user_password, owner_password="owner-secret", algorithm="AES-128")
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


# ---------------------------------------------------------------------------
# Learners cannot see or change each other's data
# ---------------------------------------------------------------------------
def test_another_learner_cannot_use_a_document(client):
    doc = upload(client, headers=ALICE).json()["document_id"]
    study_db.replace_flashcards(doc, [{"topic": "Rocks", "front": "What is basalt?", "back": "A volcanic rock.", "page": 1}])
    card = client.get(f"/documents/{doc}/flashcards", headers=ALICE).json()["cards"][0]
    client.post("/progress/sessions", headers=ALICE, json={"document_id": doc, "mode": "quiz", "attempts": [
        {"question": "Q", "topic": "Rocks", "correct": True}]})

    # Every document endpoint answers Bob as if the document did not exist.
    for method, path, body in [
        ("get", f"/documents/{doc}", None),
        ("post", f"/documents/{doc}/summary", None),
        ("post", f"/documents/{doc}/quiz", {}),
        ("post", f"/documents/{doc}/key-points", None),
        ("get", f"/documents/{doc}/flashcards", None),
        ("post", f"/documents/{doc}/flashcards", {"count": 10}),
        ("post", f"/documents/{doc}/explain", {"text": "basalt rock"}),
        ("post", f"/documents/{doc}/practice", {"count": 3}),
        ("post", "/ask", {"document_id": doc, "question": "What is basalt?"}),
        ("post", "/progress/sessions", {"document_id": doc, "mode": "quiz", "attempts": [{"question": "Q", "correct": True}]}),
        ("get", f"/progress?document_id={doc}", None),
        ("delete", f"/documents/{doc}", None),
    ]:
        r = getattr(client, method)(path, headers=BOB, **({"json": body} if body is not None else {}))
        assert r.status_code == 404, (method, path, r.status_code)

    # Bob cannot change Alice's cards by guessing their ids, and sees none of her data.
    assert client.patch(f"/flashcards/{card['id']}", headers=BOB, json={"bookmarked": True}).status_code == 404
    assert client.post(f"/flashcards/{card['id']}/review", headers=BOB, json={"result": "known"}).status_code == 404
    assert client.get("/flashcards", headers=BOB).json()["cards"] == []
    bob = client.get("/progress", headers=BOB).json()
    assert bob["overall"]["questions_attempted"] == 0 and bob["by_document"] == []

    # Alice still has everything.
    assert client.patch(f"/flashcards/{card['id']}", headers=ALICE, json={"bookmarked": True}).json()["bookmarked"]
    assert client.get("/progress", headers=ALICE).json()["overall"]["questions_attempted"] >= 1
    assert client.delete(f"/documents/{doc}", headers=ALICE).status_code == 200


def test_learner_id_is_validated(client):
    for bad in ("short", "x" * 65, "has spaces in it!!", "../../etc/passwd-0000"):
        assert client.get("/progress", headers={"X-StudyGen-Learner": bad}).status_code == 400


def test_data_from_before_learner_ids_goes_to_the_first_learner(client):
    doc = vector_store.new_document_id()
    study_db.upsert_document(doc, "old.pdf", 3)  # recorded without an owner
    study_db.record_session(doc, "practice", "easy", [{"question": "Q", "topic": "T", "qtype": "mcq", "correct": True}])
    carol = {"X-StudyGen-Learner": "carol-000000000000000003"}
    assert any(d["document_id"] == doc for d in client.get("/progress", headers=carol).json()["by_document"])
    assert study_db.owner_of(doc) == carol["X-StudyGen-Learner"]
    assert client.get(f"/progress?document_id={doc}", headers=BOB).status_code == 404


# ---------------------------------------------------------------------------
# Expiry
# ---------------------------------------------------------------------------
def _age(doc: str, hours: float) -> None:
    collection = vector_store._get_client().get_collection(f"doc_{doc}")
    meta = {k: v for k, v in (collection.metadata or {}).items() if k != "hnsw:space"}
    meta["created_at"] = time.time() - hours * 3600
    collection.modify(metadata=meta)


def test_an_expired_document_is_gone_even_before_the_cleanup_runs(client, monkeypatch):
    doc = upload(client, headers=ALICE).json()["document_id"]
    rag._keyword_index(doc)  # cached
    monkeypatch.setattr(config, "DOCUMENT_TTL_HOURS", 24)
    _age(doc, 23)
    assert client.get(f"/documents/{doc}", headers=ALICE).status_code == 200
    _age(doc, 25)
    r = client.post("/ask", headers=ALICE, json={"document_id": doc, "question": "What is erosion?"})
    assert r.status_code == 404
    assert doc not in rag._index_cache  # caches are cleared too
    assert f"doc_{doc}" not in [c if isinstance(c, str) else c.name for c in vector_store._get_client().list_collections()]


def test_the_cleanup_removes_expired_documents_and_their_caches(client, monkeypatch):
    old = upload(client, headers=ALICE).json()["document_id"]
    new = upload(client, make_pdf(COOKING_PAGES), headers=ALICE).json()["document_id"]
    rag._summary_cache[old] = "cached"
    monkeypatch.setattr(config, "DOCUMENT_TTL_HOURS", 24)
    _age(old, 30)
    assert vector_store.delete_expired(24) == 1
    assert old not in rag._summary_cache
    assert client.get(f"/documents/{new}", headers=ALICE).status_code == 200
    assert client.get(f"/documents/{old}", headers=ALICE).status_code == 404


def test_documents_report_when_they_expire(client, monkeypatch):
    doc = upload(client, headers=ALICE).json()["document_id"]
    monkeypatch.setattr(config, "DOCUMENT_TTL_HOURS", 24)
    expires = client.get(f"/documents/{doc}", headers=ALICE).json()["expires_at"]
    assert abs(expires - (time.time() + 24 * 3600)) < 120


# ---------------------------------------------------------------------------
# Duplicate uploads
# ---------------------------------------------------------------------------
def test_the_same_pdf_uploaded_again_reuses_its_index(client, monkeypatch):
    monkeypatch.setattr(config, "DEDUPLICATE_UPLOADS", True)
    monkeypatch.setattr(config, "DOCUMENT_TTL_HOURS", 24)
    data = study_guide_pdf(5, needles={})
    first = upload(client, data, headers=ALICE).json()
    _age(first["document_id"], 20)

    calls = []
    real = embeddings.embed_texts
    monkeypatch.setattr(embeddings, "embed_texts", lambda texts: calls.append(len(texts)) or real(texts))
    again = upload(client, data, headers=ALICE, name="renamed.pdf").json()
    assert again["document_id"] == first["document_id"] and again["duplicate"] is True
    assert calls == []  # nothing was embedded again
    assert again["filename"] == "renamed.pdf"
    for key in ("page_count", "pages_with_text", "chunk_count", "pages_without_text", "metadata", "text_truncated"):
        assert again[key] == first[key], key
    assert " ".join(again["extracted_text"].split())[:200] == " ".join(first["extracted_text"].split())[:200]
    # ...and its 24 hours start again.
    expires = client.get(f"/documents/{first['document_id']}", headers=ALICE).json()["expires_at"]
    assert expires > time.time() + 23 * 3600

    # Another learner's identical upload is processed separately (no cross-learner sharing).
    other = upload(client, data, headers=BOB).json()
    assert other["document_id"] != first["document_id"] and other["duplicate"] is False


# ---------------------------------------------------------------------------
# Unreadable and unsupported files
# ---------------------------------------------------------------------------
def test_an_encrypted_pdf_that_needs_no_password_is_read(client):
    r = upload(client, encrypted_pdf(""), headers=ALICE)
    assert r.status_code == 200, r.text
    assert r.json()["pages_with_text"] == 2


def test_a_password_protected_pdf_is_explained(client):
    r = upload(client, encrypted_pdf("open-sesame"), headers=ALICE)
    assert r.status_code == 400
    assert "password-protected" in r.json()["detail"]


@pytest.mark.parametrize("data", [
    b"%PDF-1.7\n" + b"\x00garbage" * 200,             # signature but no PDF structure
    make_pdf(COOKING_PAGES)[:400],                    # truncated download
])
def test_damaged_pdfs_are_rejected_clearly(client, data):
    r = upload(client, data, headers=ALICE)
    assert r.status_code == 400
    assert "could not be read" in r.json()["detail"]


@pytest.mark.parametrize("data, name", [
    (b"MZ\x90\x00 this is a Windows program", "notes.pdf"),        # wrong content, right extension
    (b"<html><script>alert(1)</script></html>", "notes.pdf"),
    (make_pdf(COOKING_PAGES), "notes.exe"),                        # right content, wrong extension
])
def test_files_that_are_not_pdfs_are_refused(client, data, name):
    assert upload(client, data, headers=ALICE, name=name).status_code == 400


def test_filenames_are_never_paths(client):
    r = upload(client, make_pdf(COOKING_PAGES), headers=ALICE, name="../../etc/passwd/../../evil.pdf")
    assert r.status_code == 200 and r.json()["filename"] == "evil.pdf"


def test_oversized_requests_are_refused(client, monkeypatch):
    monkeypatch.setattr(config, "MAX_UPLOAD_MB", 0)  # every file is too large
    assert upload(client, make_pdf(COOKING_PAGES), headers=ALICE).status_code == 413
    r = client.post("/ask", json={"question": "Q", "context": "x" * 50001})
    assert r.status_code == 422


# ---------------------------------------------------------------------------
# HTTP hardening
# ---------------------------------------------------------------------------
def test_security_headers_and_cors(client):
    r = client.get("/progress", headers=ALICE)
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Frame-Options"] == "DENY"
    pre = client.options("/progress", headers={
        "Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "x-studygen-learner",
    })
    assert pre.status_code == 200
    assert "x-studygen-learner" in pre.headers["access-control-allow-headers"].lower()
    assert "access-control-allow-credentials" not in pre.headers
    evil = client.options("/progress", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"})
    assert evil.headers.get("access-control-allow-origin") is None


def test_internal_errors_do_not_leak_details(client, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("secret path C:/server/internal")

    monkeypatch.setattr(rag, "ingest_pdf", boom)
    r = upload(client, make_pdf(COOKING_PAGES), headers=ALICE)
    assert r.status_code == 500 and "secret" not in r.text and "C:/" not in r.text


# ---------------------------------------------------------------------------
# Database migrations
# ---------------------------------------------------------------------------
def test_a_version_1_database_is_upgraded_without_losing_data(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.executescript(study_db._SCHEMA)  # the version-1 schema
    conn.execute("INSERT INTO documents (id, name, page_count, updated_at) VALUES ('a' || hex(randomblob(15)), 'old.pdf', 3, 1)")
    conn.execute("INSERT INTO study_sessions (document_id, mode, difficulty, total, correct, created_at) VALUES ('x', 'quiz', 'easy', 4, 3, 1)")
    conn.execute("PRAGMA user_version = 1")
    conn.commit()
    conn.close()

    monkeypatch.setattr(config, "STUDY_DB_PATH", path)
    monkeypatch.setattr(study_db, "_initialised_path", None)
    assert study_db.schema_version() == study_db.SCHEMA_VERSION == 2
    with sqlite3.connect(path) as db:
        columns = {r[1] for r in db.execute("PRAGMA table_info(documents)")}
        assert {"owner", "content_hash"} <= columns
        assert db.execute("SELECT name FROM documents").fetchone()[0] == "old.pdf"
        assert db.execute("SELECT correct FROM study_sessions").fetchone()[0] == 3
    # Opening it again changes nothing.
    monkeypatch.setattr(study_db, "_initialised_path", None)
    assert study_db.schema_version() == 2
