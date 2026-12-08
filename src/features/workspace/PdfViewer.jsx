import { useEffect, useRef, useState } from "react";
import Icon from "../../components/Icon";
import { useToast } from "../../components/toastContext";
import { loadPdf, savePdf } from "../../lib/pdfStore";
import PdfReader from "./PdfReader";
import SelectionExplain from "../explain/SelectionExplain";

const VIEW_KEY = "studygen:pdf-view";

/**
 * Shows the original PDF from this browser's storage (saved at upload), in
 * one of two views: StudyGen's reader (pdf.js, where text can be selected
 * for AI Explain) or the browser's built-in viewer (with its own tools).
 * `page` + `jump` move the view when the student clicks a page reference.
 */
export default function PdfViewer({ doc, page, jump, onPage, onExplain }) {
  const toast = useToast();
  const [url, setUrl] = useState(null);
  const [state, setState] = useState("loading"); // loading | ready | missing
  const [reload, setReload] = useState(0);
  const [view, setView] = useState(() => localStorage.getItem(VIEW_KEY) === "browser" ? "browser" : "reader");
  const [visiblePage, setVisiblePage] = useState(page || 1);
  const attach = useRef(null);
  const preview = useRef(null);

  function chooseView(v) {
    setView(v);
    localStorage.setItem(VIEW_KEY, v);
  }

  useEffect(() => {
    let objectUrl = null;
    let cancelled = false;
    loadPdf(doc.id).then((blob) => {
      if (cancelled) return;
      if (blob) {
        objectUrl = URL.createObjectURL(blob);
        setUrl(objectUrl);
        setState("ready");
      } else {
        setUrl(null);
        setState("missing");
      }
    });
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [doc.id, reload]);

  async function attachFile(file) {
    if (!file) return;
    if (!file.name.toLowerCase().endsWith(".pdf")) {
      toast.error("That isn't a PDF");
      return;
    }
    await savePdf(doc.id, file);
    setReload((n) => n + 1);
    if (file.name !== doc.filename) toast.info("PDF attached", `Make sure it's the same file as ${doc.filename}.`);
  }

  if (state === "loading") {
    return (
      <div className="flex h-full flex-col gap-3 p-6">
        <div className="skeleton h-5 w-1/3" />
        <div className="skeleton flex-1 rounded-xl" />
      </div>
    );
  }

  if (state === "missing") {
    return (
      <div className="flex h-full flex-col">
        <div className="flex items-start gap-3 border-b border-line bg-surface px-5 py-4">
          <Icon name="info" className="mt-0.5 text-accent" />
          <div className="min-w-0 flex-1 text-sm">
            <p className="font-medium">The original PDF isn't saved in this browser</p>
            <p className="mt-0.5 text-muted">
              Chat and summaries still work. Attach the file to read it here.
            </p>
          </div>
          <button className="btn btn-secondary btn-sm" onClick={() => attach.current?.click()}>
            Attach PDF
          </button>
          <input
            ref={attach}
            type="file"
            accept="application/pdf,.pdf"
            className="hidden"
            onChange={(e) => attachFile(e.target.files?.[0])}
          />
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto p-5 sm:p-8">
          {doc.preview ? (
            <article ref={preview} className="relative mx-auto max-w-2xl rounded-xl border border-line bg-surface p-6 shadow-soft sm:p-8">
              {onExplain && <SelectionExplain hostRef={preview} onExplain={onExplain} />}
              <p className="eyebrow mb-4">Text preview</p>
              <p className="whitespace-pre-wrap text-[14px] leading-7 text-ink/85">{doc.preview}</p>
              {doc.previewTruncated && (
                <p className="mt-6 border-t border-line pt-4 text-[13px] text-subtle">
                  Preview of the first pages. Your questions search the whole document.
                </p>
              )}
            </article>
          ) : (
            <p className="text-center text-sm text-muted">No preview available.</p>
          )}
        </div>
      </div>
    );
  }

  return (
    <div className="flex h-full flex-col">
      <PageBar
        doc={doc}
        page={view === "reader" ? visiblePage : page || 1}
        onPage={onPage}
        url={url}
        view={view}
        onView={chooseView}
      />
      {view === "reader" ? (
        <div className="min-h-0 flex-1">
          <PdfReader url={url} page={page} jump={jump} onVisiblePage={setVisiblePage} onExplain={onExplain} />
        </div>
      ) : (
        <>
          <iframe
            // Changing the key reloads the viewer so it jumps to the requested page.
            key={`${page}-${jump}`}
            src={`${url}#page=${page || 1}&view=FitH`}
            title={`PDF: ${doc.filename}`}
            className="min-h-0 w-full flex-1 border-0 bg-sunken"
          />
          <div className="flex items-center justify-between border-t border-line px-4 py-2 text-[13px] text-muted lg:hidden">
            <span>Can't see the PDF on your phone?</span>
            <a href={url} target="_blank" rel="noreferrer" className="btn btn-ghost btn-sm text-accent">
              Open <Icon name="external" size={14} />
            </a>
          </div>
        </>
      )}
    </div>
  );
}

/**
 * Page controls above the viewer. In the reader, `page` is the page in view;
 * the browser's viewer doesn't report its scrolling, so there it is the page
 * StudyGen last opened.
 */
function PageBar({ doc, page, onPage, url, view, onView }) {
  const total = doc.pageCount || 0;
  const [draft, setDraft] = useState(String(page));
  const [shown, setShown] = useState(page);
  // Follow jumps made elsewhere (a citation, a quiz page link).
  if (shown !== page) {
    setShown(page);
    setDraft(String(page));
  }

  const go = (p) => {
    const n = Math.max(1, total ? Math.min(Math.round(p), total) : Math.round(p));
    setDraft(String(n));
    onPage?.(n);
  };

  return (
    <div className="flex shrink-0 items-center gap-1 border-b border-line bg-surface px-2 py-1.5 text-[13px] sm:px-3">
      <button
        type="button"
        onClick={() => go(page - 1)}
        disabled={page <= 1}
        className="btn btn-ghost btn-icon h-8 w-8"
        aria-label="Previous page"
        title="Previous page"
      >
        <Icon name="chevronLeft" size={17} />
      </button>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          const n = Number(draft);
          if (Number.isFinite(n) && n >= 1) go(n);
          else setDraft(String(page));
        }}
        className="flex items-center gap-1.5 text-muted"
      >
        <label htmlFor="pdf-page" className="hidden sm:inline">
          Page
        </label>
        <input
          id="pdf-page"
          inputMode="numeric"
          value={draft}
          onChange={(e) => setDraft(e.target.value.replace(/\D/g, "").slice(0, 5))}
          onBlur={() => setDraft(String(page))}
          onFocus={(e) => e.target.select()}
          aria-label={`Go to page, 1 to ${total}`}
          className="h-8 w-12 rounded-lg border border-line bg-bg text-center font-medium text-ink focus:border-accent/50 focus:outline-none focus:ring-4 focus:ring-accent/10"
        />
        {total > 0 && <span className="whitespace-nowrap">of {total}</span>}
      </form>
      <button
        type="button"
        onClick={() => go(page + 1)}
        disabled={total > 0 && page >= total}
        className="btn btn-ghost btn-icon h-8 w-8"
        aria-label="Next page"
        title="Next page"
      >
        <Icon name="chevronRight" size={17} />
      </button>
      <span className="min-w-0 flex-1" />
      <div className="flex gap-0.5 rounded-lg bg-sunken p-0.5" role="group" aria-label="PDF view">
        {[
          { id: "reader", label: "Select text", icon: "wand", title: "StudyGen reader: select text to explain it with AI" },
          { id: "browser", label: "Browser viewer", icon: "file", title: "Your browser's PDF viewer, with its own tools" },
        ].map((v) => (
          <button
            key={v.id}
            type="button"
            aria-pressed={view === v.id}
            onClick={() => onView(v.id)}
            title={v.title}
            className={`btn h-7 rounded-md px-2 text-xs ${view === v.id ? "bg-surface text-ink shadow-soft" : "text-muted hover:text-ink"}`}
          >
            <Icon name={v.icon} size={14} /> <span className="hidden xl:inline">{v.label}</span>
          </button>
        ))}
      </div>
      <a
        href={url}
        target="_blank"
        rel="noreferrer"
        className="btn btn-ghost btn-sm"
        title="Open the PDF in a new tab"
      >
        <Icon name="external" size={15} /> <span className="hidden sm:inline">Open</span>
      </a>
    </div>
  );
}
