import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import Icon from "../../components/Icon";
import Elapsed from "../../components/Elapsed";
import { useToast } from "../../components/toastContext";
import FlashcardDeck from "./FlashcardDeck";
import { fetchFlashcards, generateFlashcards, inProgress, startedAt } from "../../lib/study";

const COUNTS = [10, 20, 30];

/** Flashcards tab: make a deck from the document, study it, revise saved cards. */
export default function FlashcardsPanel({ doc, onPage }) {
  const toast = useToast();
  const [cards, setCards] = useState(null); // null = loading
  const [loadError, setLoadError] = useState("");
  const [view, setView] = useState(() => (inProgress("flashcards", doc.id) ? "generating" : "deck")); // deck | setup | generating
  const [mode, setMode] = useState("all"); // all | saved
  const [count, setCount] = useState(10);
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);

  useEffect(() => {
    let active = true;
    fetchFlashcards(doc.id)
      .then((c) => active && (setCards(c), setLoadError("")))
      .catch((err) => active && setLoadError(err.message));
    return () => {
      active = false;
    };
  }, [doc.id, reload]);

  // A deck being made before the student left this tab: wait for it here too.
  useEffect(() => {
    const pending = inProgress("flashcards", doc.id);
    if (!pending) return;
    let active = true;
    pending
      .then((data) => active && (setCards(data.cards), setView("deck")))
      .catch((err) => active && (setError(err.message), setView("setup")));
    return () => {
      active = false;
    };
  }, [doc.id]);

  function generate() {
    setError("");
    setView("generating");
    generateFlashcards(doc.id, count)
      .then((data) => {
        setCards(data.cards);
        setMode("all");
        setView("deck");
        toast.success("Flashcards ready", `${data.generated} new cards from ${doc.filename}`);
      })
      .catch((err) => {
        setError(err.message);
        setView("setup");
      });
  }

  const update = (card) => setCards((cs) => cs.map((c) => (c.id === card.id ? { ...c, ...card } : c)));

  if (view === "generating") {
    return (
      <Centered>
        <span className="relative grid h-14 w-14 place-items-center rounded-2xl bg-accent-soft text-accent">
          <Icon name="cards" size={24} />
          <span className="absolute inset-0 animate-ping rounded-2xl bg-accent/10" />
        </span>
        <h2 className="mt-5 text-xl font-semibold">Writing your flashcards…</h2>
        <p className="mt-2 text-muted">
          One request per chapter or section, up to five. Each card is checked against the document.
        </p>
        <p className="mt-4 text-sm text-subtle">
          <Elapsed since={startedAt("flashcards", doc.id)} /> · You can keep reading or chatting.
        </p>
      </Centered>
    );
  }

  if (cards === null) {
    return loadError ? (
      <Centered>
        <Icon name="alert" size={24} className="text-danger" />
        <p className="mt-3 font-medium">Couldn't load your flashcards</p>
        <p className="mt-1 text-sm text-muted">{loadError}</p>
        <button type="button" className="btn btn-secondary btn-sm mt-4" onClick={() => setReload((n) => n + 1)}>
          <Icon name="refresh" size={15} /> Try again
        </button>
      </Centered>
    ) : (
      <div className="mx-auto max-w-2xl space-y-4 px-5 py-8" aria-busy="true">
        <div className="skeleton h-5 w-40" />
        <div className="skeleton h-72 rounded-2xl" />
        <div className="skeleton mx-auto h-9 w-56" />
      </div>
    );
  }

  const saved = cards.filter((c) => c.bookmarked);

  if (view === "setup" || cards.length === 0) {
    return (
      <Setup
        doc={doc}
        count={count}
        setCount={setCount}
        error={error}
        onGenerate={generate}
        hasDeck={cards.length > 0}
        savedCount={saved.length}
        onCancel={() => setView("deck")}
      />
    );
  }

  const shown = mode === "saved" ? saved : cards;
  return (
    <div className="px-5 py-6 sm:px-8 sm:py-8">
      <div className="mx-auto mb-5 flex max-w-2xl flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="flex items-center gap-2 text-lg font-semibold">
            <Icon name="cards" className="text-accent" /> Flashcards
          </h2>
          <p className="text-sm text-muted">
            {cards.length} cards · {cards.filter((c) => c.review_count > 0).length} reviewed · {saved.length} saved
          </p>
        </div>
        <div className="flex items-center gap-1">
          <div className="flex gap-1 rounded-xl bg-sunken p-1" role="tablist" aria-label="Cards to study">
            {[
              { id: "all", label: "All cards" },
              { id: "saved", label: `Revise saved (${saved.length})` },
            ].map((m) => (
              <button
                key={m.id}
                type="button"
                role="tab"
                aria-selected={mode === m.id}
                onClick={() => setMode(m.id)}
                className={`btn btn-sm ${mode === m.id ? "bg-surface text-ink shadow-soft" : "text-muted hover:text-ink"}`}
              >
                {m.label}
              </button>
            ))}
          </div>
          <button type="button" onClick={() => setView("setup")} className="btn btn-ghost btn-sm" title="Make a new deck">
            <Icon name="plus" size={15} /> <span className="hidden sm:inline">New deck</span>
          </button>
        </div>
      </div>

      <FlashcardDeck
        key={mode}
        cards={shown}
        onCardChange={update}
        onPage={onPage}
        emptyText="No saved cards yet. Tap the bookmark on any card to add it to your revision set."
      />

      <p className="mx-auto mt-8 max-w-2xl text-center text-[12px] text-subtle">
        Cards and your progress are saved by StudyGen.{" "}
        <Link to="/revise" className="font-medium text-accent hover:underline">
          Revise saved cards from all documents
        </Link>
      </p>
    </div>
  );
}

