import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import Icon from "../components/Icon";
import Dropzone from "../components/Dropzone";
import { useToast } from "../components/toastContext";
import { apiRequest } from "../api";
import { addFromServer, updateDocument, useDocument } from "../lib/library";
import { deleteDocument, isSummarizing, requestSummary } from "../lib/documents";
import { displayName, plural } from "../lib/format";
import PdfViewer from "../features/workspace/PdfViewer";
import SummaryPanel from "../features/workspace/SummaryPanel";
import ChatPanel from "../features/workspace/ChatPanel";
import QuizPanel from "../features/quiz/QuizPanel";
import KeyPointsPanel from "../features/keypoints/KeyPointsPanel";
import SavedPanel from "../features/saved/SavedPanel";
import { useSaved } from "../lib/saved";
import ExplainPanel from "../features/explain/ExplainPanel";
import FlashcardsPanel from "../features/flashcards/FlashcardsPanel";
import PracticePanel from "../features/practice/PracticePanel";

const TABS = [
  { id: "summary", label: "Summary", icon: "sparkles" },
  { id: "chat", label: "Chat", icon: "chat" },
  { id: "explain", label: "Explain", icon: "wand" },
  { id: "keypoints", label: "Key points", icon: "bulb" },
  { id: "flashcards", label: "Flashcards", icon: "cards" },
  { id: "quiz", label: "Quiz", icon: "quiz" },
  { id: "practice", label: "Practice", icon: "pencil" },
  { id: "saved", label: "Saved", icon: "bookmark" },
];

export default function Workspace() {
  const { id } = useParams();
  const doc = useDocument(id);
  const [lookup, setLookup] = useState(doc ? "known" : "loading"); // known | loading | missing | offline

  // Opening a document: confirm the server still has it (and learn about
  // documents this browser hasn't seen, e.g. an old bookmark).
  useEffect(() => {
    let cancelled = false;
    apiRequest(`/documents/${id}`)
      .then((info) => {
        if (cancelled) return;
        addFromServer(id, info);
        updateDocument(id, { expired: false });
        setLookup("known");
      })
      .catch((err) => {
        if (cancelled) return;
        if (err.status === 404) {
          updateDocument(id, { expired: true });
          setLookup((s) => (s === "known" ? s : "missing"));
        } else {
          setLookup((s) => (s === "known" ? s : "offline"));
        }
      });
    updateDocument(id, { lastOpenedAt: Date.now() });
    return () => {
      cancelled = true;
    };
  }, [id]);

  if (!doc) {
    if (lookup === "loading") return <WorkspaceSkeleton />;
    return <Unavailable offline={lookup === "offline"} />;
  }
  return <StudyView key={doc.id} doc={doc} />;
}

