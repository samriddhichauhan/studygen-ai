export const pageLabel = ({ start, end }) => (start === end ? `Page ${start}` : `Pages ${start}–${end}`);

/** Plain-text version of the notes, for copying. */
export function notesAsText(data, title) {
  const lines = [`Key points: ${title}`, ""];
  for (const s of data.sections) {
    lines.push(`${s.title} (${pageLabel(s.pages).toLowerCase()})`);
    for (const p of s.points) lines.push(`- ${p.text} (p.${p.page})`);
    for (const d of s.definitions) lines.push(`- ${d.term}: ${d.definition} (p.${d.page})`);
    for (const f of s.formulas) lines.push(`- ${f.formula}: ${f.description} (p.${f.page})`);
    for (const f of s.facts) lines.push(`- ${f.text} (p.${f.page})`);
    lines.push("");
  }
  if (data.keywords.length) lines.push(`Keywords: ${data.keywords.map((k) => k.term).join(", ")}`);
  return lines.join("\n");
}

