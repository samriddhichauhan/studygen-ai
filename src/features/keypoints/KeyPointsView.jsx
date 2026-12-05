import { useState } from "react";
import Icon from "../../components/Icon";

const SECTION_META = {
  topics: { title: "Important topics", icon: "star" },
  definitions: { title: "Definitions", icon: "book" },
  formulas: { title: "Formulas", icon: "sigma" },
  concepts: { title: "Key concepts", icon: "bulb" },
  facts: { title: "Important facts", icon: "tag" },
};

/**
 * Revision notes grouped into expandable sections.
 * sections = [{ type: keyof SECTION_META, items: [{ term, detail, page? }] }]
 */
export default function KeyPointsView({ sections, onPage }) {
  const [open, setOpen] = useState(() => new Set([sections[0]?.type]));

  function toggle(type) {
    setOpen((s) => {
      const next = new Set(s);
      if (next.has(type)) next.delete(type);
      else next.add(type);
      return next;
    });
  }

  const allOpen = open.size === sections.length;

  return (
    <div className="mx-auto max-w-2xl">
      <div className="flex justify-end">
        <button
          type="button"
          className="btn btn-ghost btn-sm"
          onClick={() => setOpen(allOpen ? new Set() : new Set(sections.map((s) => s.type)))}
        >
          {allOpen ? "Collapse all" : "Expand all"}
        </button>
      </div>
      <div className="mt-2 space-y-3">
        {sections.map((section) => {
          const meta = SECTION_META[section.type] || { title: section.type, icon: "tag" };
          const isOpen = open.has(section.type);
          return (
            <section key={section.type} className="card overflow-hidden">
              <h3>
                <button
                  type="button"
                  onClick={() => toggle(section.type)}
                  aria-expanded={isOpen}
                  className="flex w-full items-center gap-3 px-5 py-4 text-left transition hover:bg-sunken/50"
                >
                  <span className="grid h-8 w-8 place-items-center rounded-lg bg-accent-soft text-accent">
                    <Icon name={meta.icon} size={16} />
                  </span>
                  <span className="flex-1 text-[15px] font-semibold">{meta.title}</span>
                  <span className="text-sm text-subtle">{section.items.length}</span>
                  <Icon name="chevronDown" size={17} className={`text-subtle transition duration-200 ${isOpen ? "rotate-180" : ""}`} />
                </button>
              </h3>
              <div className={`grid transition-[grid-template-rows] duration-200 ease-out ${isOpen ? "grid-rows-[1fr]" : "grid-rows-[0fr]"}`}>
                <div className="overflow-hidden">
                  <ul className="divide-y divide-line border-t border-line">
                    {section.items.map((item, i) => (
                      <li key={i} className="px-5 py-3.5">
                        {section.type === "formulas" ? (
                          <>
                            <p className="w-fit rounded-lg bg-sunken px-3 py-1.5 font-mono text-[14px]">{item.term}</p>
                            <p className="mt-1.5 text-sm leading-6 text-muted">{item.detail}</p>
                          </>
                        ) : (
                          <p className="text-[15px] leading-6">
                            <span className="font-semibold">{item.term}</span>
                            {item.detail && <span className="text-muted">: {item.detail}</span>}
                          </p>
                        )}
                        {item.page && onPage && (
                          <button type="button" onClick={() => onPage(item.page)} className="mt-1.5 text-xs font-medium text-accent hover:underline">
                            Page {item.page}
                          </button>
                        )}
                      </li>
                    ))}
                  </ul>
                </div>
              </div>
            </section>
          );
        })}
      </div>
    </div>
  );
}
