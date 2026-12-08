"""Quiz generation and key-point extraction, grounded in one document.

Both features read the document's stored chunks (the Phase 2 RAG index), ask
the local model for structured JSON about small passages, and then check
every item against the document text:

- Quiz questions must be answerable from the passage they were written from:
  the question and its correct option have to share most of their content
  words with that passage. Questions that fail are discarded.
- Key points, definitions and facts must be semantically close to a chunk of
  the document (embedding similarity); keywords and defined terms must appear
  in the text; formulas must use symbols that appear in the text.

Each kept item gets the page of the chunk that supports it best.
"""
import json
import logging
import math
import random
import re
import threading
from collections import Counter, OrderedDict

import numpy as np

import config
import embeddings
import vector_store
from gemini_client import call_model
from rag import _representative_text

logger = logging.getLogger("studygen")

QUESTION_COUNTS = (5, 10, 15)
DIFFICULTIES = ("easy", "medium", "hard")

# Each question names the concept it tests, so progress can find weak topics.
TOPIC_RULE = ('Each question has its own "topic": the specific concept it tests, in 1 to 4 words '
              "(for example \"Ohm's law\"). Questions about the same concept use exactly the same topic.")

DIFFICULTY_RULES = {
    "easy": "Difficulty EASY: ask about facts, names, numbers and definitions that the text states directly.",
    "medium": (
        "Difficulty MEDIUM: ask about how ideas in the text relate, such as causes, effects, "
        "comparisons and purposes."
    ),
    "hard": (
        "Difficulty HARD: ask questions that need careful reasoning about the text, such as "
        "applying a rule it gives or combining two of its statements. Make the wrong options plausible."
    ),
}


class StudyToolError(Exception):
    """The model ran, but nothing usable could be made from its output."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


# ---------------------------------------------------------------------------
# Text helpers
# ---------------------------------------------------------------------------
_WORD = re.compile(r"[a-z0-9]+(?:['.-][a-z0-9]+)*")
_STOPWORDS = frozenset(
    """a about above after again against all also am an and any are as at be because been before
    being below between both but by can could did do does doing down during each few for from further
    had has have having he her here hers him his how i if in into is it its itself just me more most my
    no nor not now of off on once only or other our ours out over own same she should so some such than
    that the their theirs them then there these they this those through to too under until up very was
    we were what when where which while who whom why will with would you your yours called known used
    use uses using one two three many much may might must shall""".split()
)


def content_words(text: str) -> set[str]:
    return {w for w in _WORD.findall(text.lower()) if w not in _STOPWORDS and (len(w) > 2 or w.isdigit())}


def support(claim: str, source_words: set[str]) -> float:
    """Share of the claim's content words that occur in the source text."""
    words = content_words(claim)
    if not words:
        return 0.0
    return len(words & source_words) / len(words)


def parse_json(text: str):
    """The model's JSON, tolerating stray prose or code fences around it."""
    try:
        return json.loads(text)
    except ValueError:
        pass
    match = re.search(r"[\[{].*[\]}]", text, re.S)
    if match:
        try:
            return json.loads(match.group(0))
        except ValueError:
            return None
    return None


def complete_objects(text: str, key: str) -> list[dict]:
    """Every complete JSON object containing `key` in output that was cut off
    (for example by the token limit), so finished items are not lost."""
    decoder = json.JSONDecoder()
    found = []
    for match in re.finditer(r'\{\s*"' + re.escape(key) + r'"', text):
        try:
            obj, _ = decoder.raw_decode(text, match.start())
        except ValueError:
            continue
        if isinstance(obj, dict):
            found.append(obj)
    return found


def _as_text(value) -> str:
    return re.sub(r"\s+", " ", str(value)).strip() if isinstance(value, (str, int, float)) else ""


def _pages_label(first: int, last: int) -> str:
    return f"page {first}" if first == last else f"pages {first}-{last}"


# ---------------------------------------------------------------------------
# Quiz
# ---------------------------------------------------------------------------
_OPTION_LABEL = re.compile(r"^\s*(?:\(?[A-Da-d1-4][).:]|[A-Da-d]\s*-)\s+")
_BANNED_OPTIONS = ("all of the above", "none of the above", "both a and b", "all of these")


