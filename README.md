# StudyGen

StudyGen is an AI-powered PDF study assistant. Upload a PDF and StudyGen reads every page, writes a summary of the whole document, answers your questions about it, quizzes you on it, and turns it into revision notes, always with the page numbers each answer came from. The language model is [Google Gemini](https://ai.google.dev) on its **free tier**; PDF reading, search (Sentence Transformers + ChromaDB) and storage run locally.

> **Your data:** PDFs and their search index stay on your computer. To write summaries, answers, quizzes and notes, the relevant document text is sent to Google's Gemini API. On the free tier Google may use that content to improve its products, so don't upload documents you can't share with Google.

## Features

- **Summary** of the whole document, section by section.
- **Chat** with the document: answers come only from the PDF and link to their pages.
- **Quiz**: 5, 10 or 15 multiple-choice questions, easy, medium or hard. Answer one at a time, see the correct answer and an explanation after each, then your score and percentage. Retake it or make a new one.
- **Study notes**: detailed or concise notes covering every page, organised by chapter and topic, with a table of contents, explanations, worked examples, formulas with every variable explained, definitions, comparison tables, key takeaways, and an exam-preparation section (important topics, short and long answers, practice questions with answers, common mistakes). Every statement carries its PDF page; anything the PDF doesn't say is labelled as an AI explanation. Watch progress while it writes, regenerate or edit any section, copy it, and download it as Word (.docx), PDF or Markdown.
- **Flashcards**: 10, 20 or 30 cards made from the PDF, question on the front and answer on the back, grouped by topic. Flip, go back and forward (arrow keys and Space work too), mark each card "Got it" or "Still learning", and bookmark cards. **Revise cards** (`/revise`) goes through bookmarked cards from every document. Cards, bookmarks and reviews are saved by the backend.
- **AI Explain**: select text in the PDF (the "Select text" view) and press **Explain with AI**, or paste a passage. Choose simple language, detailed, real-world examples or step by step; the explanation uses the selection plus related passages from the document, and you can ask follow-up questions.
- **Practice mode**: multiple-choice, true/false and short-answer questions, easy, medium or hard, 3 to 20 at a time. After each answer: right or wrong, why, the correct answer and the page, with a running score. The summary shows results by question type and topic, the weak topics and the pages to re-read. Short answers are checked on the server without using Gemini quota, and you can count an answer as correct if it means the same.
- **Progress** (`/progress`): overall progress, flashcards reviewed and bookmarked, quizzes, practice sessions, questions attempted and accuracy, a 14-day activity chart, recent scores, weak topics with what to revise, progress per document and recent activity. All of it comes from the backend's study database.
- **Study workspace**: the PDF beside the study tools; clicking any page reference opens that page. The PDF can be shown by StudyGen's reader (pdf.js, with selectable text) or by the browser's own viewer.
- Light and dark mode, and layouts for phones, tablets and desktops.

## How it works

StudyGen uses **Retrieval-Augmented Generation (RAG)**: instead of sending the model the whole PDF (or only its first page), it finds the few passages that matter for each question and asks the model to answer from those.

```
UPLOAD   PDF ─► checks: PDF signature, size and page limits; same file again? reuse its index
             ─► pypdf: text of every page + metadata (opens PDFs encrypted without a password)
             ─► chunking: ~800-character overlapping chunks, each tagged with its page and section heading
             ─► Sentence Transformers (all-MiniLM-L6-v2): one vector per chunk
             ─► ChromaDB: stored in a collection of its own for this document
             ─► summary (fetched separately by the dashboard): section by section

ASK      question ─► vector ─► semantic search ┐
                             ─► keyword (BM25)  ┴► fused ranking ─► top chunks + pages
                   ─► Gemini: "answer only from these excerpts, cite the page"
                   ─► answer + page references
```

| Module (`backend/`) | Role |
| --- | --- |
| `main.py` | FastAPI endpoints |
| `config.py` | All settings (environment variables) |
| `pdf_processing.py` | Reads every page in memory, cleans text, finds pages with no text, reads metadata |
| `chunking.py` | Sentence-aligned overlapping chunks that never cross a page boundary |
| `embeddings.py` | Loads the local Sentence Transformers model once and embeds text |
| `vector_store.py` | ChromaDB: one collection per document, search, delete, expiry |
| `keyword_search.py` | BM25 keyword scoring for exact names, codes and numbers |
| `rag.py` | Ingestion, hybrid retrieval, grounded prompt, whole-document summary |
| `study_tools.py` | Quiz generation and key-point extraction (the older `/key-points` API), with grounding checks and page references |
| `study_notes.py` | Study notes: planning parts along the document's headings, one request per part, checks against the text (grounding, page references, formulas, tables, coverage), fill-in for missed passages, exam section, report, background jobs |
| `notes_export.py` | Converts the notes' Markdown into a Word (.docx) file, with the standard library only |
| `gemini_client.py` | The only module that calls the AI: Gemini API with timeouts, limited retries, free-tier pacing and quota protection |
| `flashcards.py` | Flashcard generation, one request per section, with grounding checks |
| `practice.py` | Practice questions (three types), answer checks, and local short-answer grading |
| `study_db.py` | SQLite study database: flashcards, reviews, quiz and practice results, activity, progress and weak topics |

**Design choices**
- **Grounding.** The model only sees retrieved excerpts and is told to answer from them alone, cite the page, and otherwise say "I couldn't find that in the document." If nothing relevant is retrieved, the model isn't called at all.
- **Answer checks.** Every sentence of a chat answer is checked against the excerpts before it is shown. A cited page must be one the excerpts came from, and its text must share most of the sentence's content words; otherwise the citation is moved to the page that does support the sentence, or removed. A sentence stating a number that appears in no excerpt (or the question) is dropped; if every sentence does, the answer becomes "I couldn't find that in the document." The `pages` returned are the pages the answer actually cites.
- **Section headings.** Chapter and section titles ("Chapter 3: Forces", "2.4 Friction", all-caps headings) are detected strictly (list steps, table rows and formulas are not headings). Each chunk remembers the heading it falls under; the heading is embedded and keyword-indexed with the chunk and shown to the model with the excerpt, so a passage that never repeats its topic's name can still be found by it.
- **Hybrid retrieval.** Pure semantic search can rank a general paragraph above the one with an exact name (for example "Kestrel-7"). BM25 keyword scores (with light plural stemming, so "laws" finds "law"; codes and numbers stay exact) are merged with semantic results using Reciprocal Rank Fusion.
- **Isolation.** Each document has its own ChromaDB collection, named by a random 128-bit id generated by the server. Questions are only searched in the collection for the id they send, so documents can never mix.
- **Whole-document summary.** The document is split into up to 4 consecutive sections. Each section is cut into as many consecutive stretches as there is room for, and the most typical chunk of each stretch is used, so every part of the section is represented (picking only chunks close to the section's average used to skip parts about something different). The section notes are then merged. This keeps the number of model calls small for large PDFs. Simultaneous requests for the same summary share one generation.
- **Quiz.** Questions are written from passages spread evenly over the whole document (5 per request, so each question stays tied to the passage it came from). Every question is checked before it is shown: it needs exactly 3 wrong answers and 1 correct one; the question and its correct answer must use the passage's own words (so general-knowledge questions are rejected); and no "wrong" option may restate the passage (which would make two answers correct). Each question that passes is then answered by the model in a separate short call, from the passage alone; if it picks a different option the intended answer is probably not what the text says, and the question is dropped. Reference lists (DOIs, ISBNs, URLs, ...) are never used for questions. Options are shuffled, and an empty explanation is replaced by the sentence from the PDF that supports the answer. If some questions fail these checks the quiz has fewer questions rather than made-up ones; the server log says why each was rejected.
- **Study notes.** Page texts are rebuilt from the stored chunks. A list of references at the end is skipped (and the page where it starts trimmed); pages without text are reported. The rest is split into parts along the document's own headings (about 14,000 characters each in detailed mode, 30,000 in concise), so nothing is cut mid-topic, and each part is one request that also gets the document's outline and the previous part's topics. Every statement is then checked against its pages: statements the text doesn't support move into labelled *AI explanation* call-outs, page references are checked and corrected, formulas and terms that aren't in the PDF are marked, and values quoted from tables whose layout the PDF's text lost are labelled for checking. Each passage of the source is checked for coverage; missed passages and headings get one fill-in request. A part that fails (after one retry when Gemini is busy) is reported with its pages and can be retried on its own; a used-up quota stops further requests. The exam section is built from the checked notes: topics are ranked by evidence in the PDF (pages, definitions, formulas), never by a claim that they are "often asked". The notes run as a background job the page polls for progress; finished notes are cached on the server (for regenerating sections) and saved in the browser with the student's edits.
- **Key points (older API).** Documents with chapter headings ("Chapter 3", "Unit 2", ...) are processed chapter by chapter (combined into at most 6 groups); others in up to 6 equal sections. The model returns JSON for each part, and every item is checked against the text: points and facts must match the document's wording or meaning, defined terms and keywords must appear in it, and formulas must appear as written. Each item gets the page of the chunk that matches it best (exact formula matches first, then shared wording, then meaning). Results are cached per document.
- **Storage and expiry.** Indexed documents live in `backend/data/chroma` and expire 24 hours after upload (`DOCUMENT_TTL_HOURS`). An expired document is treated as gone the moment it is used, and a background cleanup deletes expired documents every 30 minutes (`CLEANUP_INTERVAL_MINUTES`), together with their cached search indexes, summaries, key points and study notes. PDFs are processed in memory; the server writes no upload files to disk. Uploading the same PDF again (same SHA-256) reuses its index and restarts its 24 hours.
- **Flashcards and practice** reuse the quiz's passages and checks: a card's answer and a question's correct answer must be supported by the passage's own words, true/false statements must match or contradict the text, and multiple-choice and true/false questions are answered once more by the model from the passage (one request per batch), dropping those where the answers differ. Each question names the concept it tests; that topic is what weak-topic tracking groups by.
- **Short answers** are graded on the server without Gemini: shared (stemmed) words with the expected answer plus meaning similarity from the local embedding model; numbers in the expected answer must appear. The result is correct, partly right, or incorrect.
- **Study database.** Flashcards and progress are kept in SQLite at `backend/data/studygen.db` (`STUDY_DB_PATH`), created on first use. They outlive the 24-hour document expiry, so progress is never lost; deleting a document deletes its study data too. Tables: `documents`, `flashcards`, `flashcard_reviews`, `study_sessions`, `question_attempts` and `activity`.
- **Weak topics** are judged on each topic's latest 8 answers, so a topic the student has since mastered stops being reported: a topic is weak under 70% correct (at least 2 answers) or with flashcards still marked "still learning". The clearest weaknesses come first (0 of 6 before 0 of 2), topics better than before are marked "improving", and each comes with the pages of the questions missed.

### Architecture

```
Browser (React 19 + Vite + Tailwind)                     Backend (FastAPI, one process)
├─ pages/        Dashboard, Upload, Workspace,           ├─ main.py           endpoints, validation, ownership, security headers
│                Progress, Revise                        ├─ pdf_processing.py  PDF reading and checks
├─ features/     summary, chat, explain, study notes,    ├─ chunking.py        chunks + section headings
│                flashcards, quiz, practice, saved        ├─ embeddings.py      local Sentence Transformers model
├─ lib/          API client, local library, study API    ├─ vector_store.py    ChromaDB, expiry
├─ IndexedDB:    the original PDFs (for the viewer)      ├─ keyword_search.py  BM25
└─ localStorage: library list, chat, saved items,        ├─ rag.py             retrieval, answers + checks, summary, explain
                 notes + edits, learner id               ├─ study_tools.py     quiz, key points
                                                         ├─ study_notes.py     study notes; notes_export.py  Word export
          │                                              ├─ flashcards.py / practice.py
          │  HTTPS + X-StudyGen-Learner header           ├─ study_db.py        SQLite: flashcards, results, progress
          └────────────────────────────────────────────► └─ gemini_client.py   the only module that calls Gemini
```

The API key never leaves the backend. Documents and their search index live on the server for 24 hours; flashcards and progress are kept in the study database until the student deletes the document.

### Security

- **Uploads** are accepted only with a PDF signature in the first kilobyte (the extension alone proves nothing), up to `MAX_UPLOAD_MB` and `MAX_PAGES`, and are processed in memory. The uploaded filename is used only for display, never as a path. At most `MAX_CONCURRENT_UPLOADS` PDFs are processed at once. Damaged, password-protected and scanned PDFs get clear messages.
- **Learners.** StudyGen has no accounts. Each browser creates a random 128-bit learner id and sends it in the `X-StudyGen-Learner` header. A document belongs to the learner who uploaded it: every document, flashcard and progress endpoint answers another learner with 404, exactly as if it didn't exist, and lists only the learner's own data. Requests without the header use the owner `local` (single-user installs). This separates students sharing one server; it is not a login: anyone who copies a browser's learner id can act as that learner, and clearing the browser's site data loses access to its documents and progress. Put StudyGen behind real authentication (for example a reverse proxy with single sign-on) before exposing it to the internet.
- **HTTP.** CORS allows only `FRONTEND_ORIGINS`, without credentials. Responses carry `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy` and `Cache-Control: no-store`. All request bodies are validated with size limits. Errors return a message for the student; internal details stay in the server log. Set `API_DOCS=0` to hide `/docs` in production.
- **Logs** contain document ids, filenames, page counts, Gemini status codes, and the first 80 characters of generated questions and flashcards that failed a check (written from the document, to explain why). They never contain the API key or what students type.

## Requirements

- Node.js 18+ and npm
- Python 3.10+
- A Google Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey), created in a project **without billing** (see [Free tier only](#free-tier-only))
- About 1.5 GB of disk for Python packages (mostly PyTorch), plus 90–175 MB for the embedding model cache (Windows without Developer Mode stores duplicate copies)

## Installation

```bash
# 1. Frontend dependencies (from the project root)
npm install

# 2. Backend dependencies
cd backend
python -m venv venv
# Windows:
venv\Scripts\activate
# macOS / Linux:
source venv/bin/activate
pip install -r requirements.txt
cd ..

# 3. The Gemini API key
cp backend/.env.example backend/.env    # Windows: copy backend\.env.example backend\.env
# then edit backend/.env and set GEMINI_API_KEY=...
```

The key is read only by the backend (from `backend/.env`, which is git-ignored). It is never sent to the browser and must never be put in Python or React code.

The embedding model (`all-MiniLM-L6-v2`, ~90 MB) downloads automatically from Hugging Face the first time the backend starts, then runs offline.

## Running

Start the two services, each in its own terminal:

```bash
# Terminal 1: backend (with the venv activated)
cd backend
uvicorn main:app --reload --port 8000

# Terminal 2: frontend
npm run dev
```

Open http://localhost:5173. Interactive API docs are at http://localhost:8000/docs.

## Free tier only

StudyGen is built to stay inside Gemini's free tier:

- **Use a key from a project without billing.** Google cannot charge a project that has no billing account, so every request stays free. (Nothing in the API lets StudyGen check this for you.)
- **One model, no fallback.** Only `GEMINI_MODEL` is used, and StudyGen never switches to another model or provider when something fails. Pick a current free-tier Flash model (Google renames models over time; see the [models list](https://ai.google.dev/gemini-api/docs/models) and your limits in AI Studio).
- **Quota exhausted → stop.** When Google reports that the free quota is used up, the app shows "Gemini free-tier quota exceeded. Please try again later." and sends no more requests until the cooldown ends (Google's suggested delay, or `GEMINI_QUOTA_COOLDOWN`).
- **Pacing and a local cap.** Requests are spaced to stay under `GEMINI_REQUESTS_PER_MINUTE`, and StudyGen stops after `GEMINI_DAILY_REQUEST_LIMIT` requests a day as a safety net.
- **Few calls.** A chat question is 1 request; a summary 1–5; study notes 1 per part (a 15-page paper is 3 detailed or 2 concise parts), plus at most 1 fill-in per part when passages were missed; a quiz about 2 requests per 5 questions (writing + checking). Summaries and key points are cached, and a request that is already running is never started twice.

| Error | Meaning |
| --- | --- |
| `429` "Gemini free-tier quota exceeded. Please try again later." | Free quota used up (per minute or per day) |
| `503` "The Gemini API key is not set / is invalid" | Check `GEMINI_API_KEY` in `backend/.env` |
| `503` "The Gemini model '…' is not available" | Set `GEMINI_MODEL` to a current free-tier model |
| `503` "Could not reach the Gemini API" | No internet connection (retried twice first) |
| `504` | Gemini took too long (retried twice first) |

## Configuration

### Frontend

Copy `.env.example` to `.env` to change where the frontend looks for the backend:

| Variable | Default | Purpose |
| --- | --- | --- |
| `VITE_API_URL` | `http://localhost:8000` | Backend base URL |

### Backend (environment variables)

| Variable | Default | Purpose |
| --- | --- | --- |
| `GEMINI_API_KEY` | (none) | Your Gemini API key. Put it in `backend/.env`; never in code |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | The free-tier Flash model to use (no fallback) |
| `GEMINI_READ_TIMEOUT` | `90` | Seconds to wait for a response |
| `GEMINI_MAX_RETRIES` | `2` | Retries for network errors and Google server errors only |
| `GEMINI_REQUESTS_PER_MINUTE` | `8` | Requests are paced to stay under this |
| `GEMINI_DAILY_REQUEST_LIMIT` | `200` | StudyGen's own daily cap (`0` = none) |
| `GEMINI_QUOTA_COOLDOWN` | `3600` | Seconds without requests after the quota runs out (unless Google gives a time) |
| `GEMINI_THINKING_LEVEL` | `minimal` | How much Gemini 3 models think before answering (`minimal`, `low`, `medium`, `high`; empty = don't send) |
| `MAX_UPLOAD_MB` | `20` | Largest PDF accepted |
| `MAX_PAGES` | `1000` | Most pages accepted |
| `CHUNK_SIZE` / `CHUNK_OVERLAP` | `800` / `150` | Chunk length and overlap, in characters |
| `EMBEDDING_MODEL` | `sentence-transformers/all-MiniLM-L6-v2` | Any Sentence Transformers model |
| `CHROMA_DIR` | `backend/data/chroma` | Where the vector database is stored |
| `DOCUMENT_TTL_HOURS` | `24` | Delete indexed documents after this long (`0` = never) |
| `RETRIEVAL_TOP_K` | `4` | Chunks given to the model per question |
| `MIN_RELEVANCE` | `0.2` | Minimum cosine similarity for a chunk to count as relevant |
| `MAX_CONTEXT_CHARS` | `8000` | Most retrieved text per chat prompt |
| `SUMMARY_MAX_SECTIONS` | `4` | Sections summarised separately before merging |
| `STUDY_READ_TIMEOUT` | `180` | Seconds to wait for each quiz or key-points call (they write long JSON) |
| `QUIZ_QUESTIONS_PER_CALL` | `5` | Questions requested per model call |
| `QUIZ_PASSAGE_CHARS` | `6000` | Study text given to the model per call |
| `QUIZ_ANSWER_CHECK` | `1` | Answer each batch of questions from its passage in one extra call and drop those where the answers differ (`0` to turn off) |
| `NOTES_DETAILED_PART_CHARS` / `NOTES_CONCISE_PART_CHARS` | `14000` / `30000` | Source text per study-notes request |
| `NOTES_MAX_PARTS` | `40` | Most parts (requests) for one set of notes; parts grow for very long documents |
| `NOTES_DETAILED_MAX_TOKENS` / `NOTES_CONCISE_MAX_TOKENS` | `16000` / `8000` | Longest answer per notes request |
| `NOTES_FILL_IN` | `1` | Send one extra request per part for passages and headings the notes missed (`0` to turn off) |
| `KEYPOINTS_MAX_SECTIONS` | `6` | Most chapters/sections processed separately |
| `KEYPOINTS_SECTION_CHARS` | `8000` | Text per key-points call |
| `STUDY_MIN_SUPPORT` | `0.35` | Minimum meaning similarity (with 40% shared wording) for a key point that rewords the document to be kept |
| `STUDY_DB_PATH` | `backend/data/studygen.db` | SQLite database for flashcards and progress |
| `FLASHCARDS_MAX_SECTIONS` | `5` | Most sections (one request each) used to write a flashcard deck |
| `PRACTICE_MAX_QUESTIONS` | `20` | Most questions in one practice session |
| `CLEANUP_INTERVAL_MINUTES` | `30` | How often expired documents are deleted (`0` = only at startup) |
| `MAX_CONCURRENT_UPLOADS` | `2` | PDFs processed at the same time (limits memory use) |
| `UPLOAD_QUEUE_SECONDS` | `120` | How long an upload waits for a free slot before "server busy" (503) |
| `DEDUPLICATE_UPLOADS` | `1` | Reuse the index when a learner uploads the same PDF again |
| `API_DOCS` | `1` | Serve the interactive API docs at `/docs` (set `0` in production) |
| `FRONTEND_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Allowed CORS origins |

Changing `EMBEDDING_MODEL` means documents indexed with the old model must be uploaded again.

## API

Every request may send `X-StudyGen-Learner: <16–64 letters, digits, - or _>`; the web app always does (see Security). `GET /documents/{id}` also returns `expires_at` (Unix time).

| Method | Path | Body | Returns |
| --- | --- | --- | --- |
| GET | `/` | none | Health message |
| POST | `/upload-pdf` | multipart `file` | `document_id`, `filename`, `page_count`, `pages_with_text`, `pages_without_text`, `chunk_count`, `metadata`, `extracted_text` (first 2,000 characters, for display), `text_truncated`, `summary`, `summary_error`, `warnings`, `duplicate` (true when the same PDF was already indexed for this learner) |
| POST | `/upload-pdf?summarize=false` | same | The same, without generating the summary (returns in seconds; the frontend uses this) |
| POST | `/documents/{id}/summary` | none | `summary` of the whole document (cached after the first call) |
| POST | `/ask` | JSON `{ "document_id", "question" }` | `answer`, `pages`, `sources` (`page`, `score`, `excerpt`) |
| POST | `/documents/{id}/quiz` | JSON `{ "num_questions": 5 \| 10 \| 15, "difficulty": "easy" \| "medium" \| "hard" }` | `questions` (`id`, `question`, `options` (4), `answer` (index), `explanation`, `page`, `difficulty`), `requested`, `difficulty`. A new quiz each call. |
| POST | `/documents/{id}/notes` | `{"mode": "detailed"\|"concise", "refresh": false}` | Starts writing study notes in the background (or returns finished ones): `status` (`running`, `done`, `failed`), `progress` (`done`, `total`, `stage`), `notes` (`sections`, `exam`, `report`, each with `markdown`). |
| GET | `/documents/{id}/notes?mode=` | | The same, to poll progress; `status` is `none` before notes are requested. |
| POST | `/documents/{id}/notes/sections/{index}/regenerate` | `{"mode": ...}` | Rewrites one section (needs the notes in the server's cache) and returns the updated notes. |
| POST | `/notes/export/docx` | `{"title", "markdown"}` | The notes as a Word document. |
| POST | `/documents/{id}/key-points` | none (`?refresh=true` to extract again) | `sections` (`title`, `pages`, `points`, `definitions`, `formulas`, `facts`, each with `page`), `keywords` (`term`, `pages`). Cached after the first call. |
| GET | `/documents/{id}` | none | Stored document details |
| DELETE | `/documents/{id}` | none | Removes the document, its vectors and its flashcards and progress |
| POST | `/documents/{id}/flashcards` | JSON `{ "count": 10 \| 20 \| 30 }` | `cards` (`id`, `topic`, `front`, `back`, `page`, `bookmarked`, `review_count`, `last_result`). Replaces the deck; bookmarked cards are kept. |
| GET | `/documents/{id}/flashcards` | none | The saved deck |
| GET | `/flashcards?bookmarked=true&document_id=` | none | Cards across documents, with `document_name` |
| PATCH | `/flashcards/{card_id}` | JSON `{ "bookmarked": true }` | The updated card |
| POST | `/flashcards/{card_id}/review` | JSON `{ "result": "known" \| "learning" }` | The updated card |
| POST | `/documents/{id}/explain` | JSON `{ "text", "style": "simple" \| "detailed" \| "examples" \| "steps", "page"?, "question"?, "history"? }` | `explanation`, `style`, `pages`, `sources` |
| POST | `/documents/{id}/practice` | JSON `{ "count": 3–20, "difficulty", "types": ["mcq", "true_false", "short"] }` | `questions` (`id`, `type`, `question`, `options` (MCQ), `answer`, `explanation`, `page`, `topic`, `difficulty`) |
| POST | `/practice/grade` | JSON `{ "reference", "answer" }` | `verdict` (`correct` \| `partial` \| `incorrect`), `score`. No Gemini request. |
| POST | `/progress/sessions` | JSON `{ "document_id", "mode": "quiz" \| "practice", "difficulty", "attempts": [{ "question", "topic", "qtype", "correct", "page" }] }` | The recorded session |
| GET | `/progress?document_id=` | none | `overall`, `by_document`, `daily` (14 days), `recent_sessions`, `recent_activity`, `weak_topics` |

`/ask` still accepts the older `{ "context", "question" }` form, without page references.

Errors use proper HTTP statuses with a `{"detail": "..."}` message:
- `400`: bad input
- `404`: unknown or expired document
- `413`: file too large or too many pages
- `502`: the model's output couldn't be used (for example no quiz question passed the checks)
- `429`: Gemini free-tier quota exceeded (or StudyGen's daily cap reached)
- `503`: Gemini key missing or invalid, model unavailable, or no connection
- `504`: model timed out

A PDF with no readable text (blank or scanned) returns `document_id: null` and a `summary_error` explaining why. Scanned pages inside an otherwise normal PDF are listed in `warnings`.

## Tests

```bash
cd backend
pip install -r requirements-dev.txt
pytest                 # everything except the real-API tests (no Gemini quota is used)
# Real Gemini API tests (use a little free quota; needs GEMINI_API_KEY in backend/.env):
RUN_GEMINI_TESTS=1 pytest -m gemini      # PowerShell: $env:RUN_GEMINI_TESTS=1; pytest -m gemini
```

The tests build real PDFs in code, including a 30-page study guide with invented facts on pages 2, 15 and 29. Because the facts are invented, the model can only answer them from the document. The tests check:
- every page and its metadata are extracted
- chunks overlap, stay within the size limit, keep their page number and lose no text
- questions about the beginning, middle and end retrieve the correct page first
- unrelated questions retrieve nothing and never reach the model
- two documents never share results
- a 300-page PDF is indexed, and a fact on page 250 is found
- endpoints handle blank/scanned PDFs, the AI being unavailable, unknown ids and deletion
- the Gemini client: the key goes only in a header; quota errors give the free-tier message and stop further requests; per-minute limits are waited out once; network and server errors are retried a limited number of times; invalid keys and unknown models are reported clearly with no fallback model; requests are paced; the daily cap
- the real model answers from the right pages (`gemini` marker, opt-in)
- questions whose intended answer the passage contradicts are dropped, and reference lists are never quizzed
- quizzes have the requested number of valid questions from across the document, with shuffled options; general-knowledge questions, broken option lists and questions with two true answers are rejected; output cut off by the token limit still yields its complete questions
- flashcards, AI Explain, practice questions, short-answer grading and progress tracking (`tests/test_study_features.py`): generation and grounding checks, bookmarks and reviews persisting, weak topics, document deletion and expiry, and input validation
- chat answers: wrong citations are moved or removed, sentences with invented numbers are dropped (`tests/test_answer_checks.py`); plural stemming; summaries cover every part of a section; section headings are detected strictly and help retrieval
- security and reliability (`tests/test_security_and_reliability.py`): learners can't see or change each other's documents, flashcards or progress; invalid learner ids; documents expire on time and their caches are cleared; duplicate uploads reuse the index; encrypted, password-protected, damaged and fake PDFs; path-like filenames; size limits; security headers and CORS; no internal details in errors; upgrading a version-1 database
- key points keep only what the document says (invented facts, formulas and keywords are dropped), follow the document's chapters, give correct pages, and are cached

## Database and migrations

The study database is SQLite, created automatically at `STUDY_DB_PATH` on first use; there is nothing to set up. Its schema version is kept in SQLite's `PRAGMA user_version`. When the backend opens the database it applies any migration the file hasn't had yet, in order, each inside a transaction (`_MIGRATIONS` in `backend/study_db.py`):

| Version | Change |
| --- | --- |
| 1 | Tables `documents`, `flashcards`, `flashcard_reviews`, `study_sessions`, `question_attempts`, `activity` |
| 2 | `documents.owner` (learner id) and `documents.content_hash` (duplicate uploads), plus indexes for owners, hashes, bookmarks and dates |

Data recorded before version 2 has no owner; the first learner to use the upgraded server receives it (on a single-user install that is you). To add a migration, append its SQL to `_MIGRATIONS` and raise `SCHEMA_VERSION`. To back up, copy `studygen.db` while the backend is stopped (or use `sqlite3 studygen.db ".backup backup.db"`). The vector store in `CHROMA_DIR` needs no backup: it only holds documents for 24 hours.

## Deployment

The backend is one Python process (the embedding model, caches and Gemini rate limits live in it): run **one** worker. It needs about 1.5 GB of RAM.

**With Docker Compose** (both parts on one machine):

```bash
cp backend/.env.example backend/.env      # set GEMINI_API_KEY
docker compose up --build                 # web app on http://localhost:8080, API on :8000
```

The API's data (`/app/data`: vector store, study database, model cache) is kept in the `studygen-data` volume. For another address, change `VITE_API_URL` (a build argument: it is compiled into the web app), `FRONTEND_ORIGINS`, and the `connect-src` address in `deploy/nginx.conf`.

**Separately:**
- **Backend**: `backend/Dockerfile`, or on any host with Python 3.11+: `pip install -r requirements.txt` then `uvicorn main:app --host 0.0.0.0 --port 8000 --proxy-headers`. Set `GEMINI_API_KEY` as a secret in the host's settings, never in a file in the repository. Set `FRONTEND_ORIGINS` to the web app's exact address and `API_DOCS=0`. Keep `CHROMA_DIR` and `STUDY_DB_PATH` on persistent storage. Serve it over HTTPS (behind the host's or your own reverse proxy).
- **Frontend**: `VITE_API_URL=https://your-api.example.com npm run build`, then serve `dist/` from any static host. Configure the host to answer every unknown path with `index.html` (single-page app routing), as `deploy/nginx.conf` does; otherwise reloading `/dashboard` gives a 404.

**Before going public**, put real authentication in front of StudyGen (see Security) and keep the free-tier limits in mind: one free Gemini key is shared by every student using the server.

## Scripts

| Command | What it does |
| --- | --- |
| `npm run dev` | Start the frontend dev server |
| `npm run build` | Production build into `dist/` |
| `npm run lint` | Run ESLint |

## Troubleshooting

- **"This PDF is password-protected"**: remove the password (for example print it to a new PDF) and upload that. PDFs that are encrypted but open without a password are read normally.
- **"No readable text was found… needs OCR"**: the PDF is scanned. Recognise its text first (Google Drive: Open with > Google Docs, or a PDF editor's "Recognise text"), save a new PDF and upload it.
- **"The server is busy processing other PDFs"**: more than `MAX_CONCURRENT_UPLOADS` uploads at once; try again in a minute.
- **My documents and progress disappeared after clearing the browser's data**: the browser's learner id was deleted with it (StudyGen has no accounts). The data is still on the server but can no longer be reached from a new id.

- **"Cannot reach the StudyGen server"**: the backend isn't running, or `VITE_API_URL` points to the wrong place.
- **"Gemini free-tier quota exceeded. Please try again later."**: the free quota for this minute or day is used up. Wait and try again (daily quotas reset at midnight Pacific time).
- **"The Gemini API key is not set" / "is invalid"**: check `GEMINI_API_KEY` in `backend/.env`, then restart the backend.
- **"The Gemini model '…' is not available"**: the model was renamed or retired. Set `GEMINI_MODEL` to a current free-tier Flash model.
- **"This document is no longer available"**: it expired or was deleted. Upload the PDF again.
- **"No readable text was found"**: the PDF is probably scanned images. OCR isn't supported yet.
- **The first upload is slow**: the embedding model is loading (and downloading, on the very first run).
- **Quiz has fewer questions than requested**: some of the model's questions failed the checks (see the backend log for reasons). Try again.
