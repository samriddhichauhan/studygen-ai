"""Practice questions: multiple choice, true/false and short answer.

Built on the quiz pipeline: passages spread over the document, a few questions
per Gemini request, every question checked against its passage, and one extra
request per batch in which the model answers the multiple-choice and
true/false questions from the passage (questions it answers differently are
dropped). Short answers are graded locally, with no Gemini request, by
comparing the student's answer with the expected one (shared key words and
embedding similarity).
"""
import logging
import math
import random
import re

import numpy as np

import config
import embeddings
import vector_store
from flashcards import clean_topic
from gemini_client import call_model
from rag import PLAIN_TEXT, plain_math
from study_tools import (
    DIFFICULTY_RULES,
    TOPIC_RULE,
    StudyToolError,
    _as_text,
    _is_reference_list,
    _pages_label,
    _passages,
    _spread_order,
    check_question,
    complete_objects,
    content_words,
    parse_json,
    support,
)

logger = logging.getLogger("studygen")

TYPES = ("mcq", "true_false", "short")
_MODEL_TYPE = {"mcq": "multiple_choice", "true_false": "true_false", "short": "short_answer"}
_FROM_MODEL = {v: k for k, v in _MODEL_TYPE.items()} | {"mcq": "mcq", "multiple choice": "mcq", "tf": "true_false",
                                                       "true/false": "true_false", "short": "short"}
PER_CALL = 5

_SHAPES = {
    "mcq": '{"type": "multiple_choice", "question": "...", "correct_answer": "...", '
           '"wrong_answers": ["...", "...", "..."], "explanation": "...", "topic": "..."}',
    "true_false": '{"type": "true_false", "statement": "...", "answer": true, "explanation": "...", "topic": "..."}',
    "short": '{"type": "short_answer", "question": "...", "answer": "...", "explanation": "...", "topic": "..."}',
}


def plan_types(count: int, types: list[str]) -> dict[str, int]:
    """How many questions of each type: as even as possible, in the order given."""
    base, extra = divmod(count, len(types))
    return {t: base + (1 if i < extra else 0) for i, t in enumerate(types)}


def _prompt(passage: list[dict], wanted: dict[str, int], difficulty: str) -> str:
    pages = _pages_label(passage[0]["page"], passage[-1]["page"])
    text = "\n".join(r["text"] for r in passage)
    asks = [f"{n} {_MODEL_TYPE[t].replace('_', ' ')}" for t, n in wanted.items() if n]
    rules = [
        "- Every question must be answerable from the study text alone. Do not use outside knowledge.",
        '- "explanation" says in one or two sentences why the answer is right, citing the text.',
    ]
    if wanted.get("mcq"):
        rules.append('- multiple_choice: "wrong_answers" are exactly 3 believable answers that are FALSE according '
                     'to the text. Never "all of the above" or "none of the above". Answers under 15 words.')
    if wanted.get("true_false"):
        rules.append('- true_false: about half the statements should be false. A false statement changes one fact '
                     "of the text (a number, name, cause or result) so that the text clearly contradicts it; its "
                     "explanation says what the text actually says.")
    if wanted.get("short"):
        rules.append('- short_answer: the "answer" is what a student should write, under 15 words, taken from the text.')
    rules.append(f"- {PLAIN_TEXT}")
    shapes = ", ".join(_SHAPES[t] for t, n in wanted.items() if n)
    return (
        f"Write practice questions for a student: {', '.join(asks)}, using ONLY the study text below.\n"
        f"{DIFFICULTY_RULES[difficulty]}\n"
        "Rules:\n" + "\n".join(rules) + "\n"
        f"- {TOPIC_RULE}\n"
        '- The top-level "topic" names what the whole study text is about, in 2 to 6 words.\n'
        "Reply with JSON only, in exactly this shape:\n"
        f'{{"topic": "...", "questions": [{shapes}]}}\n\n'
        f"Study text ({pages}):\n{text}"
    )