def _passages(rows: list[dict], count: int, rng: random.Random) -> list[list[dict]]:
    """`count` passages spread evenly over the whole document.

    The document is cut into `count` consecutive segments; from each, one of
    its longer chunks is picked (at random, so a new quiz differs) and joined
    with the following chunk while it fits the passage budget.
    """
    count = max(1, min(count, len(rows)))
    bounds = np.linspace(0, len(rows), count + 1).astype(int)
    passages = []
    for start, end in zip(bounds[:-1], bounds[1:]):
        positions = list(range(start, max(end, start + 1)))
        longest = sorted(positions, key=lambda i: len(rows[i]["text"]), reverse=True)[:3]
        i = rng.choice(longest)
        group, used = [rows[i]], len(rows[i]["text"])
        j = i + 1
        while j < len(rows) and used + len(rows[j]["text"]) <= config.QUIZ_PASSAGE_CHARS:
            group.append(rows[j])
            used += len(rows[j]["text"])
            j += 1
        passages.append(group)
    return passages


def _spread_order(n: int) -> list[int]:
    """Indexes 0..n-1 ordered so any prefix is spread over the whole range."""
    order, step = [], n
    seen = set()
    while step >= 1:
        for i in range(0, n, step):
            if i not in seen:
                seen.add(i)
                order.append(i)
        step //= 2
    return order


def _quiz_prompt(passage: list[dict], count: int, difficulty: str) -> str:
    pages = _pages_label(passage[0]["page"], passage[-1]["page"])
    text = "\n".join(r["text"] for r in passage)
    return (
        f"Write {count} multiple-choice quiz questions for a student, using ONLY the study text below.\n"
        f"{DIFFICULTY_RULES[difficulty]}\n"
        "Rules:\n"
        "- Every question must be answerable from the study text alone. Do not use outside knowledge.\n"
        '- "correct_answer" is the one right answer, taken from the text.\n'
        '- "wrong_answers" are exactly 3 answers that sound believable but are FALSE according to the '
        "text. Never copy a true sentence from the text as a wrong answer.\n"
        '- Never use "all of the above" or "none of the above".\n'
        "- Keep each answer under 15 words.\n"
        '- "explanation" says in one short sentence why the correct answer is right, citing the text.\n'
        f"- {TOPIC_RULE}\n"
        '- The top-level "topic" names what the whole study text is about, in 2 to 6 words.\n'
        "Reply with JSON only, in exactly this shape:\n"
        '{"topic": "...", "questions": [{"question": "...", "correct_answer": "...", '
        '"wrong_answers": ["...", "...", "..."], "explanation": "...", "topic": "..."}]}\n\n'
        f"Study text ({pages}):\n{text}"
    )


def _answer_prompt(question: dict, passage: list[dict]) -> str:
    text = "\n".join(r["text"] for r in passage)
    options = "\n".join(f"{'ABCD'[i]}) {o}" for i, o in enumerate(question["options"]))
    return (
        "Answer the quiz question using ONLY the study text. Read the text carefully: "
        "it may say something is NOT the case.\n\n"
        f"Study text:\n{text}\n\n"
        f"Question: {question['question']}\n{options}\n\n"
        "Reply with the letter of the correct option only.\nAnswer:"
    )


def answer_check(question: dict, passage: list[dict]) -> bool:
    """Has the model answer its own question from the passage, in a separate
    short call. Writing a question and answering one are different tasks;
    when the two disagree the intended answer is usually not what the text
    says (found with real PDFs: an answer the text explicitly negated)."""
    output = call_model(
        _answer_prompt(question, passage), temperature=0.0, max_tokens=12,
        read_timeout=config.STUDY_READ_TIMEOUT,
    )
    letter = _letter(output)
    if letter is None:
        return True  # no usable reply: the other checks stand
    return "ABCD".index(letter) == question["answer"]


def _letter(reply) -> str | None:
    """The option letter in a reply such as "C", "C) ..." or "The correct option is B) ..."."""
    reply = _as_text(reply).strip()
    match = (
        re.match(r"\(?([A-D])(?:\)|\.|:|\s|$)", reply)
        or re.search(r"\b([A-D])\)", reply)
        or re.search(r"\b(?:option|answer) is:?\s*\(?([A-D])\b", reply, re.I)
    )
    return match.group(1) if match else None