function StudyView({ doc }) {
  const navigate = useNavigate();
  const toast = useToast();
  const [params, setParams] = useSearchParams();
  const tab = TABS.some((t) => t.id === params.get("tab")) ? params.get("tab") : "summary";
  const [pdfOpen, setPdfOpen] = useState(true); // desktop
  const [mobileView, setMobileView] = useState("study"); // mobile: document | study
  // A link can open the document at a page (?page=N, e.g. from the Progress page).
  const [page, setPage] = useState(() => Math.max(1, Number(params.get("page")) || 1));
  const [jump, setJump] = useState(() => (params.get("page") ? 1 : 0));
  const [summarizing, setSummarizing] = useState(isSummarizing(doc.id));
  const [explainRequest, setExplainRequest] = useState(null);
  const savedCount = useSaved(doc.id).length;
  const tabBar = useRef(null);

  // Keep the active tab visible in the scrolling tab bar (phones, narrow panes).
  useEffect(() => {
    tabBar.current?.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [tab]);

  useEffect(() => {
    document.title = `${displayName(doc)} · StudyGen`;
  }, [doc]);

  const setTab = useCallback(
    (t) => setParams((p) => {
      const next = new URLSearchParams(p);
      next.set("tab", t);
      return next;
    }, { replace: true }),
    [setParams]
  );

  const summarize = useCallback(() => {
    setSummarizing(true);
    requestSummary(doc.id)
      .then(() => toast.success("Summary ready", displayName(doc)))
      .catch(() => {})
      .finally(() => setSummarizing(false));
  }, [doc, toast]);

  // Generate the summary automatically the first time a document is opened.
  useEffect(() => {
    if (isSummarizing(doc.id)) {
      requestSummary(doc.id).catch(() => {}).finally(() => setSummarizing(false));
    } else if (!doc.summary && !doc.summaryError && !doc.expired) {
      summarize();
    }
    // Only when the document changes; retries are user-initiated.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [doc.id]);

  const goToPage = useCallback((p) => {
    setPage(p);
    setJump((j) => j + 1);
    setPdfOpen(true);
    setMobileView("document");
  }, []);

  // Text selected in the PDF: open the Explain tab with it.
  const explain = useCallback(
    ({ text, page: p }) => {
      setExplainRequest({ id: Date.now(), text, page: p });
      setTab("explain");
      setMobileView("study");
    },
    [setTab]
  );

  async function remove() {
    try {
      await deleteDocument(doc.id);
      toast.success("Document deleted", displayName(doc));
      navigate("/dashboard");
    } catch (err) {
      toast.error("Couldn't delete", err.message);
    }
  }

  return (
    <div className="flex h-full flex-col">
      {/* Header */}
      <header className="flex shrink-0 items-center gap-3 border-b border-line bg-bg px-4 py-3 sm:px-5">
        <Link to="/dashboard" className="btn btn-ghost btn-icon" aria-label="Back to dashboard" title="Dashboard">
          <Icon name="chevronLeft" />
        </Link>
        <div className="min-w-0 flex-1">
          <h1 className="truncate text-[15px] font-semibold sm:text-base">{displayName(doc)}</h1>
          <p className="truncate text-[12px] text-subtle">
            {plural(doc.pageCount, "page")}
            {doc.expired ? " · expired, upload again to chat" : summarizing ? " · writing summary…" : ""}
          </p>
        </div>
        <button
          type="button"
          onClick={() => setPdfOpen((o) => !o)}
          className="btn btn-ghost btn-sm hidden lg:inline-flex"
          aria-pressed={pdfOpen}
          title={pdfOpen ? "Hide PDF" : "Show PDF"}
        >
          <Icon name="panel" size={16} /> {pdfOpen ? "Hide PDF" : "Show PDF"}
        </button>
        <DeleteButton onConfirm={remove} />
      </header>

      {/* Mobile switch between the document and the study tools */}
      <div className="flex shrink-0 gap-1 border-b border-line bg-bg p-2 lg:hidden">
        {[
          { id: "document", label: "Document", icon: "file" },
          { id: "study", label: "Study", icon: "sparkles" },
        ].map((v) => (
          <button
            key={v.id}
            type="button"
            onClick={() => setMobileView(v.id)}
            className={`btn btn-sm flex-1 ${mobileView === v.id ? "bg-surface text-ink shadow-soft" : "text-muted"}`}
            aria-pressed={mobileView === v.id}
          >
            <Icon name={v.icon} size={15} /> {v.label}
          </button>
        ))}
      </div>

      <div className="flex min-h-0 flex-1">
        {/* PDF */}
        <section
          aria-label="Document"
          className={`min-w-0 flex-1 border-line bg-sunken/50 lg:border-r ${
            mobileView === "document" ? "block" : "hidden"
          } ${pdfOpen ? "lg:block" : "lg:hidden"}`}
        >
          <PdfViewer doc={doc} page={page} jump={jump} onPage={goToPage} onExplain={doc.expired ? undefined : explain} />
        </section>

        {/* Study tools */}
        <section
          aria-label="Study tools"
          className={`min-w-0 flex-1 flex-col bg-bg ${mobileView === "study" ? "flex" : "hidden"} lg:flex ${
            pdfOpen ? "lg:max-w-[min(50%,760px)]" : ""
          }`}
        >
          <div className="shrink-0 border-b border-line px-3 sm:px-5">
            <nav
              ref={tabBar}
              className="scrollbar-none -mb-px flex gap-1 overflow-x-auto"
              role="tablist"
              aria-label="Study tools"
              onKeyDown={(e) => {
                // Arrow keys, Home and End move between tabs (the ARIA tabs pattern).
                const i = TABS.findIndex((t) => t.id === tab);
                const next = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: TABS.length - 1 }[e.key];
                if (next === undefined) return;
                e.preventDefault();
                const target = TABS[(next + TABS.length) % TABS.length].id;
                setTab(target);
                requestAnimationFrame(() => document.getElementById(`tab-${target}`)?.focus());
              }}
            >
              {TABS.map((t) => (
                <button
                  key={t.id}
                  type="button"
                  role="tab"
                  id={`tab-${t.id}`}
                  aria-controls="study-panel"
                  tabIndex={tab === t.id ? 0 : -1}
                  aria-selected={tab === t.id}
                  onClick={() => setTab(t.id)}
                  className={`flex shrink-0 items-center gap-2 border-b-2 px-3 py-3 text-sm font-medium transition ${
                    tab === t.id ? "border-accent text-ink" : "border-transparent text-muted hover:text-ink"
                  }`}
                >
                  <Icon name={t.icon} size={16} className={tab === t.id ? "text-accent" : ""} />
                  {t.label}
                  {t.id === "saved" && savedCount > 0 && (
                    <span className="min-w-[20px] rounded-full bg-accent-soft px-1.5 text-center text-[11px] font-semibold leading-5 text-accent">
                      {savedCount}
                    </span>
                  )}
                </button>
              ))}
            </nav>
          </div>
          <div key={tab} className="min-h-0 flex-1 animate-fade-in overflow-y-auto" role="tabpanel" id="study-panel" aria-labelledby={`tab-${tab}`}>
            {tab === "summary" && (
              <SummaryPanel doc={doc} loading={summarizing} onRetry={summarize} onPage={goToPage} onAsk={() => setTab("chat")} />
            )}
            {tab === "chat" && <ChatPanel doc={doc} onPage={goToPage} />}
            {tab === "explain" && <ExplainPanel doc={doc} request={explainRequest} onPage={goToPage} />}
            {tab === "flashcards" && <FlashcardsPanel doc={doc} onPage={goToPage} />}
            {tab === "practice" && <PracticePanel doc={doc} onPage={goToPage} />}
            {tab === "quiz" && <QuizPanel doc={doc} onPage={goToPage} />}
            {tab === "keypoints" && <KeyPointsPanel doc={doc} onPage={goToPage} />}
            {tab === "saved" && <SavedPanel doc={doc} onPage={goToPage} onOpenTab={setTab} />}
          </div>
        </section>
      </div>
    </div>
  );
}

function DeleteButton({ onConfirm }) {
  const [confirming, setConfirming] = useState(false);
  useEffect(() => {
    if (!confirming) return;
    const t = setTimeout(() => setConfirming(false), 3500);
    return () => clearTimeout(t);
  }, [confirming]);

  return confirming ? (
    <button type="button" onClick={onConfirm} className="btn btn-sm bg-danger text-white hover:brightness-110">
      Delete document?
    </button>
  ) : (
    <button type="button" onClick={() => setConfirming(true)} className="btn btn-ghost btn-icon" aria-label="Delete document" title="Delete document">
      <Icon name="trash" size={17} />
    </button>
  );
}

function WorkspaceSkeleton() {
  return (
    <div className="flex h-full flex-col" aria-busy="true">
      <div className="flex items-center gap-3 border-b border-line px-5 py-4">
        <div className="skeleton h-8 w-8 rounded-lg" />
        <div className="skeleton h-4 w-48" />
      </div>
      <div className="grid flex-1 gap-6 p-6 lg:grid-cols-2">
        <div className="skeleton hidden rounded-2xl lg:block" />
        <div className="space-y-3">
          <div className="skeleton h-8 w-64" />
          <div className="skeleton h-4 w-full" />
          <div className="skeleton h-4 w-5/6" />
          <div className="skeleton h-4 w-4/6" />
        </div>
      </div>
    </div>
  );
}

function Unavailable({ offline }) {
  return (
    <div className="mx-auto flex min-h-full max-w-lg flex-col justify-center px-5 py-12 text-center">
      <span className="mx-auto grid h-14 w-14 place-items-center rounded-2xl bg-sunken text-muted">
        <Icon name={offline ? "alert" : "file"} size={24} />
      </span>
      <h1 className="mt-5 text-2xl font-semibold">
        {offline ? "Can't reach the StudyGen server" : "This document isn't available"}
      </h1>
      <p className="mt-2 text-muted">
        {offline
          ? "Start the backend and refresh this page."
          : "It may have expired (documents are cleared after 24 hours) or been deleted. Upload the PDF again to keep studying."}
      </p>
      {!offline && <Dropzone size="sm" className="mt-8 text-left" />}
      <Link to="/dashboard" className="btn btn-ghost btn-md mx-auto mt-4">
        Back to dashboard
      </Link>
    </div>
  );
}
