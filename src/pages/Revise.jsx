import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import Icon from "../components/Icon";
import FlashcardDeck from "../features/flashcards/FlashcardDeck";
import { fetchSavedFlashcards } from "../lib/study";

/** Revision mode: every bookmarked flashcard, across documents. */
export default function Revise() {
  const navigate = useNavigate();
  const [cards, setCards] = useState(null);
  const [error, setError] = useState("");
  const [docId, setDocId] = useState("");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let active = true;
    fetchSavedFlashcards()
      .then((list) => active && (setCards(list), setError("")))
      .catch((err) => active && setError(err.message));
    return () => {
      active = false;
    };
  }, [attempt]);
  const load = useCallback(() => {
    setError("");
    setAttempt((n) => n + 1);
  }, []);

  const docs = new Map((cards || []).map((c) => [c.document_id, c.document_name]));
  const shown = (cards || []).filter((c) => !docId || c.document_id === docId);

  // Unbookmarking a card removes it from revision.
  const onCardChange = (card) =>
    setCards((list) => (card.bookmarked ? list.map((c) => (c.id === card.id ? { ...c, ...card } : c)) : list.filter((c) => c.id !== card.id)));

  return (
    <div className="mx-auto max-w-3xl px-5 py-8 sm:px-8 sm:py-10">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="eyebrow">Revision</p>
          <h1 className="mt-1 text-3xl font-semibold">Saved flashcards</h1>
          <p className="mt-1.5 text-muted">Cards you bookmarked, from all your documents.</p>
        </div>
        {docs.size > 1 && (
          <select value={docId} onChange={(e) => setDocId(e.target.value)} className="input h-10 w-56 py-0" aria-label="Document">
            <option value="">All documents ({cards.length})</option>
            {[...docs].map(([id, name]) => (
              <option key={id} value={id}>{name}</option>
            ))}
          </select>
        )}
      </div>

      <div className="mt-8">
        {error ? (
          <div role="alert" className="rounded-2xl border border-danger/25 bg-danger/5 p-5">
            <p className="font-medium text-danger">Couldn't load your saved cards</p>
            <p className="mt-1 text-sm text-muted">{error}</p>
            <button type="button" onClick={load} className="btn btn-secondary btn-sm mt-3">
              <Icon name="refresh" size={14} /> Try again
            </button>
          </div>
        ) : cards === null ? (
          <div className="space-y-4" aria-busy="true">
            <div className="skeleton h-8 w-1/2" />
            <div className="skeleton h-72 rounded-2xl" />
          </div>
        ) : !cards.length ? (
          <div className="card flex flex-col items-center p-10 text-center">
            <span className="grid h-12 w-12 place-items-center rounded-2xl bg-accent-soft text-accent">
              <Icon name="bookmark" size={22} />
            </span>
            <h2 className="mt-4 text-lg font-semibold">No saved flashcards yet</h2>
            <p className="mt-1 max-w-md text-muted">Open a document's Flashcards tab and bookmark the cards you want to revise.</p>
            <Link to="/dashboard" className="btn btn-primary btn-md mt-5">
              <Icon name="grid" size={16} /> Go to your documents
            </Link>
          </div>
        ) : (
          <FlashcardDeck
            key={docId}
            cards={shown}
            showDocument
            onCardChange={onCardChange}
            onPage={(page, id) => navigate(`/study/${id}?page=${page}`)}
            emptyText="No saved cards left here."
          />
        )}
      </div>
    </div>
  );
}