def _best_sentence(passage: list[dict], words: set[str]) -> tuple[int, str]:
    """(page, sentence) of the passage sentence sharing the most words with `words`."""
    best_page, best_sentence, best_overlap = passage[0]["page"], "", -1
    for row in passage:
        for sentence in re.split(r"(?<=[.!?])\s+", row["text"]):
            overlap = len(words & content_words(sentence))
            if overlap > best_overlap:
                best_page, best_sentence, best_overlap = row["page"], sentence.strip(), overlap
    return best_page, best_sentence


def _explanation(raw_text: str, passage_words: set[str], sentence: str) -> str:
    text = plain_math(_as_text(raw_text))
    if len(text) < 25 or support(text, passage_words) < 0.4:
        return f'The text says: "{sentence}"' if sentence else ""
    return text


def _bool(value) -> bool | None:
    if isinstance(value, bool):
        return value
    text = _as_text(value).lower().strip(".")
    return {"true": True, "false": False, "t": True, "f": False, "yes": True, "no": False}.get(text)


def check_true_false(raw: dict, passage: list[dict]) -> tuple[dict | None, str]:
    statement = plain_math(_as_text(raw.get("statement") or raw.get("question")))
    answer = _bool(raw.get("answer", raw.get("correct_answer")))
    if not (10 <= len(statement) <= 300):
        return None, "statement missing or too long"
    if answer is None:
        return None, "answer is not true or false"
    passage_words = content_words(" ".join(r["text"] for r in passage))
    # True and false statements both reuse the text's wording (a false one changes one fact).
    if support(statement, passage_words) < 0.5:
        return None, "not based on the passage"
    page, sentence = _best_sentence(passage, content_words(statement))
    explanation = _explanation(raw.get("explanation"), passage_words, sentence)
    return {"type": "true_false", "question": statement, "answer": answer, "explanation": explanation, "page": page}, ""


def check_short(raw: dict, passage: list[dict]) -> tuple[dict | None, str]:
    question = plain_math(_as_text(raw.get("question")))
    answer = plain_math(_as_text(raw.get("answer") or raw.get("correct_answer")))
    if not (10 <= len(question) <= 300):
        return None, "question missing or too long"
    if not (1 <= len(answer) <= 200):
        return None, "answer missing or too long"
    passage_words = content_words(" ".join(r["text"] for r in passage))
    if support(f"{question} {answer}", passage_words) < 0.5:
        return None, "not based on the passage"
    if support(answer, passage_words) < 0.34 and not re.search(r"\d", answer):
        return None, "answer not supported by the passage"
    page, sentence = _best_sentence(passage, content_words(f"{question} {answer}"))
    explanation = _explanation(raw.get("explanation"), passage_words, sentence)
    return {"type": "short", "question": question, "answer": answer, "explanation": explanation, "page": page}, ""


def check_practice_question(raw, passage: list[dict], difficulty: str, rng: random.Random) -> tuple[dict | None, str]:
    if not isinstance(raw, dict):
        return None, "not an object"
    kind = _FROM_MODEL.get(_as_text(raw.get("type")).lower().replace("-", "_"))
    if kind is None:  # infer from the fields
        kind = "true_false" if "statement" in raw else "mcq" if ("wrong_answers" in raw or "options" in raw) else "short"
    if kind == "mcq":
        question, reason = check_question(raw, passage, difficulty, rng)
        if question:
            question = {"type": "mcq", **question}
            question["question"] = plain_math(question["question"])
            question["options"] = [plain_math(o) for o in question["options"]]
        return question, reason
    if kind == "true_false":
        return check_true_false(raw, passage)
    return check_short(raw, passage)


def _answer_words(q: dict) -> set[str]:
    if q["type"] == "mcq":
        return content_words(q["options"][q["answer"]])
    if q["type"] == "short":
        return content_words(q["answer"])
    return set()