def _batch_answer_prompt(questions: list[dict], passage: list[dict]) -> str:
    text = "\n".join(r["text"] for r in passage)
    blocks = []
    for n, q in enumerate(questions, start=1):
        options = "\n".join(f"{'ABCD'[i]}) {o}" for i, o in enumerate(q["options"]))
        blocks.append(f"Question {n}: {q['question']}\n{options}")
    return (
        "Answer each quiz question using ONLY the study text. Read the text carefully: "
        "it may say something is NOT the case.\n\n"
        f"Study text:\n{text}\n\n" + "\n\n".join(blocks) + "\n\n"
        'Reply with JSON only: {"answers": ["<letter for question 1>", ...]}, '
        "one letter (A-D) per question, in order."
    )


def answer_check_batch(questions: list[dict], passage: list[dict]) -> list[bool]:
    """answer_check for several questions in ONE model call (saves quota)."""
    if not questions:
        return []
    output = call_model(
        _batch_answer_prompt(questions, passage), json_mode=True, temperature=0.0,
        max_tokens=20 * len(questions) + 40, read_timeout=config.STUDY_READ_TIMEOUT,
    )
    data = parse_json(output)
    answers = data.get("answers") if isinstance(data, dict) else data
    if not isinstance(answers, list):
        answers = []
    results = []
    for i, q in enumerate(questions):
        letter = _letter(answers[i]) if i < len(answers) else None
        results.append(True if letter is None else "ABCD".index(letter) == q["answer"])
    return results


# Bibliography entries: they look like text but make poor (or wrong) questions.
_REFERENCE_MARKERS = re.compile(
    r"\bdoi\b|\bISBN\b|\bPMID\b|\bPMC\d|\bBibcode\b|\bS2CID\b|\bISSN\b|\bOCLC\b|\bhdl:|"
    r"Retrieved \d|Archived|\bet al\.|https?://|\(\d{4}[a-z]?\)\.",
    re.I,
)


def _is_reference_list(text: str) -> bool:
    return len(_REFERENCE_MARKERS.findall(text)) >= 2


def _answer_index(raw, options: list[str]) -> int | None:
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw if 0 <= raw < 4 else None
    text = _as_text(raw)
    if re.fullmatch(r"[0-3]", text):
        return int(text)
    if re.fullmatch(r"[A-Da-d][).]?", text):
        return "abcd".index(text[0].lower())
    lowered = [o.lower() for o in options]
    cleaned = _OPTION_LABEL.sub("", text).lower()
    return lowered.index(cleaned) if cleaned in lowered else None


