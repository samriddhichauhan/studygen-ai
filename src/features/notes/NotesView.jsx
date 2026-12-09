import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import Icon from "../../components/Icon";
import { useToast } from "../../components/toastContext";
import CopyButton from "../workspace/CopyButton";
import SaveButton from "../saved/SaveButton";
import { Markdown } from "../../lib/markdown";
import { headingId } from "../../lib/headingId";
import { savedId } from "../../lib/saved";
import { timeAgo } from "../../lib/format";
import { regenerateSection, regeneratingSections, saveEdit } from "./notesStore";
import {
  downloadDocx,
  downloadMarkdown,
  fileBase,
  noteParts,
  notesMarkdown,
  notesTitle,
  partHeading,
  stripPages,
  topicsOf,
} from "./notesDocument";

const anchor = (key) => `notes-${key}-`;
const pagesText = (pages) => (pages.length === 1 ? `page ${pages[0]}` : `pages ${pagesRuns(pages)}`);

function pagesRuns(pages) {
  const runs = [];
  let start = pages[0];
  pages.forEach((p, i) => {
    if (pages[i + 1] !== p + 1) {
      runs.push(start === p ? `${p}` : `${start}–${p}`);
      start = pages[i + 1];
    }
  });
  return runs.join(", ");
}

/**
 * Notes as a document: coverage summary, contents, then each section (which
 * can be edited, copied or written again), exam preparation and the report.
 * `partial` shows the sections written so far while the rest are being written.
 */