def is_duplicate(q: dict, kept: list[dict]) -> bool:
    asked = content_words(q["question"])
    answer = _answer_words(q)
    for other in kept:
        other_asked = content_words(other["question"])
        if not asked or not other_asked:
            continue
        overlap = len(asked & other_asked) / len(asked | other_asked)
        if overlap > 0.7:
            return True
        if answer and answer == _answer_words(other) and overlap >= 0.4:
            return True
    return False


def _verify_prompt(items: list[dict], passage: list[dict]) -> str:
    text = "\n".join(r["text"] for r in passage)
    blocks = []
    for n, q in enumerate(items, start=1):
        if q["type"] == "mcq":
            options = "\n".join(f"{'ABCD'[i]}) {o}" for i, o in enumerate(q["options"]))
            blocks.append(f"Question {n}: {q['question']}\n{options}")
        else:
            blocks.append(f"Question {n} (true or false): {q['question']}")
    return (
        "Answer each question using ONLY the study text. Read the text carefully: it may say something is NOT "
        "the case.\n\n"
        f"Study text:\n{text}\n\n" + "\n\n".join(blocks) + "\n\n"
        'Reply with JSON only: {"answers": [...]}, one answer per question in order: the option letter (A-D) '
        'for multiple choice, or "true" / "false".'
    )


def verify(items: list[dict], passage: list[dict]) -> list[bool]:
    """One request: the model answers the multiple-choice and true/false items
    from the passage. False = it disagrees, so the question is dropped.
    Short-answer items are not sent (always True)."""
    checkable = [q for q in items if q["type"] in ("mcq", "true_false")]
    verdicts = {id(q): True for q in items}
    if not checkable:
        return [True] * len(items)
    output = call_model(
        _verify_prompt(checkable, passage), json_mode=True, temperature=0.0,
        max_tokens=20 * len(checkable) + 40, read_timeout=config.STUDY_READ_TIMEOUT,
    )
    data = parse_json(output)
    answers = data.get("answers") if isinstance(data, dict) else data
    if not isinstance(answers, list):
        answers = []
    for i, q in enumerate(checkable):
        reply = answers[i] if i < len(answers) else None
        if q["type"] == "mcq":
            match = re.match(r"\s*\(?([A-Da-d])\b", _as_text(reply))
            if match:
                verdicts[id(q)] = "ABCD".index(match.group(1).upper()) == q["answer"]
        else:
            value = _bool(reply)
            if value is not None:
                verdicts[id(q)] = value == q["answer"]
    return [verdicts[id(q)] for q in items]