def check_question(raw, passage: list[dict], difficulty: str, rng: random.Random) -> tuple[dict | None, str]:
    """(validated question with shuffled options, "") or (None, why it was rejected)."""
    if not isinstance(raw, dict):
        return None, "not an object"
    question = _as_text(raw.get("question"))
    explanation = _as_text(raw.get("explanation"))
    wrong = next(
        (raw[k] for k in ("wrong_answers", "incorrect_answers", "wrong_options", "distractors", "wrong_answer")
         if isinstance(raw.get(k), list)),
        None,
    )
    if wrong is not None:
        # Preferred shape: {"correct_answer": "...", "wrong_answers": [3 items]}
        if len(wrong) < 3:
            return None, f"{len(wrong)} wrong answers instead of 3"
        correct_text = raw.get("correct_answer", raw.get("correct_option", raw.get("answer")))
        options = [_as_text(correct_text)] + [_as_text(w) for w in wrong[:3]]
        options = [_OPTION_LABEL.sub("", o) for o in options]
        answer = 0
    else:
        # Also accepted: {"options": [4 items], "answer": index, letter or text}
        options = raw.get("options")
        if isinstance(options, dict):
            options = [options[k] for k in sorted(options)]
        if not isinstance(options, list):
            return None, f"no answer options (keys: {', '.join(map(str, raw))})"
        if len(options) != 4:
            return None, f"{len(options)} options instead of 4"
        options = [_OPTION_LABEL.sub("", _as_text(o)) for o in options]
        answer = _answer_index(raw.get("answer", raw.get("correct_answer")), options)

    if not (10 <= len(question) <= 400):
        return None, "question missing or too long"
    if answer is None:
        return None, f"answer {raw.get('answer')!r} is not one of the options"
    if any(not o or len(o) > 250 for o in options):
        return None, "an option is empty or too long"
    if len({o.lower().rstrip(".") for o in options}) < 4:
        return None, "duplicate options"  # would allow two correct answers
    if any(b in o.lower() for o in options for b in _BANNED_OPTIONS):
        return None, "uses 'all/none of the above'"

    # Grounding: the question and its correct answer must come from this passage.
    passage_words = content_words(" ".join(r["text"] for r in passage))
    correct = options[answer]
    if support(f"{question} {correct}", passage_words) < 0.5:
        return None, "not based on the passage"
    if support(correct, passage_words) < 0.34 and not re.search(r"\d", correct):
        return None, "correct answer not supported by the passage"
    # Only one correct answer: a "wrong" option that restates the passage is
    # probably true as well (models sometimes copy true sentences as distractors).
    for i, option in enumerate(options):
        if i != answer and len(content_words(option)) >= 4 and support(option, passage_words) >= 0.85:
            return None, "a wrong option is also true according to the passage"

    # The sentence of the passage that best supports the question and its
    # answer gives the page, and replaces an explanation that says nothing.
    claim = content_words(f"{question} {correct}")
    best_page, best_sentence, best_overlap = passage[0]["page"], "", -1
    for row in passage:
        for sentence in re.split(r"(?<=[.!?])\s+", row["text"]):
            overlap = len(claim & content_words(sentence))
            if overlap > best_overlap:
                best_page, best_sentence, best_overlap = row["page"], sentence.strip(), overlap
    page = best_page
    if len(explanation) < 25 or "see text" in explanation.lower() or support(explanation, passage_words) < 0.4:
        explanation = f'The text says: "{best_sentence}"' if best_sentence else ""

    # Small models tend to put the right answer first; shuffle the options.
    order = list(range(4))
    rng.shuffle(order)
    return {
        "question": question,
        "options": [options[i] for i in order],
        "answer": order.index(answer),
        "explanation": explanation or f"The text on page {page} supports this answer.",
        "page": page,
        "difficulty": difficulty,
    }, ""


def _qa_words(q: dict) -> set[str]:
    return content_words(f"{q['question']} {q['options'][q['answer']]}")


def _is_duplicate(question: dict, kept: list[dict]) -> bool:
    """Same question asking for the same answer. Similar wording alone is fine:
    "When was X built?" and "When was Y built?" are different questions."""
    words = _qa_words(question)
    answer = content_words(question["options"][question["answer"]])
    asked = content_words(question["question"])
    for q in kept:
        other = _qa_words(q)
        if words and other and len(words & other) / len(words | other) > 0.7:
            return True
        # The same answer to a reworded question ("How does KE change if speed
        # doubles?" / "If speed is doubled, what happens to KE?"), found with Gemini.
        other_asked = content_words(q["question"])
        if (answer and answer == content_words(q["options"][q["answer"]]) and asked and other_asked
                and len(asked & other_asked) / len(asked | other_asked) >= 0.4):
            return True
    return False