export default function NotesView({ doc, mode, entry, onPage, partial = false, onRegenerateAll }) {
  const toast = useToast();
  const { notes, edits } = entry;
  const parts = useMemo(() => noteParts(notes, edits), [notes, edits]);
  const title = notesTitle(doc, mode);
  const fullText = useMemo(() => (partial ? "" : notesMarkdown(notes, edits, { title, mode })), [partial, notes, edits, title, mode]);
  const busy = regeneratingSections(doc.id, mode);
  const [showToc, setShowToc] = useState(true);
  const [printing, setPrinting] = useState(false);
  const stopPrinting = useCallback(() => setPrinting(false), []);

  function go(id) {
    document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function regenerate(part) {
    if (part.edited && !window.confirm("Writing this section again replaces your edits to it. Continue?")) return;
    regenerateSection(doc.id, mode, part.index)
      .then(() => toast.success("Section rewritten", stripPages(partHeading(part))))
      .catch((err) => toast.error("Couldn't rewrite the section", err.message));
  }

  return (
    <div className="mt-5">
      {!partial && (
        <Toolbar
          doc={doc}
          title={title}
          fullText={fullText}
          showToc={showToc}
          onToggleToc={() => setShowToc((v) => !v)}
          onPrint={() => setPrinting(true)}
          onRegenerateAll={onRegenerateAll}
        />
      )}

      {!partial && notes.report && <Coverage report={notes.report} onDetails={() => go(`notes-part-report`)} onRetry={(i) => regenerate(parts[i])} />}

      {showToc && parts.length > 1 && <Contents parts={parts} onGo={go} />}

      <div className="mt-4 space-y-4">
        {parts.map((part) => (
          <Part
            key={part.key}
            doc={doc}
            mode={mode}
            part={part}
            section={part.kind === "section" ? notes.sections[part.index] : null}
            onPage={onPage}
            readOnly={partial}
            busy={busy.has(part.index)}
            onRegenerate={() => regenerate(part)}
          />
        ))}
      </div>

      {!partial && (
        <p className="mt-6 text-center text-[12px] text-subtle">
          {notes.generated_at ? `Made ${timeAgo(notes.generated_at * 1000)}. ` : ""}Text marked{" "}
          <span className="ai-label">AI explanation</span> is not from the PDF; everything else is, with its page.
        </p>
      )}

      {printing && <PrintView title={title} notes={notes} edits={edits} mode={mode} onDone={stopPrinting} />}
    </div>
  );
}

function Toolbar({ doc, title, fullText, showToc, onToggleToc, onPrint, onRegenerateAll }) {
  const toast = useToast();
  const [menu, setMenu] = useState(false);
  const [saving, setSaving] = useState(false);
  const ref = useRef(null);

  useEffect(() => {
    if (!menu) return;
    const close = (e) => !ref.current?.contains(e.target) && setMenu(false);
    const esc = (e) => e.key === "Escape" && setMenu(false);
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", esc);
    };
  }, [menu]);

  async function word() {
    setMenu(false);
    setSaving(true);
    try {
      await downloadDocx(fullText, title);
    } catch (err) {
      toast.error("Couldn't make the Word file", err.message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="sticky top-0 z-10 -mx-1 flex flex-wrap items-center justify-between gap-2 bg-bg/90 px-1 py-2 backdrop-blur">
      <button type="button" className="btn btn-ghost btn-sm" onClick={onToggleToc} aria-pressed={showToc}>
        <Icon name="layers" size={15} /> Contents
      </button>
      <div className="flex flex-wrap items-center gap-1">
        <CopyButton text={fullText} label="Copy all" />
        <div className="relative" ref={ref}>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            aria-haspopup="menu"
            aria-expanded={menu}
            onClick={() => setMenu((v) => !v)}
            disabled={saving}
          >
            <Icon name={saving ? "clock" : "file"} size={15} /> {saving ? "Preparing…" : "Download"}
            <Icon name="chevronDown" size={14} />
          </button>
          {menu && (
            <div role="menu" className="card absolute right-0 top-10 z-20 w-56 p-1.5 shadow-lift">
              <MenuItem icon="file" label="Word document (.docx)" hint="Editable, formatting kept" onClick={word} />
              <MenuItem
                icon="file"
                label="PDF"
                hint="Opens the print dialog: choose Save as PDF"
                onClick={() => {
                  setMenu(false);
                  onPrint();
                }}
              />
              <MenuItem
                icon="copy"
                label="Markdown (.md)"
                hint="For note apps and editors"
                onClick={() => {
                  setMenu(false);
                  downloadMarkdown(fullText, title);
                }}
              />
            </div>
          )}
        </div>
        {!doc.expired && onRegenerateAll && (
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            title="Write all the notes again (replaces your edits)"
            onClick={() => window.confirm("Write all the notes again? Your edits will be replaced.") && onRegenerateAll()}
          >
            <Icon name="refresh" size={15} /> Redo all
          </button>
        )}
      </div>
    </div>
  );
}

function MenuItem({ icon, label, hint, onClick }) {
  return (
    <button type="button" role="menuitem" onClick={onClick} className="flex w-full items-start gap-2.5 rounded-lg px-2.5 py-2 text-left hover:bg-sunken">
      <Icon name={icon} size={15} className="mt-0.5 text-accent" />
      <span>
        <span className="block text-[13.5px] font-medium">{label}</span>
        <span className="block text-[12px] text-subtle">{hint}</span>
      </span>
    </button>
  );
}

function Coverage({ report, onDetails, onRetry }) {
  const processed = report.pages_processed.length;
  const skipped = report.pages_skipped || [];
  const facts = [
    `${processed} of ${report.page_count} pages in the notes`,
    skipped.length ? `${pagesText(skipped.map((s) => s.page))} left out (${skipped[0].reason})` : null,
    report.pages_without_text?.length ? `${pagesText(report.pages_without_text)} without readable text` : null,
    report.ai_marked ? `${report.ai_marked} AI addition${report.ai_marked === 1 ? "" : "s"} labelled` : null,
  ].filter(Boolean);
  return (
    <div className="mt-2">
      <div className="flex flex-wrap items-center gap-1.5 text-[12.5px]">
        {facts.map((f) => (
          <span key={f} className="chip">
            {f}
          </span>
        ))}
        <button type="button" onClick={onDetails} className="px-1 text-[12.5px] font-medium text-accent hover:underline">
          Details
        </button>
      </div>
      {report.failed_sections?.length > 0 && (
        <div role="alert" className="mt-3 rounded-xl border border-danger/25 bg-danger/5 px-4 py-3 text-sm">
          <p className="font-medium text-danger">
            {pagesText(report.pages_failed).replace(/^./, (c) => c.toUpperCase())} could not be turned into notes
          </p>
          <ul className="mt-1.5 space-y-1.5">
            {report.failed_sections.map((f) => (
              <li key={f.index} className="flex flex-wrap items-center justify-between gap-2 text-muted">
                <span>
                  Section {f.index + 1} ({f.pages.start === f.pages.end ? `p. ${f.pages.start}` : `pp. ${f.pages.start}–${f.pages.end}`}): {f.error}
                </span>
                <button type="button" className="btn btn-secondary btn-sm" onClick={() => onRetry(f.index)}>
                  <Icon name="refresh" size={14} /> Retry
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

function Contents({ parts, onGo }) {
  return (
    <nav aria-label="Contents" className="card mt-4 px-5 py-4">
      <h3 className="text-[12px] font-semibold uppercase tracking-[0.1em] text-subtle">Contents</h3>
      <ol className="mt-2 space-y-1.5 text-[14px]">
        {parts.map((p, i) => {
          const topics = p.kind === "section" ? topicsOf(p.markdown) : [];
          return (
            <li key={p.key}>
              <button type="button" onClick={() => onGo(`notes-part-${p.key}`)} className="flex w-full items-baseline gap-2 text-left hover:text-accent">
                <span className="w-5 shrink-0 text-right tabular-nums text-subtle">{i + 1}.</span>
                <span className={`font-medium ${p.status === "failed" ? "text-danger" : ""}`}>{stripPages(partHeading(p)).replace(/^\d+\.\s+/, "")}</span>
                {p.pages && (
                  <span className="ml-auto shrink-0 text-[12px] text-subtle">
                    {p.pages.start === p.pages.end ? `p. ${p.pages.start}` : `pp. ${p.pages.start}–${p.pages.end}`}
                  </span>
                )}
              </button>
              {topics.length > 0 && (
                <ul className="ml-7 mt-1 space-y-0.5">
                  {topics.map((t) => (
                    <li key={t}>
                      <button
                        type="button"
                        onClick={() => onGo(headingId(anchor(p.key), t))}
                        className="text-left text-[13px] text-muted hover:text-accent"
                      >
                        {stripPages(t)}
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}

function Part({ doc, mode, part, section, onPage, readOnly, busy, onRegenerate }) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const toast = useToast();
  const failed = part.status === "failed";

  function startEdit() {
    setDraft(part.markdown);
    setEditing(true);
  }

  function save() {
    if (!saveEdit(doc.id, mode, part.key, draft)) toast.info("Saved for this session", "The browser's storage is full, so the edit will be lost on reload.");
    setEditing(false);
  }

  function restore() {
    if (!window.confirm("Discard your edits to this section and show the AI-written version?")) return;
    saveEdit(doc.id, mode, part.key, null);
    setEditing(false);
  }

  return (
    <section id={`notes-part-${part.key}`} className={`card scroll-mt-14 overflow-hidden ${failed ? "border-danger/30" : ""}`} aria-busy={busy}>
      {!readOnly && (
        <div className="flex flex-wrap items-center justify-end gap-1 border-b border-line bg-sunken/40 px-3 py-1.5">
          {part.edited && !editing && <span className="chip mr-auto text-[11.5px]">Edited by you</span>}
          {editing ? (
            <>
              {part.edited && (
                <button type="button" className="btn btn-ghost btn-sm mr-auto" onClick={restore}>
                  Restore AI version
                </button>
              )}
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => setEditing(false)}>
                Cancel
              </button>
              <button type="button" className="btn btn-primary btn-sm" onClick={save}>
                <Icon name="check" size={15} /> Save
              </button>
            </>
          ) : (
            <>
              {!failed && (
                <button type="button" className="btn btn-ghost btn-sm" onClick={startEdit} disabled={busy}>
                  <Icon name="pencil" size={14} /> Edit
                </button>
              )}
              {!failed && <CopyButton text={part.markdown} label="Copy" />}
              {part.kind === "section" && !doc.expired && (
                <button
                  type="button"
                  className={`btn btn-sm ${failed ? "btn-secondary" : "btn-ghost"}`}
                  onClick={onRegenerate}
                  disabled={busy}
                  title="Write this section again from its pages"
                >
                  <Icon name="refresh" size={14} className={busy ? "animate-spin" : ""} /> {busy ? "Writing…" : failed ? "Retry" : "Regenerate"}
                </button>
              )}
            </>
          )}
        </div>
      )}
      <div className={`px-5 py-5 sm:px-6 ${busy ? "opacity-50" : ""}`}>
        {editing ? (
          <div>
            <label htmlFor={`edit-${part.key}`} className="mb-2 block text-[12.5px] text-muted">
              Markdown: <code>##</code> headings, <code>-</code> bullets, <code>**bold**</code>, <code>| tables |</code>, <code>&gt;</code> call-outs.
            </label>
            <textarea
              id={`edit-${part.key}`}
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              rows={Math.min(40, Math.max(12, draft.split("\n").length + 2))}
              className="input w-full resize-y py-3 font-mono text-[13px] leading-6"
              spellCheck
            />
          </div>
        ) : (
          <Markdown text={part.markdown} onPage={onPage} rich idPrefix={anchor(part.key)} />
        )}
        {!editing && !readOnly && section?.status === "ok" && <Bookmarks docId={doc.id} section={section} />}
      </div>
    </section>
  );
}

/** Definitions and formulas of a section, to bookmark for revision (they appear in Saved). */
function Bookmarks({ docId, section }) {
  const items = [
    ...section.definitions
      .filter((d) => !d.ai)
      .map((d) => ({ label: d.term, item: { id: savedId("definition", `${d.term}: ${d.definition}`), kind: "definition", text: `${d.term}: ${d.definition}`, page: d.page, title: section.title, term: d.term } })),
    ...section.formulas
      .filter((f) => !f.ai)
      .map((f) => ({ label: f.formula, item: { id: savedId("formula", `${f.formula}: ${f.meaning}`), kind: "formula", text: `${f.formula}: ${f.meaning}`, page: f.page, title: section.title, formula: f.formula } })),
  ];
  if (!items.length) return null;
  return (
    <div className="mt-5 border-t border-line pt-3">
      <p className="text-[12px] font-semibold uppercase tracking-[0.08em] text-subtle">Bookmark for revision</p>
      <div className="mt-2 flex flex-wrap gap-1.5">
        {items.map(({ label, item }) => (
          <span key={item.id} className="chip max-w-full gap-0.5 py-0 pl-2.5 pr-0.5">
            <span className={`truncate ${item.kind === "formula" ? "font-mono text-[12px]" : ""}`}>{label}</span>
            <SaveButton docId={docId} item={item} compact label="Bookmark" />
          </span>
        ))}
      </div>
    </div>
  );
}

/**
 * The notes laid out for paper, printed with the browser's dialog (where
 * "Save as PDF" makes the PDF). Uses the same Markdown as the screen, so the
 * formatting is the same; the document title becomes the PDF's file name.
 */
function PrintView({ title, notes, edits, mode, onDone }) {
  const parts = noteParts(notes, edits);
  useEffect(() => {
    const previous = document.title;
    document.title = fileBase(title);
    document.body.classList.add("printing-notes");
    const finish = () => {
      document.body.classList.remove("printing-notes");
      document.title = previous;
      onDone();
    };
    window.addEventListener("afterprint", finish, { once: true });
    const t = setTimeout(() => window.print(), 150);
    return () => {
      clearTimeout(t);
      window.removeEventListener("afterprint", finish);
      document.body.classList.remove("printing-notes");
      document.title = previous;
    };
  }, [title, onDone]);

  const date = notes.generated_at ? new Date(notes.generated_at * 1000).toLocaleDateString() : "";
  return createPortal(
    <div className="print-notes">
      <h1>{title}</h1>
      <p className="print-meta">
        {mode === "detailed" ? "Detailed study notes" : "Concise revision notes"} from {notes.filename} · made {date} with StudyGen. Page
        references (p. N) point to the original PDF. Text marked “AI explanation” is not from the PDF.
      </p>
      <div className="print-toc prose-study prose-notes">
        <h2>Contents</h2>
        <ol>
          {parts.map((p) => (
            <li key={p.key}>
              {stripPages(partHeading(p)).replace(/^\d+\.\s+/, "")}
              {p.pages && ` (${p.pages.start === p.pages.end ? `p. ${p.pages.start}` : `pp. ${p.pages.start}–${p.pages.end}`})`}
              {p.kind === "section" && (
                <ul>
                  {topicsOf(p.markdown).map((t) => (
                    <li key={t}>{stripPages(t)}</li>
                  ))}
                </ul>
              )}
            </li>
          ))}
        </ol>
      </div>
      {parts.map((p) => (
        <div key={p.key} className="print-section">
          <Markdown text={p.markdown} rich />
        </div>
      ))}
    </div>,
    document.body
  );
}
