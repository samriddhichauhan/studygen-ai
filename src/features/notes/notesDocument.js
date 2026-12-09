import { apiDownload } from "../../api";
import { MODES } from "./notesStore";

// One place that turns notes (plus the student's edits) into a document:
// the table of contents, the text that is copied, and the Word and PDF exports.

const pagesLabel = ({ start, end }) => (start === end ? `p. ${start}` : `pp. ${start}–${end}`);

/** The parts of the notes in reading order, each with its (possibly edited) Markdown. */
export function noteParts(notes, edits = {}) {
  const parts = notes.sections.map((s) => ({
    key: String(s.index),
    index: s.index,
    kind: "section",
    title: s.title,
    pages: s.pages,
    status: s.status,
    error: s.error,
    edited: edits[s.index] !== undefined,
    markdown: edits[s.index] ?? s.markdown,
  }));
  for (const extra of ["exam", "report"]) {
    const item = notes[extra];
    if (item?.markdown)
      parts.push({
        key: extra,
        kind: extra,
        title: item.title,
        edited: edits[extra] !== undefined,
        markdown: edits[extra] ?? item.markdown,
      });
  }
  return parts;
}

/** Topic headings ("### ...") of a part's Markdown, without their page references. */
export function topicsOf(markdown) {
  return markdown
    .split("\n")
    .filter((l) => /^###\s+/.test(l))
    .map((l) => l.replace(/^###\s+/, "").trim());
}

export const stripPages = (text) => text.replace(/\s*\((?:pp?\.|pages?)[^)]*\)\s*$/i, "");

/** Heading text of a part, from its Markdown ("## 3. Results" -> "3. Results"). */
export function partHeading(part) {
  const line = part.markdown.split("\n").find((l) => /^##\s+/.test(l));
  return line ? line.replace(/^##\s+/, "") : part.title;
}

export function notesTitle(doc, mode) {
  const name = (doc.title || doc.filename || "Document").replace(/\.pdf$/i, "");
  return `${name}: ${MODES.find((m) => m.id === mode)?.label.toLowerCase() || "study notes"}`;
}

/** The whole notes as one Markdown document: title, contents, sections, exam preparation, report. */
export function notesMarkdown(notes, edits, { title, mode }) {
  const parts = noteParts(notes, edits);
  const date = notes.generated_at ? new Date(notes.generated_at * 1000).toLocaleDateString() : "";
  const lines = [
    `# ${title}`,
    "",
    `*${MODES.find((m) => m.id === mode)?.label || "Study notes"} from ${notes.filename} · made ${date} with StudyGen. ` +
      "Page references (p. N) point to the original PDF.*",
    "",
    "## Contents",
    "",
  ];
  parts.forEach((p, i) => {
    const pages = p.pages ? ` (${pagesLabel(p.pages)})` : "";
    lines.push(`${i + 1}. ${stripPages(partHeading(p)).replace(/^\d+\.\s+/, "")}${pages}`);
    if (p.kind === "section") for (const t of topicsOf(p.markdown)) lines.push(`   - ${stripPages(t)}`);
  });
  lines.push("");
  for (const p of parts) lines.push(p.markdown.trim(), "");
  return lines.join("\n");
}

function save(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

export const fileBase = (title) => title.replace(/[\\/:*?"<>|]+/g, " ").replace(/\s+/g, " ").trim().slice(0, 100) || "notes";

/** Word document, built by the server from the Markdown (formatting preserved). */
export async function downloadDocx(markdown, title) {
  const blob = await apiDownload("/notes/export/docx", { title, markdown });
  save(blob, `${fileBase(title)}.docx`);
}

/** Markdown file (for any editor or note app). */
export function downloadMarkdown(markdown, title) {
  save(new Blob([markdown], { type: "text/markdown;charset=utf-8" }), `${fileBase(title)}.md`);
}