def generate_quiz(document_id: str, num_questions: int, difficulty: str, seed: int | None = None) -> dict:
    """Multiple-choice questions from across the whole document.

    Raises vector_store.DocumentNotFound, gemini_client.AIError and StudyToolError.
    """
    rows = vector_store.all_chunks(document_id)
    if not rows:
        raise StudyToolError("This document has no text to make a quiz from.")
    rng = random.Random(seed)
    rows = [r for r in rows if not _is_reference_list(r["text"])] or rows
    per_call = max(1, config.QUIZ_QUESTIONS_PER_CALL)
    planned = math.ceil(num_questions / per_call)
    # A few spare passages, used when the model's questions fail validation.
    attempts = planned + max(2, planned)
    pool = _passages(rows, attempts, rng)
    order = _spread_order(len(pool))
    # A short document has fewer passages than attempts: ask about the same
    # text again (the duplicate check keeps the questions different).
    order = (order * math.ceil(attempts / len(order)))[:attempts]

    kept: list[dict] = []
    for position in order:
        if len(kept) >= num_questions:
            break
        passage = pool[position]
        wanted = min(per_call, num_questions - len(kept))
        prompt = _quiz_prompt(passage, wanted, difficulty)
        output = call_model(
            prompt, json_mode=True, temperature=0.4, max_tokens=320 * wanted + 200,
            read_timeout=config.STUDY_READ_TIMEOUT,
        )
        data = parse_json(output)
        raw_questions = data.get("questions") if isinstance(data, dict) else data
        if isinstance(raw_questions, dict):
            raw_questions = [raw_questions]
        if not isinstance(raw_questions, list):
            raw_questions = complete_objects(output, "question")  # output was cut off
        if not raw_questions:
            logger.info("Quiz: unparseable model output for %s", _pages_label(passage[0]["page"], passage[-1]["page"]))
            continue
        # The topic is used for progress tracking (weak topics); pages when the model gives none.
        topic = _as_text(data.get("topic")).strip(" .:-\"'") if isinstance(data, dict) else ""
        if not 3 <= len(topic) <= 80:
            topic = _pages_label(passage[0]["page"], passage[-1]["page"]).capitalize()
        candidates = []
        for raw in raw_questions:  # invalid ones may come before valid ones
            if len(candidates) == wanted:
                break
            question, reason = check_question(raw, passage, difficulty, rng)
            if question and _is_duplicate(question, kept + candidates):
                question, reason = None, "duplicate of an earlier question"
            if question:
                own = _as_text(raw.get("topic")).strip(" .:-\"'") if isinstance(raw, dict) else ""
                candidates.append({**question, "topic": (own if 3 <= len(own) <= 60 else topic)[:60]})
            else:
                logger.info("Quiz: rejected a question (%s): %.80s", reason, _as_text(raw.get("question")) if isinstance(raw, dict) else raw)
        # One extra call checks the whole batch: the model answers each question
        # from the passage, and questions where it picks another option are dropped.
        verdicts = answer_check_batch(candidates, passage) if config.QUIZ_ANSWER_CHECK else [True] * len(candidates)
        for question, ok in zip(candidates, verdicts):
            if ok:
                kept.append(question)
            else:
                logger.info("Quiz: rejected a question (answering it from the passage gave a different option): %.80s", question["question"])

    if not kept:
        raise StudyToolError(
            "The AI model couldn't write questions that match this document. "
            "Please try again."
        )

    # Present questions in the order they appear in the document.
    kept.sort(key=lambda q: q["page"])
    for i, q in enumerate(kept, start=1):
        q["id"] = i
    logger.info("Quiz: %d/%d %s questions for %s", len(kept), num_questions, difficulty, document_id)
    return {
        "document_id": document_id,
        "difficulty": difficulty,
        "requested": num_questions,
        "questions": kept,
    }


# ---------------------------------------------------------------------------
# Key points
# ---------------------------------------------------------------------------
def _keypoints_prompt(text: str, pages: str) -> str:
    return (
        f"You are making revision notes for a student from this part of a document ({pages}).\n"
        "Use ONLY the text below. Do not add outside knowledge. Leave a list empty if the text has "
        "nothing for it (many texts have no formulas).\n"
        "Reply with JSON only, in exactly this shape:\n"
        "{\n"
        '  "topic": "a short title for what this part is about",\n'
        '  "points": ["3 to 5 short bullet points with the most important ideas"],\n'
        '  "definitions": [{"term": "a term the text defines", "definition": "its meaning, from the text"}],\n'
        '  "formulas": [{"formula": "an equation exactly as written in the text", "meaning": "what it calculates"}],\n'
        '  "facts": ["up to 4 important facts, names, dates or numbers from the text"],\n'
        '  "keywords": ["up to 8 important words or names that appear in the text"]\n'
        "}\n\n"
        f"Text:\n{text}"
    )


_MATH = re.compile(r"[=<>≤≥∝×÷^/±√∑∫]")
_SYMBOLS = re.compile(r"[A-Za-z]+|\d+(?:\.\d+)?")


