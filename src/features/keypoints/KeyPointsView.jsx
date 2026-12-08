import { useMemo, useState } from "react";
import Icon from "../../components/Icon";
import SaveButton from "../saved/SaveButton";
import { savedId } from "../../lib/saved";
import { pageLabel } from "./notes";

const FILTERS = [
  { id: "all", label: "All" },
  { id: "points", label: "Key ideas", icon: "bulb" },
  { id: "definitions", label: "Definitions", icon: "book" },
  { id: "formulas", label: "Formulas", icon: "sigma" },
  { id: "facts", label: "Facts", icon: "tag" },
];

/**
 * Revision notes from POST /documents/{id}/key-points, organised by topic.
 * data = { sections: [{ title, pages, points, definitions, formulas, facts }], keywords: [{ term, pages }] }
 */
export default function KeyPointsView({ data, docId, onPage }) {
  const { sections, keywords } = data;
  // Bookmark button for one item; hidden when there is no document to save to.
  const mark = (kind, text, page, title, extra = {}) =>
    docId ? (
      <SaveButton
        docId={docId}
        compact
        label="Bookmark"
        className="-my-1"
        item={{ id: savedId(kind, text), kind, text, page, title, ...extra }}
      />
    ) : null;
  const [filter, setFilter] = useState("all");
  const [open, setOpen] = useState(() => new Set(sections.map((_, i) => i)));

  const counts = useMemo(() => {
    const c = { all: 0, points: 0, definitions: 0, formulas: 0, facts: 0 };
    for (const s of sections) {
      for (const k of ["points", "definitions", "formulas", "facts"]) {
        c[k] += s[k].length;
        c.all += s[k].length;
      }
    }
    return c;
  }, [sections]);

  const visible = sections
    .map((s, i) => ({ ...s, i }))
    .filter((s) => filter === "all" || s[filter].length > 0);
  const allOpen = visible.every((s) => open.has(s.i));

  function toggle(i) {
    setOpen((prev) => {
      const next = new Set(prev);
      if (next.has(i)) next.delete(i);
      else next.add(i);
      return next;
    });
  }

  return (
    <div className="mx-auto max-w-2xl">
      {/* Keywords */}
      {keywords.length > 0 && (
        <section className="mb-6">
          <h3 className="text-sm font-semibold text-muted">Keywords</h3>
          <div className="mt-2.5 flex flex-wrap gap-1.5">
            {keywords.map((k) => (
              <button
                key={k.term}
                type="button"
                onClick={() => onPage?.(k.pages[0])}
                title={`Appears on page${k.pages.length > 1 ? "s" : ""} ${k.pages.join(", ")}`}
                className="chip transition hover:border-accent/40 hover:text-accent active:scale-95"
              >
                {k.term}
                <span className="text-subtle">p.{k.pages[0]}{k.pages.length > 1 ? "+" : ""}</span>
              </button>
            ))}
          </div>
        </section>
      )}

      {/* Filters */}
      <div className="sticky top-0 z-10 -mx-1 flex items-center justify-between gap-2 bg-bg/90 px-1 py-2 backdrop-blur">
        <div className="scrollbar-none flex gap-1 overflow-x-auto rounded-xl bg-sunken p-1" role="tablist" aria-label="Show">
          {FILTERS.filter((f) => f.id === "all" || counts[f.id] > 0).map((f) => (
            <button
              key={f.id}
              type="button"
              role="tab"
              aria-selected={filter === f.id}
              onClick={() => setFilter(f.id)}
              className={`btn btn-sm shrink-0 ${filter === f.id ? "bg-surface text-ink shadow-soft" : "text-muted hover:text-ink"}`}
            >
              {f.label} <span className="text-subtle">{counts[f.id]}</span>
            </button>
          ))}
        </div>
        <button
          type="button"
          className="btn btn-ghost btn-sm hidden shrink-0 sm:inline-flex"
          onClick={() => setOpen(allOpen ? new Set() : new Set(sections.map((_, i) => i)))}
        >
          {allOpen ? "Collapse all" : "Expand all"}
        </button>
      </div>

      {/* Sections by topic */}
      <div className="mt-3 space-y-3">
        {visible.map((s) => {
          const isOpen = open.has(s.i);
          const show = (k) => filter === "all" || filter === k;
          return (
            <section key={s.i} className="card overflow-hidden">
              <h3>
                <button
                  type="button"
                  onClick={() => toggle(s.i)}
                  aria-expanded={isOpen}
                  className="flex w-full items-center gap-3 px-5 py-4 text-left transition hover:bg-sunken/50"
                >
                  <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-accent-soft text-[13px] font-semibold text-accent">
                    {s.i + 1}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block text-[15px] font-semibold leading-snug">{s.title}</span>
                    <span className="text-[12px] text-subtle">{pageLabel(s.pages)}</span>
                  </span>
                  <Icon name="chevronDown" size={17} className={`text-subtle transition duration-200 ${isOpen ? "rotate-180" : ""}`} />
                </button>
              </h3>
              <div className={`grid transition-[grid-template-rows] duration-200 ease-out ${isOpen ? "grid-rows-[1fr]" : "grid-rows-[0fr]"}`}>
                <div className="overflow-hidden">
                  <div className="space-y-5 border-t border-line px-5 py-4">
                    {show("points") && s.points.length > 0 && (
                      <ul className="space-y-2">
                        {s.points.map((p, j) => (
                          <li key={j} className="flex gap-2.5 text-[15px] leading-6">
                            <span className="mt-2.5 h-1.5 w-1.5 shrink-0 rounded-full bg-accent/70" />
                            <span className="flex-1">
                              {p.text} <PageLink page={p.page} onPage={onPage} />
                            </span>
                            {mark("point", p.text, p.page, s.title)}
                          </li>
                        ))}
                      </ul>
                    )}
                    {show("definitions") && s.definitions.length > 0 && (
                      <Group icon="book" title="Definitions">
                        <dl className="space-y-2.5">
                          {s.definitions.map((d, j) => (
                            <div key={j} className="rounded-xl bg-sunken/70 px-3.5 py-2.5">
                              <dt className="flex items-start justify-between gap-2 font-semibold">
                                {d.term}
                                {mark("definition", `${d.term}: ${d.definition}`, d.page, s.title, { term: d.term })}
                              </dt>
                              <dd className="text-[14px] leading-6 text-muted">
                                {d.definition} <PageLink page={d.page} onPage={onPage} />
                              </dd>
                            </div>
                          ))}
                        </dl>
                      </Group>
                    )}
                    {show("formulas") && s.formulas.length > 0 && (
                      <Group icon="sigma" title="Formulas">
                        <ul className="space-y-2.5">
                          {s.formulas.map((f, j) => (
                            <li key={j}>
                              <div className="flex items-start gap-2">
                                <p className="w-fit max-w-full overflow-x-auto rounded-lg border border-line bg-sunken px-3 py-1.5 font-mono text-[14px]">
                                  {f.formula}
                                </p>
                                {mark("formula", `${f.formula}: ${f.description}`, f.page, s.title, { formula: f.formula })}
                              </div>
                              <p className="mt-1 text-[13.5px] leading-5 text-muted">
                                {f.description} <PageLink page={f.page} onPage={onPage} />
                              </p>
                            </li>
                          ))}
                        </ul>
                      </Group>
                    )}
                    {show("facts") && s.facts.length > 0 && (
                      <Group icon="tag" title="Important facts">
                        <ul className="space-y-1.5">
                          {s.facts.map((f, j) => (
                            <li key={j} className="flex gap-2.5 text-[14.5px] leading-6">
                              <Icon name="check" size={15} strokeWidth={2.2} className="mt-1 text-success" />
                              <span className="flex-1">
                                {f.text} <PageLink page={f.page} onPage={onPage} />
                              </span>
                              {mark("fact", f.text, f.page, s.title)}
                            </li>
                          ))}
                        </ul>
                      </Group>
                    )}
                  </div>
                </div>
              </div>
            </section>
          );
        })}
      </div>
    </div>
  );
}

function Group({ icon, title, children }) {
  return (
    <div>
      <h4 className="mb-2 flex items-center gap-1.5 text-[12px] font-semibold uppercase tracking-[0.1em] text-subtle">
        <Icon name={icon} size={13} /> {title}
      </h4>
      {children}
    </div>
  );
}

function PageLink({ page, onPage }) {
  if (!page) return null;
  return (
    <button
      type="button"
      onClick={() => onPage?.(page)}
      className="whitespace-nowrap align-baseline text-[12px] font-medium text-accent hover:underline"
      title={`Show page ${page}`}
    >
      p.{page}
    </button>
  );
}
