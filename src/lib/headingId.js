/** A heading's anchor id, the same one the table of contents links to. */
export function headingId(prefix, text) {
  const slug = text
    .toLowerCase()
    .replace(/\((?:pp?\.|pages?)[^)]*\)/g, "")
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "")
    .slice(0, 60);
  return `${prefix}${slug}`;
}