def _formula_key(text: str) -> str:
    """Formula text with the differences that don't change its meaning removed:
    spacing, case, and how multiplication or powers are written (v^2 / v2)."""
    return re.sub(r"[\s*×·⋅^]", "", text).lower()


def _formula_in_text(formula: str, text: str) -> bool:
    """The formula must appear in the text as written (models readily invent
    plausible formulas, so having the same symbols somewhere is not enough)."""
    if not _MATH.search(formula) or len(formula) > 160 or len(_SYMBOLS.findall(formula)) < 2:
        return False
    return _formula_key(formula) in _formula_key(text)


class _Section:
    """One part of the document (a chapter, or a run of pages), with what is
    needed to check claims against it and find their pages."""

    def __init__(self, rows: list[dict], label: str = ""):
        self.rows = rows
        self.label = label  # "Chapter 3", or "" when the document has no chapters
        self.first, self.last = rows[0]["page"], rows[-1]["page"]
        self.full_text = "\n".join(r["text"] for r in rows)
        self.vectors = np.array([r["embedding"] for r in rows], dtype=float)
        self.words = content_words(self.full_text)
        self.chunk_words = [content_words(r["text"]) for r in rows]

    def locate(self, claims: list[str]) -> list[tuple[int, float]]:
        """(page, similarity) for each claim.

        The page is that of the chunk sharing the most of the claim's words (a
        claim usually restates its source closely); meaning (embedding
        similarity) decides only when the wording doesn't. The similarity is
        the best match anywhere in the section, used for grounding.
        """
        if not claims:
            return []
        sims = np.array(embeddings.embed_texts(claims), dtype=float) @ self.vectors.T
        located = []
        for i, claim in enumerate(claims):
            words = content_words(claim)
            overlap = [len(words & cw) / len(words) if words else 0.0 for cw in self.chunk_words]
            if max(overlap) >= 0.5:
                best = max(range(len(self.rows)), key=lambda j: (round(overlap[j], 2), sims[i, j]))
            else:
                best = int(sims[i].argmax())
            located.append((self.rows[best]["page"], float(sims[i].max())))
        return located

    def formula_page(self, formula: str) -> int | None:
        """Page of the chunk containing the formula as written."""
        key = _formula_key(formula)
        for row in self.rows:
            if key in _formula_key(row["text"]):
                return row["page"]
        return None


_CHAPTER = re.compile(r"^\s*(chapter|unit|lesson|module|part)\s+(\d{1,3}|[ivxlc]{1,6})\b", re.I)


def _sections(rows: list[dict]) -> list[_Section]:
    """The document split for key-point extraction.

    Documents with chapter headings ("Chapter 3", "Unit 2", ...) at the start
    of a chunk are split by chapter, combining neighbouring chapters when there
    are more than KEYPOINTS_MAX_SECTIONS. Other documents are split into equal
    runs of chunks.
    """
    starts = []
    for pos, row in enumerate(rows):
        match = _CHAPTER.match(row["text"])
        if match:
            word, number = match.group(1).capitalize(), match.group(2)
            starts.append((pos, word, number if number.isdigit() else number.upper()))
    if len(starts) >= 2:
        if starts[0][0] != 0:
            starts.insert(0, (0, "Introduction", ""))
        bounds = [s[0] for s in starts] + [len(rows)]
        chapters = list(range(len(starts)))
        sections = []
        for group in np.array_split(chapters, min(config.KEYPOINTS_MAX_SECTIONS, len(chapters))):
            first, last = starts[group[0]], starts[group[-1]]
            if len(group) == 1:
                label = f"{first[1]} {first[2]}".strip()
            else:
                label = f"{first[1]}s {first[2]}–{last[2]}" if first[1] == last[1] else f"{first[1]}–{last[1]} {last[2]}"
            group_rows = rows[bounds[group[0]]:bounds[group[-1] + 1]]
            sections.append(_Section(group_rows, label))
        return sections

    total = sum(len(r["text"]) for r in rows)
    n_sections = max(1, min(config.KEYPOINTS_MAX_SECTIONS, math.ceil(total / config.KEYPOINTS_SECTION_CHARS), len(rows)))
    size = math.ceil(len(rows) / n_sections)
    return [_Section(rows[i:i + size]) for i in range(0, len(rows), size)]


