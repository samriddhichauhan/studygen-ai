import { useCallback, useEffect, useMemo, useState } from "react";
import Icon from "../../components/Icon";
import { useToast } from "../../components/toastContext";
import { reviewFlashcard, setFlashcardBookmark } from "../../lib/study";

/**
 * Flip-through flashcards. `cards` come from the backend; changes (bookmark,
 * review) are saved there and passed up with onCardChange(card).
 * Grouped by topic (and by document when `showDocument` is set).
 */
export default function FlashcardDeck({ cards, onCardChange, onPage, showDocument = false, emptyText }) {
  const toast = useToast();
  const [topic, setTopic] = useState("all");
  const [index, setIndex] = useState(0);
  const [flipped, setFlipped] = useState(false);
  const [busy, setBusy] = useState(false);
  // Cards rated in this sitting: id -> "known" | "learning"
  const [session, setSession] = useState({});

  const topics = useMemo(() => {
    const counts = new Map();
    for (const c of cards) counts.set(c.topic, (counts.get(c.topic) || 0) + 1);
    return [...counts];
  }, [cards]);
  const deck = useMemo(() => (topic === "all" ? cards : cards.filter((c) => c.topic === topic)), [cards, topic]);
  const done = index >= deck.length;
  const card = deck[Math.min(index, deck.length - 1)];
  const reviewedEver = cards.filter((c) => c.review_count > 0).length;
  const ratedNow = Object.keys(session).length;

  // A topic that no longer has cards (e.g. after unbookmarking in revision mode).
  if (topic !== "all" && !topics.some(([t]) => t === topic)) setTopic("all");

  const go = useCallback(
    (to) => {
      setFlipped(false);
      setIndex(Math.max(0, Math.min(to, deck.length)));
    },
    [deck.length]
  );

  useEffect(() => {
    function onKey(e) {
      if (e.target.closest?.("input, textarea, select, [contenteditable]")) return;
      if (e.key === "ArrowRight") go(index + 1);
      else if (e.key === "ArrowLeft") go(index - 1);
      else if ((e.key === " " || e.key === "Enter") && !done && e.target === document.body) {
        e.preventDefault();
        setFlipped((f) => !f);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [go, index, done]);

  async function rate(result) {
    if (!card || busy) return;
    setBusy(true);
    try {
      const updated = await reviewFlashcard(card.id, result);
      onCardChange({ ...card, ...updated });
      setSession((s) => ({ ...s, [card.id]: result }));
      go(index + 1);
    } catch (err) {
      toast.error("Couldn't save your review", err.message);
    } finally {
      setBusy(false);
    }
  }

  async function toggleBookmark() {
    try {
      const updated = await setFlashcardBookmark(card.id, !card.bookmarked);
      onCardChange({ ...card, ...updated });
      toast.success(updated.bookmarked ? "Card saved for revision" : "Removed from saved cards");
    } catch (err) {
      toast.error("Couldn't update the card", err.message);
    }
  }

  function chooseTopic(t) {
    setTopic(t);
    setIndex(0);
    setFlipped(false);
  }

  if (!cards.length) {
    return <p className="py-10 text-center text-sm text-muted">{emptyText || "No flashcards yet."}</p>;
  }

  const learning = deck.filter((c) => session[c.id] === "learning");

  return (
    <div className="mx-auto max-w-2xl">
      {/* Topics */}
      {topics.length > 1 && (
        <div className="scrollbar-none -mx-1 mb-4 flex gap-1.5 overflow-x-auto px-1 pb-1" role="tablist" aria-label="Topics">
          {[["all", cards.length], ...topics].map(([t, n]) => (
            <button
              key={t}
              type="button"
              role="tab"
              aria-selected={topic === t}
              onClick={() => chooseTopic(t)}
              className={`chip shrink-0 py-1 transition ${topic === t ? "chip-accent" : "hover:border-accent/40 hover:text-ink"}`}
            >
              {t === "all" ? "All topics" : t} <span className="text-subtle">{n}</span>
            </button>
          ))}
        </div>
      )}

      {/* Progress */}
      <div className="mb-3 flex items-center justify-between gap-3 text-[13px] text-muted">
        <span>
          {done ? "Finished" : `Card ${index + 1} of ${deck.length}`}
          {showDocument && card && !done && <span className="text-subtle"> · {card.document_name}</span>}
        </span>
        <span title="Cards you've rated at least once, ever">
          {reviewedEver} of {cards.length} reviewed
          {ratedNow > 0 && <span className="text-subtle"> · {ratedNow} this session</span>}
        </span>
      </div>
      <div className="mb-5 h-1.5 overflow-hidden rounded-full bg-sunken" aria-hidden="true">
        <div
          className="h-full rounded-full transition-[width] duration-300"
          style={{ width: `${(Math.min(index, deck.length) / deck.length) * 100}%`, backgroundImage: "var(--gradient-accent)" }}
        />
      </div>

      {done ? (
        <DeckDone
          total={deck.length}
          known={deck.filter((c) => session[c.id] === "known").length}
          learning={learning.length}
          onRestart={() => go(0)}
        />
      ) : (
        <>
          <div className="flip-card h-72 sm:h-80" data-flipped={flipped}>
            <div className="flip-inner">
              <Face side="front" card={card} onFlip={() => setFlipped(true)} onBookmark={toggleBookmark} hidden={flipped} />
              <Face side="back" card={card} onFlip={() => setFlipped(false)} onBookmark={toggleBookmark} onPage={onPage} hidden={!flipped} />
            </div>
          </div>

          {/* Rating (after turning the card) */}
          <div className="mt-4 min-h-[44px]">
            {flipped ? (
              <div className="flex animate-fade-in flex-wrap justify-center gap-2">
                <button type="button" disabled={busy} onClick={() => rate("learning")} className="btn btn-secondary btn-md">
                  <Icon name="refresh" size={16} /> Still learning
                </button>
                <button type="button" disabled={busy} onClick={() => rate("known")} className="btn btn-primary btn-md">
                  <Icon name="check" size={16} strokeWidth={2.2} /> Got it
                </button>
              </div>
            ) : (
              <p className="pt-2.5 text-center text-[13px] text-subtle">
                Think of the answer, then turn the card. <span className="hidden sm:inline">Space turns it, ← → move.</span>
              </p>
            )}
          </div>

          <div className="mt-3 flex items-center justify-between">
            <button type="button" onClick={() => go(index - 1)} disabled={index === 0} className="btn btn-ghost btn-md">
              <Icon name="chevronLeft" size={17} /> Previous
            </button>
            <button type="button" onClick={() => go(index + 1)} className="btn btn-ghost btn-md">
              {index === deck.length - 1 ? "Finish" : "Next"} <Icon name="chevronRight" size={17} />
            </button>
          </div>
        </>
      )}
    </div>
  );
}

function Face({ side, card, onFlip, onBookmark, onPage, hidden }) {
  const back = side === "back";
  return (
    <div
      className={`flip-face ${back ? "flip-back" : ""} card flex flex-col overflow-hidden ${back ? "border-accent/30" : ""}`}
      aria-hidden={hidden}
    >
      <div className="flex items-center justify-between gap-2 px-5 pt-4">
        <span className="eyebrow truncate">{back ? "Answer" : card.topic}</span>
        <button
          type="button"
          tabIndex={hidden ? -1 : 0}
          onClick={onBookmark}
          aria-pressed={card.bookmarked}
          aria-label={card.bookmarked ? "Remove from saved cards" : "Save card for revision"}
          title={card.bookmarked ? "Remove from saved cards" : "Save for revision"}
          className={`grid h-8 w-8 place-items-center rounded-lg transition active:scale-90 ${
            card.bookmarked ? "text-accent" : "text-subtle hover:bg-sunken hover:text-ink"
          }`}
        >
          <Icon name="bookmark" size={17} fill={card.bookmarked ? "currentColor" : "none"} />
        </button>
      </div>
      <button
        type="button"
        tabIndex={hidden ? -1 : 0}
        onClick={onFlip}
        className="flex min-h-0 flex-1 items-center justify-center overflow-y-auto px-6 py-4 text-center"
        aria-label={back ? `Answer: ${card.back}. Turn back to the question` : `Question: ${card.front}. Turn the card`}
      >
        <span className={back ? "text-[16px] leading-7 text-ink/90" : "font-display text-xl font-semibold leading-snug sm:text-2xl"}>
          {back ? card.back : card.front}
        </span>
      </button>
      <div className="flex items-center justify-between gap-2 border-t border-line px-5 py-2.5 text-[12px] text-subtle">
        <span className="inline-flex items-center gap-1.5">
          <Icon name="flip" size={13} /> {back ? "Tap to see the question" : "Tap to turn"}
        </span>
        {back && card.page ? (
          <button
            type="button"
            tabIndex={hidden ? -1 : 0}
            onClick={() => onPage?.(card.page, card.document_id)}
            className="font-medium text-accent hover:underline"
          >
            Page {card.page}
          </button>
        ) : card.review_count > 0 ? (
          <span>
            Reviewed {card.review_count}× · {card.last_result === "known" ? "known" : "learning"}
          </span>
        ) : null}
      </div>
    </div>
  );
}

function DeckDone({ total, known, learning, onRestart }) {
  return (
    <div className="card animate-fade-up p-8 text-center">
      <span className="mx-auto grid h-12 w-12 place-items-center rounded-2xl bg-accent-soft text-accent">
        <Icon name="trophy" size={22} />
      </span>
      <h3 className="mt-4 text-xl font-semibold">You went through all {total} cards</h3>
      <p className="mt-1 text-muted">
        {known} known · {learning} still learning · {total - known - learning} not rated
      </p>
      <button type="button" onClick={onRestart} className="btn btn-primary btn-md mt-6">
        <Icon name="refresh" size={16} /> Go through them again
      </button>
    </div>
  );
}