def generate_practice(document_id: str, count: int, difficulty: str, types: list[str], seed: int | None = None) -> dict:
    """Raises vector_store.DocumentNotFound, gemini_client.AIError and StudyToolError."""
    rows = vector_store.all_chunks(document_id)
    if not rows:
        raise StudyToolError("This document has no text to make practice questions from.")
    rng = random.Random(seed)
    rows = [r for r in rows if not _is_reference_list(r["text"])] or rows
    target = plan_types(count, types)
    planned = math.ceil(count / PER_CALL)
    attempts = planned + max(2, planned)
    pool = _passages(rows, attempts, rng)
    order = _spread_order(len(pool))
    order = (order * math.ceil(attempts / len(order)))[:attempts]

    kept: list[dict] = []
    for position in order:
        have = {t: sum(1 for q in kept if q["type"] == t) for t in types}
        missing = {t: target[t] - have[t] for t in types if target[t] > have[t]}
        if not missing:
            break
        # Up to PER_CALL questions per request, taking from each missing type in turn.
        wanted = {t: 0 for t in missing}
        for _ in range(min(PER_CALL, sum(missing.values()))):
            t = max(missing, key=lambda k: missing[k] - wanted[k])
            wanted[t] += 1
        passage = pool[position]
        output = call_model(
            _prompt(passage, wanted, difficulty), json_mode=True, temperature=0.4,
            max_tokens=320 * sum(wanted.values()) + 200, read_timeout=config.STUDY_READ_TIMEOUT,
        )
        data = parse_json(output)
        raw_questions = data.get("questions") if isinstance(data, dict) else data
        if isinstance(raw_questions, dict):
            raw_questions = [raw_questions]
        if not isinstance(raw_questions, list):
            raw_questions = complete_objects(output, "type")
        pages = _pages_label(passage[0]["page"], passage[-1]["page"])
        topic = clean_topic(data.get("topic") if isinstance(data, dict) else "", pages.capitalize())

        candidates = []
        taken = {t: 0 for t in wanted}
        for raw in raw_questions or []:
            question, reason = check_practice_question(raw, passage, difficulty, rng)
            if question and question["type"] not in wanted:
                question, reason = None, f"type {question['type']} was not asked for"
            if question and taken[question["type"]] >= wanted[question["type"]]:
                question, reason = None, "more of this type than asked for"
            if question and is_duplicate(question, kept + candidates):
                question, reason = None, "duplicate of an earlier question"
            if question:
                taken[question["type"]] += 1
                own = clean_topic(raw.get("topic"), topic) if isinstance(raw, dict) else topic
                candidates.append({**question, "topic": own, "difficulty": difficulty})
            else:
                logger.info("Practice: rejected a question (%s): %.80s", reason, raw)
        for question, ok in zip(candidates, verify(candidates, passage)):
            if ok:
                kept.append(question)
            else:
                logger.info("Practice: rejected a question (answering it from the passage gave another answer): %.80s",
                            question["question"])

    if not kept:
        raise StudyToolError("The AI model couldn't write practice questions that match this document. Please try again.")
    kept.sort(key=lambda q: q["page"])
    for i, q in enumerate(kept, start=1):
        q["id"] = i
    logger.info("Practice: %d/%d %s questions (%s) for %s", len(kept), count, difficulty, ",".join(types), document_id)
    return {"document_id": document_id, "difficulty": difficulty, "types": types, "requested": count, "questions": kept}


# ---------------------------------------------------------------------------
# Short-answer grading (local, no Gemini request)
# ---------------------------------------------------------------------------
_NUMBER = re.compile(r"\d+(?:\.\d+)?")


def _stem(word: str) -> str:
    for suffix in ("ing", "ies", "es", "ed", "s"):
        if len(word) > len(suffix) + 3 and word.endswith(suffix):
            return word[: -len(suffix)]
    return word


def grade_short_answer(reference: str, answer: str) -> dict:
    """{"verdict": "correct" | "partial" | "incorrect", "score": 0-1}.

    Key words of the expected answer that the student used (recall) and the
    similarity of meaning (embeddings) decide; numbers in the expected answer
    must be present. Lenient on wording, since the student writes freely."""
    answer = " ".join(answer.split())
    if not answer:
        return {"verdict": "incorrect", "score": 0.0}
    ref_words = {_stem(w) for w in content_words(reference)}
    ans_words = {_stem(w) for w in content_words(answer)}
    recall = len(ref_words & ans_words) / len(ref_words) if ref_words else 0.0
    ref_vec, ans_vec = embeddings.embed_texts([reference, answer])
    similarity = float(np.dot(ref_vec, ans_vec))
    numbers = set(_NUMBER.findall(reference))
    missing_number = bool(numbers) and not numbers & set(_NUMBER.findall(answer))

    if missing_number:
        verdict = "partial" if recall >= 0.5 else "incorrect"
    elif recall >= 0.6 or similarity >= 0.8:
        verdict = "correct"
    elif recall >= 0.3 or similarity >= 0.6:
        verdict = "partial"
    else:
        verdict = "incorrect"
    score = round(max(recall, similarity) if verdict != "incorrect" else min(recall, similarity), 3)
    return {"verdict": verdict, "score": max(0.0, min(1.0, score))}