def _grounded(section: _Section, claim: str, similarity: float) -> bool:
    """Kept if it uses the document's own wording, or is close in meaning AND
    shares a good part of the wording (meaning alone lets plausible
    general knowledge through, e.g. a textbook definition the PDF never gives)."""
    wording = support(claim, section.words)
    return wording >= 0.6 or (similarity >= config.STUDY_MIN_SUPPORT and wording >= 0.4)


_AUXILIARY = re.compile(
    r"\b(is|are|was|were|be|been|has|have|had|can|cannot|could|will|would|may|might|must|should|does|do|did)\b",
    re.I,
)


def _is_statement(text: str) -> bool:
    """A sentence rather than a heading such as "Newton's first law of motion"."""
    words = text.split()
    if len(words) < 4:
        return False
    if _AUXILIARY.search(text):
        return True
    if len(words) >= 5 and text.rstrip().endswith("."):
        return True
    # "Friction converts ...", "Newton published ...": a verb right after the subject.
    return any(re.fullmatch(r"[a-z]+(?:ed|es|s)", w) and not w.endswith(("ss", "sis", "ics")) for w in words[1:2])


def _clean_section(section: _Section, data: dict) -> dict:
    def text_list(key):
        items = data.get(key) or []
        if not isinstance(items, list):
            items = [items]
        # Accept {"text": "..."}-style items too: use their first text value.
        flat = [next((v for v in x.values() if isinstance(v, str)), "") if isinstance(x, dict) else x for x in items]
        return [t for t in (_as_text(x) for x in flat) if 3 <= len(t) <= 400]

    # A point or fact is a statement; "Newton's first law of motion" is a heading.
    points = [t for t in text_list("points") if _is_statement(t)][:8]
    facts = [t for t in text_list("facts") if _is_statement(t)][:8]

    definitions = []
    for d in (data.get("definitions") or [])[:10]:
        if isinstance(d, dict):
            term, meaning = _as_text(d.get("term")), _as_text(d.get("definition"))
            # The defined term must actually appear in this part of the document.
            if term and meaning and len(term) <= 80 and term.lower() in section.full_text.lower():
                definitions.append((term, meaning))

    formulas = []
    for f in (data.get("formulas") or [])[:8]:
        if isinstance(f, dict):
            formula, meaning = _as_text(f.get("formula")), _as_text(f.get("meaning"))
        else:
            formula, meaning = _as_text(f), ""
        if formula and _formula_in_text(formula, section.full_text):
            formulas.append((formula, meaning))

    claims = points + facts + [f"{t}: {m}" for t, m in definitions] + [f"{f} {m}" for f, m in formulas]
    located = iter(section.locate(claims))

    kept_points = []
    for text in points:
        page, sim = next(located)
        if _grounded(section, text, sim):
            kept_points.append({"text": text, "page": page})
    kept_facts = []
    for text in facts:
        page, sim = next(located)
        if _grounded(section, text, sim) and not any(text.lower() == p["text"].lower() for p in kept_points):
            kept_facts.append({"text": text, "page": page})
    kept_definitions = []
    for term, meaning in definitions:
        page, sim = next(located)
        # The meaning itself must come from the text, not just mention the term.
        if _grounded(section, f"{term} {meaning}", sim) and support(meaning, section.words) >= 0.5:
            kept_definitions.append({"term": term, "definition": meaning, "page": page})
    kept_formulas = []
    for formula, meaning in formulas:
        page, _ = next(located)  # already verified against the text
        page = section.formula_page(formula) or page
        kept_formulas.append({"formula": formula, "description": meaning, "page": page})

    # "Chapter 3: Newton's Laws": the label comes from the document, the topic
    # from the model (minus any chapter number it repeated).
    topic = _CHAPTER.sub("", _as_text(data.get("topic"))).strip(" :.-–")
    if len(topic) > 90 or topic.lower() in ("", "topic", "summary", "notes"):
        topic = ""
    if section.label:
        title = f"{section.label}: {topic}" if topic else section.label
    else:
        title = topic or _pages_label(section.first, section.last).capitalize()
    return {
        "title": title,
        "pages": {"start": section.first, "end": section.last},
        "points": kept_points,
        "definitions": kept_definitions,
        "formulas": kept_formulas,
        "facts": kept_facts,
        "keywords": [k for k in text_list("keywords")[:12] if len(k) <= 60],
    }


