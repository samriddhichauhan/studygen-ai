"""Persistent study data: flashcards, reviews, practice and quiz results, activity.

SQLite (Python's built-in sqlite3), one file at config.STUDY_DB_PATH. The
vector store keeps documents for DOCUMENT_TTL_HOURS; this keeps the student's
progress after a document expires, so the `documents` table remembers each
document's name. Deleting a document deletes its study data too.

StudyGen has no accounts. Each browser sends a random learner id (see
main.learner_id); a document belongs to the learner who uploaded it, and every
list, progress report and flashcard change is limited to that learner's
documents. Requests without a learner id use the owner "local" (single-user
installs and older clients).
"""
import json
import sqlite3
import threading
import time
from collections import defaultdict
from contextlib import contextmanager

import config

SCHEMA_VERSION = 2

_SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    page_count  INTEGER NOT NULL DEFAULT 0,
    updated_at  REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS flashcards (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id      TEXT NOT NULL,
    topic            TEXT NOT NULL,
    front            TEXT NOT NULL,
    back             TEXT NOT NULL,
    page             INTEGER,
    bookmarked       INTEGER NOT NULL DEFAULT 0,
    review_count     INTEGER NOT NULL DEFAULT 0,
    last_result      TEXT CHECK (last_result IN ('known', 'learning')),
    last_reviewed_at REAL,
    created_at       REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS flashcards_document ON flashcards (document_id);
CREATE TABLE IF NOT EXISTS flashcard_reviews (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    card_id     INTEGER NOT NULL,
    document_id TEXT NOT NULL,
    topic       TEXT NOT NULL,
    result      TEXT NOT NULL CHECK (result IN ('known', 'learning')),
    created_at  REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS reviews_document ON flashcard_reviews (document_id);
CREATE TABLE IF NOT EXISTS study_sessions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id TEXT NOT NULL,
    mode        TEXT NOT NULL CHECK (mode IN ('quiz', 'practice')),
    difficulty  TEXT NOT NULL,
    total       INTEGER NOT NULL,
    correct     INTEGER NOT NULL,
    created_at  REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS sessions_document ON study_sessions (document_id);
CREATE TABLE IF NOT EXISTS question_attempts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id  INTEGER NOT NULL REFERENCES study_sessions (id) ON DELETE CASCADE,
    document_id TEXT NOT NULL,
    topic       TEXT NOT NULL,
    qtype       TEXT NOT NULL CHECK (qtype IN ('mcq', 'true_false', 'short')),
    question    TEXT NOT NULL,
    correct     INTEGER NOT NULL,
    page        INTEGER,
    created_at  REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS attempts_document ON question_attempts (document_id);
CREATE TABLE IF NOT EXISTS activity (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id TEXT NOT NULL,
    kind        TEXT NOT NULL,
    detail      TEXT NOT NULL DEFAULT '{}',
    created_at  REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS activity_document ON activity (document_id);
"""

# Schema changes after version 1, applied in order to existing databases.
# Each entry upgrades the database to that version (index + 2).
_MIGRATIONS = [
    # 2: document owner (learner id) and content hash (duplicate uploads)
    """
    ALTER TABLE documents ADD COLUMN owner TEXT;
    ALTER TABLE documents ADD COLUMN content_hash TEXT;
    CREATE INDEX IF NOT EXISTS documents_owner ON documents (owner);
    CREATE INDEX IF NOT EXISTS documents_hash ON documents (owner, content_hash);
    CREATE INDEX IF NOT EXISTS flashcards_bookmarked ON flashcards (bookmarked);
    CREATE INDEX IF NOT EXISTS attempts_created ON question_attempts (created_at);
    CREATE INDEX IF NOT EXISTS reviews_created ON flashcard_reviews (created_at);
    """,
]

# A topic is "weak" below this accuracy, once it has enough answers to judge.
WEAK_ACCURACY = 0.7
WEAK_MIN_ATTEMPTS = 2
# A topic is judged on its latest answers, so one that has since been
# mastered stops being reported as weak.
RECENT_ATTEMPTS = 8

_init_lock = threading.Lock()
_initialised_path = None


class NotFound(Exception):
    pass


def _connect() -> sqlite3.Connection:
    global _initialised_path
    path = config.STUDY_DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    if _initialised_path != path:
        with _init_lock:
            if _initialised_path != path:
                _migrate(conn)
                _initialised_path = path
    return conn


def _migrate(conn: sqlite3.Connection) -> None:
    """Create the tables, then apply the migrations this database hasn't had."""
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    conn.executescript(_SCHEMA)  # IF NOT EXISTS: creates version-1 tables only when missing
    if version == 0:
        version = 1
    for target, script in enumerate(_MIGRATIONS, start=2):
        if version < target:
            conn.executescript(f"BEGIN; {script} PRAGMA user_version = {target}; COMMIT;")
            version = target
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    conn.commit()


def schema_version() -> int:
    with _db() as db:
        return db.execute("PRAGMA user_version").fetchone()[0]


LOCAL_OWNER = "local"


def _owned(owner: str | None) -> tuple[str, list]:
    """SQL condition limiting document_id to the owner's documents ("" = no limit)."""
    if owner is None:
        return "", []
    return "document_id IN (SELECT id FROM documents WHERE owner = ?)", [owner]


@contextmanager
def _db():
    conn = _connect()
    try:
        with conn:  # commits, or rolls back on error
            yield conn
    finally:
        conn.close()


def _now() -> float:
    return time.time()


# ---------------------------------------------------------------------------
# Documents
# ---------------------------------------------------------------------------
def upsert_document(document_id: str, name: str, page_count: int = 0, owner: str | None = None,
                    content_hash: str | None = None) -> None:
    """Add or update a document. An existing owner is never changed."""
    with _db() as db:
        db.execute(
            """INSERT INTO documents (id, name, page_count, updated_at, owner, content_hash) VALUES (?, ?, ?, ?, ?, ?)
               ON CONFLICT (id) DO UPDATE SET name = excluded.name,
               page_count = MAX(documents.page_count, excluded.page_count), updated_at = excluded.updated_at,
               owner = COALESCE(documents.owner, excluded.owner),
               content_hash = COALESCE(excluded.content_hash, documents.content_hash)""",
            (document_id, name[:255] or "document.pdf", int(page_count or 0), _now(), owner, content_hash),
        )


def owner_of(document_id: str) -> str | None:
    """The document's owner; None if unknown or from before owners were recorded."""
    with _db() as db:
        row = db.execute("SELECT owner FROM documents WHERE id = ?", (document_id,)).fetchone()
    return row["owner"] if row else None


def claim_unowned(owner: str) -> int:
    """Give documents recorded before learner ids existed (owner NULL) to this learner.
    Only single-user databases have such documents, so the first learner is their user."""
    with _db() as db:
        return db.execute("UPDATE documents SET owner = ? WHERE owner IS NULL", (owner,)).rowcount


def find_by_hash(owner: str, content_hash: str) -> list[str]:
    """This learner's documents with the same file content, newest first."""
    with _db() as db:
        return [r["id"] for r in db.execute(
            "SELECT id FROM documents WHERE owner = ? AND content_hash = ? ORDER BY updated_at DESC",
            (owner, content_hash))]


def document_names(owner: str | None = None) -> dict[str, str]:
    query, args = "SELECT id, name FROM documents", []
    if owner is not None:
        query += " WHERE owner = ?"
        args.append(owner)
    with _db() as db:
        return {r["id"]: r["name"] for r in db.execute(query, args)}


def has_document(document_id: str) -> bool:
    with _db() as db:
        return db.execute("SELECT 1 FROM documents WHERE id = ?", (document_id,)).fetchone() is not None


def delete_document(document_id: str) -> None:
    """Removes the document's flashcards, results and activity."""
    with _db() as db:
        for table in ("question_attempts", "study_sessions", "flashcard_reviews", "flashcards", "activity", "documents"):
            column = "id" if table == "documents" else "document_id"
            db.execute(f"DELETE FROM {table} WHERE {column} = ?", (document_id,))


def log_activity(document_id: str, kind: str, detail: dict | None = None) -> None:
    with _db() as db:
        db.execute(
            "INSERT INTO activity (document_id, kind, detail, created_at) VALUES (?, ?, ?, ?)",
            (document_id, kind, json.dumps(detail or {}), _now()),
        )


# ---------------------------------------------------------------------------
# Flashcards
# ---------------------------------------------------------------------------
def _card(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "document_id": row["document_id"],
        "topic": row["topic"],
        "front": row["front"],
        "back": row["back"],
        "page": row["page"],
        "bookmarked": bool(row["bookmarked"]),
        "review_count": row["review_count"],
        "last_result": row["last_result"],
        "last_reviewed_at": row["last_reviewed_at"],
        "created_at": row["created_at"],
    }


def replace_flashcards(document_id: str, cards: list[dict]) -> list[dict]:
    """Stores a new deck. Bookmarked cards from earlier decks are kept (the
    student saved them); other old cards are replaced."""
    now = _now()
    with _db() as db:
        db.execute("DELETE FROM flashcards WHERE document_id = ? AND bookmarked = 0", (document_id,))
        kept = {r["front"].lower() for r in db.execute("SELECT front FROM flashcards WHERE document_id = ?", (document_id,))}
        for card in cards:
            if card["front"].lower() in kept:
                continue
            db.execute(
                "INSERT INTO flashcards (document_id, topic, front, back, page, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (document_id, card["topic"], card["front"], card["back"], card.get("page"), now),
            )
        db.execute(
            "INSERT INTO activity (document_id, kind, detail, created_at) VALUES (?, 'flashcards_generated', ?, ?)",
            (document_id, json.dumps({"count": len(cards)}), now),
        )
    return list_flashcards(document_id)


def list_flashcards(document_id: str | None = None, bookmarked: bool | None = None,
                    owner: str | None = None) -> list[dict]:
    query, args = "SELECT * FROM flashcards WHERE 1 = 1", []
    condition, extra = _owned(owner)
    if condition:
        query += f" AND {condition}"
        args += extra
    if document_id:
        query += " AND document_id = ?"
        args.append(document_id)
    if bookmarked is not None:
        query += " AND bookmarked = ?"
        args.append(int(bookmarked))
    query += " ORDER BY document_id, id"
    with _db() as db:
        return [_card(r) for r in db.execute(query, args)]


def get_flashcard(card_id: int, owner: str | None = None) -> dict:
    """The card; NotFound if it doesn't exist or belongs to another learner."""
    condition, args = _owned(owner)
    with _db() as db:
        row = db.execute(f"SELECT * FROM flashcards WHERE id = ? {'AND ' + condition if condition else ''}",
                         [card_id, *args]).fetchone()
    if row is None:
        raise NotFound(card_id)
    return _card(row)


def set_bookmark(card_id: int, bookmarked: bool, owner: str | None = None) -> dict:
    get_flashcard(card_id, owner)  # NotFound for another learner's card
    with _db() as db:
        db.execute("UPDATE flashcards SET bookmarked = ? WHERE id = ?", (int(bookmarked), card_id))
    return get_flashcard(card_id, owner)


def record_review(card_id: int, result: str, owner: str | None = None) -> dict:
    now = _now()
    row = get_flashcard(card_id, owner)  # NotFound for another learner's card
    with _db() as db:
        db.execute(
            "UPDATE flashcards SET review_count = review_count + 1, last_result = ?, last_reviewed_at = ? WHERE id = ?",
            (result, now, card_id),
        )
        db.execute(
            "INSERT INTO flashcard_reviews (card_id, document_id, topic, result, created_at) VALUES (?, ?, ?, ?, ?)",
            (card_id, row["document_id"], row["topic"], result, now),
        )
    return get_flashcard(card_id, owner)


# ---------------------------------------------------------------------------
# Quiz and practice results
# ---------------------------------------------------------------------------
def record_session(document_id: str, mode: str, difficulty: str, attempts: list[dict]) -> dict:
    now = _now()
    correct = sum(1 for a in attempts if a["correct"])
    with _db() as db:
        session_id = db.execute(
            "INSERT INTO study_sessions (document_id, mode, difficulty, total, correct, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (document_id, mode, difficulty, len(attempts), correct, now),
        ).lastrowid
        db.executemany(
            """INSERT INTO question_attempts (session_id, document_id, topic, qtype, question, correct, page, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                (session_id, document_id, a["topic"], a["qtype"], a["question"], int(a["correct"]), a.get("page"), now)
                for a in attempts
            ],
        )
    return {"id": session_id, "document_id": document_id, "mode": mode, "difficulty": difficulty,
            "total": len(attempts), "correct": correct, "created_at": now}


# ---------------------------------------------------------------------------
# Progress
# ---------------------------------------------------------------------------
def _day(ts: float) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(ts))


def _pages_text(pages: list[int]) -> str:
    pages = sorted(set(p for p in pages if p))
    if not pages:
        return ""
    if len(pages) == 1:
        return f"page {pages[0]}"
    if pages[-1] - pages[0] == len(pages) - 1:
        return f"pages {pages[0]}–{pages[-1]}"
    return "pages " + ", ".join(map(str, pages[:6]))


def weak_topics(db: sqlite3.Connection, where: str, args: list) -> list[dict]:
    """Topics answered below WEAK_ACCURACY in their latest RECENT_ATTEMPTS
    answers, and flashcard topics still being learnt."""
    topics: dict[tuple[str, str], dict] = {}

    def entry(doc_id, topic):
        key = (doc_id, topic.strip().lower())
        return topics.setdefault(key, {"document_id": doc_id, "topic": topic.strip(), "attempts": 0, "correct": 0,
                                       "pages": [], "learning_cards": 0, "cards": 0, "history": []})

    for r in db.execute(f"SELECT document_id, topic, correct, page FROM question_attempts {where} "
                        "ORDER BY created_at, id", args):
        entry(r["document_id"], r["topic"])["history"].append((r["correct"], r["page"]))
    for e in topics.values():
        recent = e["history"][-RECENT_ATTEMPTS:]
        earlier = e["history"][:-RECENT_ATTEMPTS] or e["history"][: len(e["history"]) // 2]
        e["attempts"] = len(recent)
        e["correct"] = sum(c for c, _ in recent)
        e["all_attempts"] = len(e["history"])
        e["pages"] = [p for c, p in recent if not c and p]
        e["earlier_accuracy"] = sum(c for c, _ in earlier) / len(earlier) if earlier else None
    for r in db.execute(f"SELECT document_id, topic, last_result, page FROM flashcards {where}", args):
        if r["last_result"] is None:
            continue
        e = entry(r["document_id"], r["topic"])
        e["cards"] += 1
        if r["last_result"] == "learning":
            e["learning_cards"] += 1
            if r["page"]:
                e["pages"].append(r["page"])

    weak = []
    for e in topics.values():
        e.setdefault("all_attempts", 0)
        e.setdefault("earlier_accuracy", None)
        accuracy = e["correct"] / e["attempts"] if e["attempts"] else None
        low_accuracy = e["attempts"] >= WEAK_MIN_ATTEMPTS and accuracy < WEAK_ACCURACY
        if not (low_accuracy or e["learning_cards"]):
            continue
        pages = _pages_text(e["pages"])
        reasons = []
        if e["attempts"]:
            latest = "latest " if e["all_attempts"] > e["attempts"] else ""
            reasons.append(f"{e['correct']} of {latest}{e['attempts']} questions right")
        if e["learning_cards"]:
            reasons.append(f"{e['learning_cards']} flashcard{'s' if e['learning_cards'] > 1 else ''} still to learn")
        suggestion = (f"Re-read {pages}, then " if pages else "Review the summary and key points, then ") + (
            "practise this topic again." if e["attempts"] else "go through its flashcards again."
        )
        weak.append({
            "document_id": e["document_id"],
            "topic": e["topic"],
            "attempts": e["attempts"],
            "correct": e["correct"],
            "accuracy": round(accuracy, 3) if accuracy is not None else None,
            "total_attempts": e["all_attempts"],
            "improving": bool(accuracy is not None and e["earlier_accuracy"] is not None
                              and accuracy > e["earlier_accuracy"] + 0.15),
            "learning_cards": e["learning_cards"],
            "pages": sorted(set(e["pages"])),
            "reason": "; ".join(reasons),
            "suggestion": suggestion,
        })
    # Most clearly weak first: wrong answers weigh more the more of them there
    # are (0 of 6 before 0 of 2); topics known only from flashcards after them.
    def severity(w):
        if w["accuracy"] is None:
            return (1, -w["learning_cards"])
        return (0, -(w["attempts"] - w["correct"]) * (1 - w["accuracy"]) - 0.1 * w["learning_cards"])

    weak.sort(key=severity)
    return weak[:12]


def progress(document_id: str | None = None, days: int = 14, owner: str | None = None) -> dict:
    """Progress for one document, or for all of the owner's documents."""
    if document_id:
        where, args = "WHERE document_id = ?", [document_id]
    else:
        condition, args = _owned(owner)
        where = f"WHERE {condition}" if condition else ""
    names = document_names(owner)
    with _db() as db:
        cards = db.execute(
            f"""SELECT COUNT(*) AS total, SUM(review_count > 0) AS reviewed, SUM(bookmarked) AS bookmarked,
                SUM(last_result = 'known') AS known FROM flashcards {where}""", args).fetchone()
        reviews = db.execute(f"SELECT COUNT(*) FROM flashcard_reviews {where}", args).fetchone()[0]
        sessions = db.execute(
            f"""SELECT mode, COUNT(*) AS n, SUM(total) AS total, SUM(correct) AS correct
                FROM study_sessions {where} GROUP BY mode""", args).fetchall()
        by_mode = {r["mode"]: r for r in sessions}

        def mode_stats(mode):
            r = by_mode.get(mode)
            if not r:
                return {"sessions": 0, "questions": 0, "correct": 0, "accuracy": None}
            return {"sessions": r["n"], "questions": r["total"], "correct": r["correct"],
                    "accuracy": round(r["correct"] / r["total"], 3) if r["total"] else None}

        quiz, practice = mode_stats("quiz"), mode_stats("practice")
        attempted = quiz["questions"] + practice["questions"]
        correct = quiz["correct"] + practice["correct"]
        accuracy = correct / attempted if attempted else None
        total_cards = cards["total"] or 0
        mastery = (cards["known"] or 0) / total_cards if total_cards else None
        parts = [p for p in (accuracy, mastery) if p is not None]

        overall = {
            "learning_progress": round(sum(parts) / len(parts), 3) if parts else None,
            "flashcards_total": total_cards,
            "flashcards_reviewed": cards["reviewed"] or 0,
            "flashcards_known": cards["known"] or 0,
            "flashcards_bookmarked": cards["bookmarked"] or 0,
            "flashcard_reviews": reviews,
            "practice_sessions": practice["sessions"],
            "quizzes": quiz["sessions"],
            "questions_attempted": attempted,
            "questions_correct": correct,
            "accuracy": round(accuracy, 3) if accuracy is not None else None,
            "quiz_accuracy": quiz["accuracy"],
            "practice_accuracy": practice["accuracy"],
            "explanations": db.execute(f"SELECT COUNT(*) FROM activity {where}{' AND' if where else 'WHERE'} kind = 'explain'", args).fetchone()[0],
        }

        # Per document
        docs: dict[str, dict] = defaultdict(lambda: {"flashcards": 0, "reviewed": 0, "known": 0, "bookmarked": 0,
                                                     "sessions": 0, "questions": 0, "correct": 0, "last_activity": 0})
        for r in db.execute(f"""SELECT document_id, COUNT(*) n, SUM(review_count > 0) rv, SUM(last_result = 'known') kn,
                                SUM(bookmarked) bm, MAX(COALESCE(last_reviewed_at, created_at)) last
                                FROM flashcards {where} GROUP BY document_id""", args):
            d = docs[r["document_id"]]
            d.update(flashcards=r["n"], reviewed=r["rv"] or 0, known=r["kn"] or 0, bookmarked=r["bm"] or 0)
            d["last_activity"] = max(d["last_activity"], r["last"] or 0)
        for r in db.execute(f"""SELECT document_id, COUNT(*) n, SUM(total) t, SUM(correct) c, MAX(created_at) last
                                FROM study_sessions {where} GROUP BY document_id""", args):
            d = docs[r["document_id"]]
            d.update(sessions=r["n"], questions=r["t"] or 0, correct=r["c"] or 0)
            d["last_activity"] = max(d["last_activity"], r["last"] or 0)
        for r in db.execute(f"SELECT document_id, MAX(created_at) last FROM activity {where} GROUP BY document_id", args):
            docs[r["document_id"]]["last_activity"] = max(docs[r["document_id"]]["last_activity"], r["last"] or 0)
        by_document = []
        for doc_id, d in docs.items():
            acc = d["correct"] / d["questions"] if d["questions"] else None
            card_mastery = d["known"] / d["flashcards"] if d["flashcards"] else None
            ps = [p for p in (acc, card_mastery) if p is not None]
            by_document.append({
                "document_id": doc_id,
                "name": names.get(doc_id, "Deleted or unknown document"),
                **d,
                "accuracy": round(acc, 3) if acc is not None else None,
                "progress": round(sum(ps) / len(ps), 3) if ps else None,
            })
        by_document.sort(key=lambda d: -d["last_activity"])

        # Daily activity for the last `days` days (local time)
        start = time.mktime(time.localtime(_now())[:3] + (0, 0, 0, 0, 0, -1)) - (days - 1) * 86400
        daily = {_day(start + i * 86400 + 3600): {"date": _day(start + i * 86400 + 3600), "questions": 0, "correct": 0,
                                                    "reviews": 0} for i in range(days)}
        for r in db.execute(f"SELECT created_at, correct FROM question_attempts {where}{' AND' if where else 'WHERE'} created_at >= ?", args + [start]):
            d = daily.get(_day(r["created_at"]))
            if d:
                d["questions"] += 1
                d["correct"] += r["correct"]
        for r in db.execute(f"SELECT created_at FROM flashcard_reviews {where}{' AND' if where else 'WHERE'} created_at >= ?", args + [start]):
            d = daily.get(_day(r["created_at"]))
            if d:
                d["reviews"] += 1

        # Recent sessions (score trend)
        recent_sessions = [
            {"id": r["id"], "document_id": r["document_id"], "name": names.get(r["document_id"], "Unknown document"),
             "mode": r["mode"], "difficulty": r["difficulty"], "total": r["total"], "correct": r["correct"],
             "score": round(r["correct"] / r["total"], 3) if r["total"] else 0, "created_at": r["created_at"]}
            for r in db.execute(f"SELECT * FROM study_sessions {where} ORDER BY created_at DESC LIMIT 12", args)
        ][::-1]

        # Recent activity: sessions, explanations, new decks, and reviews grouped by document and day
        events = []
        for s in recent_sessions:
            label = "Quiz" if s["mode"] == "quiz" else "Practice session"
            events.append({"kind": s["mode"], "document_id": s["document_id"], "at": s["created_at"],
                           "text": f"{label}: {s['correct']} of {s['total']} right ({s['difficulty']})"})
        for r in db.execute(f"SELECT * FROM activity {where} ORDER BY created_at DESC LIMIT 20", args):
            detail = json.loads(r["detail"] or "{}")
            if r["kind"] == "explain":
                text = f"Explained a passage ({detail.get('style', 'simple')})"
            elif r["kind"] == "flashcards_generated":
                text = f"Made {detail.get('count', 0)} flashcards"
            else:
                continue
            events.append({"kind": r["kind"], "document_id": r["document_id"], "at": r["created_at"], "text": text})
        for r in db.execute(f"""SELECT document_id, date(created_at, 'unixepoch', 'localtime') day, COUNT(*) n,
                                SUM(result = 'known') known, MAX(created_at) at FROM flashcard_reviews {where}
                                GROUP BY document_id, day ORDER BY at DESC LIMIT 10""", args):
            events.append({"kind": "review", "document_id": r["document_id"], "at": r["at"],
                           "text": f"Reviewed {r['n']} flashcard{'s' if r['n'] != 1 else ''} ({r['known']} known)"})
        for e in events:
            e["name"] = names.get(e["document_id"], "Unknown document")
        events.sort(key=lambda e: -e["at"])

        return {
            "overall": overall,
            "by_document": by_document,
            "daily": list(daily.values()),
            "recent_sessions": recent_sessions,
            "recent_activity": events[:15],
            "weak_topics": weak_topics(db, where, args),
        }
