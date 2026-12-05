/** Friendly document name: the PDF's title if it has a real one, else the file name. */
export function displayName(doc) {
  const title = (doc?.title || "").trim();
  if (title && title.length > 3 && !/^(untitled|microsoft word|document\d*)/i.test(title)) return title;
  return (doc?.filename || "Untitled").replace(/\.pdf$/i, "");
}

export function timeAgo(ms) {
  if (!ms) return "";
  const s = Math.round((Date.now() - ms) / 1000);
  if (s < 45) return "just now";
  const m = Math.round(s / 60);
  if (m < 60) return `${m} min ago`;
  const h = Math.round(m / 60);
  if (h < 24) return `${h} hr${h === 1 ? "" : "s"} ago`;
  const d = Math.round(h / 24);
  if (d < 7) return d === 1 ? "yesterday" : `${d} days ago`;
  return new Date(ms).toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

export function plural(n, word) {
  return `${n} ${word}${n === 1 ? "" : "s"}`;
}