def _keyword_pages(rows: list[dict], terms: list[str], limit: int = 24) -> list[dict]:
    """Keywords that really occur in the document, with every page they occur on."""
    result, seen = [], set()
    for term in terms:
        key = term.lower()
        if key in seen or len(key) < 3:
            continue
        pattern = re.compile(r"(?<![a-z0-9])" + re.escape(key) + r"(?![a-z0-9])")
        pages = sorted({r["page"] for r in rows if pattern.search(r["text"].lower())})
        if pages:
            seen.add(key)
            result.append({"term": term, "pages": pages})
    result.sort(key=lambda k: (-len(k["pages"]), k["term"].lower()))
    return result[:limit]


def extract_key_points(document_id: str) -> dict:
    """Revision notes for the whole document, organised by section.

    Raises vector_store.DocumentNotFound, gemini_client.AIError and StudyToolError.
    """
    rows = vector_store.all_chunks(document_id)
    if not rows:
        raise StudyToolError("This document has no text to extract key points from.")
    # Reference lists carry many titles in the subject's own words, which would
    # let general knowledge pass as "from the document".
    rows = [r for r in rows if not _is_reference_list(r["text"])] or rows
    sections = _sections(rows)

    results = []
    for section in sections:
        text = _representative_text(section.rows, config.KEYPOINTS_SECTION_CHARS)
        prompt = _keypoints_prompt(text, _pages_label(section.first, section.last))
        data = None
        for temperature in (0.2, 0.5):  # one retry if the JSON is unusable
            data = parse_json(call_model(
                prompt, json_mode=True, temperature=temperature, max_tokens=2048,
                read_timeout=config.STUDY_READ_TIMEOUT,
            ))
            if isinstance(data, dict):
                break
        if not isinstance(data, dict):
            logger.info("Key points: unparseable output for %s", _pages_label(section.first, section.last))
            continue
        cleaned = _clean_section(section, data)
        if cleaned["points"] or cleaned["definitions"] or cleaned["formulas"] or cleaned["facts"]:
            results.append(cleaned)

    if not results:
        raise StudyToolError(
            "The AI model couldn't extract key points that match this document. "
            "Please try again."
        )

    # Documents about one subject often get the same topic for every part
    # ("Photosynthesis" six times): tell repeated titles apart by their pages.
    seen_titles = Counter(s["title"].lower() for s in results)
    for s in results:
        if seen_titles[s["title"].lower()] > 1:
            s["title"] = f"{s['title']} ({_pages_label(s['pages']['start'], s['pages']['end'])})"

    terms = [k for s in results for k in s.pop("keywords")] + [d["term"] for s in results for d in s["definitions"]]
    return {
        "document_id": document_id,
        "sections": results,
        "keywords": _keyword_pages(rows, terms),
    }


_keypoints_cache: OrderedDict[str, dict] = OrderedDict()
_keypoints_locks: dict[str, threading.Lock] = {}
_cache_lock = threading.Lock()


def cached_key_points(document_id: str, refresh: bool = False) -> dict:
    """extract_key_points, remembered per document. Concurrent requests for the
    same document wait for one extraction instead of starting another."""
    vector_store.document_info(document_id)  # DocumentNotFound once deleted or expired
    with _cache_lock:
        lock = _keypoints_locks.setdefault(document_id, threading.Lock())
    with lock:
        with _cache_lock:
            if not refresh and document_id in _keypoints_cache:
                _keypoints_cache.move_to_end(document_id)
                return _keypoints_cache[document_id]
        result = extract_key_points(document_id)
        with _cache_lock:
            _keypoints_cache[document_id] = result
            while len(_keypoints_cache) > 32:
                _keypoints_cache.popitem(last=False)
        return result


def forget_document(document_id: str) -> None:
    with _cache_lock:
        _keypoints_cache.pop(document_id, None)
        _keypoints_locks.pop(document_id, None)