function Setup({ doc, count, setCount, error, onGenerate, hasDeck, savedCount, onCancel }) {
  return (
    <div className="mx-auto max-w-xl px-5 py-8 sm:px-8">
      <span className="grid h-12 w-12 place-items-center rounded-2xl bg-accent-soft text-accent">
        <Icon name="cards" size={22} />
      </span>
      <h2 className="mt-5 text-2xl font-semibold">{hasDeck ? "Make a new deck" : "Flashcards"}</h2>
      <p className="mt-2 text-muted">
        Questions on the front, answers on the back, organised by topic and checked against {doc.filename}.
      </p>

      {error && (
        <div role="alert" className="mt-5 flex items-start gap-2.5 rounded-xl border border-danger/25 bg-danger/5 px-4 py-3 text-sm">
          <Icon name="alert" size={16} className="mt-0.5 text-danger" />
          <p>{error}</p>
        </div>
      )}

      <fieldset className="mt-7">
        <legend className="text-sm font-semibold">How many cards?</legend>
        <div className="mt-2.5 grid grid-cols-3 gap-2">
          {COUNTS.map((n) => (
            <button
              key={n}
              type="button"
              aria-pressed={count === n}
              onClick={() => setCount(n)}
              className={`rounded-xl border px-4 py-3 text-center font-display text-xl font-semibold transition ${
                count === n ? "border-accent bg-accent-soft text-accent" : "border-line bg-surface hover:border-accent/40"
              }`}
            >
              {n}
            </button>
          ))}
        </div>
      </fieldset>

      {hasDeck && (
        <p className="mt-4 text-[13px] text-muted">
          The new deck replaces your current cards{savedCount ? `, except the ${savedCount} you saved` : ""}.
        </p>
      )}

      <div className="mt-7 flex flex-wrap gap-2">
        <button type="button" onClick={onGenerate} disabled={doc.expired} className="btn btn-primary btn-md">
          <Icon name="sparkles" size={16} /> Make {count} flashcards
        </button>
        {hasDeck && (
          <button type="button" onClick={onCancel} className="btn btn-ghost btn-md">
            Back to my cards
          </button>
        )}
      </div>
      <p className="mt-3 text-[12px] text-subtle">
        {doc.expired
          ? "This document expired from the server. Upload it again to make new cards."
          : "Usually takes under a minute and uses up to five requests from the free Gemini quota."}
      </p>
    </div>
  );
}

function Centered({ children }) {
  return <div className="mx-auto flex min-h-full max-w-md flex-col items-center justify-center px-6 py-12 text-center">{children}</div>;
}
