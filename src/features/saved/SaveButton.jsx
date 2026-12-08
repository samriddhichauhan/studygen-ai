import Icon from "../../components/Icon";
import { toggleSaved, useSaved } from "../../lib/saved";

/**
 * Bookmark toggle for an answer or a key point. `item` is what gets saved
 * (see lib/saved.js); its `id` decides whether it is already saved.
 */
export default function SaveButton({ docId, item, label = "Save", compact = false, className = "" }) {
  const saved = useSaved(docId).some((x) => x.id === item.id);
  const text = saved ? (label === "Save" ? "Saved" : "Bookmarked") : label;

  return (
    <button
      type="button"
      onClick={(e) => {
        e.stopPropagation();
        toggleSaved(docId, item);
      }}
      aria-pressed={saved}
      aria-label={compact ? `${text}${saved ? ", click to remove" : ""}` : undefined}
      title={saved ? "Remove from Saved" : "Add to Saved"}
      className={
        compact
          ? `inline-grid h-7 w-7 shrink-0 place-items-center rounded-md align-middle transition active:scale-90 ${
              saved ? "text-accent" : "text-subtle hover:bg-sunken hover:text-ink"
            } ${className}`
          : `btn btn-ghost h-7 rounded-md px-2 text-xs ${saved ? "text-accent" : ""} ${className}`
      }
    >
      <Icon name="bookmark" size={compact ? 15 : 14} fill={saved ? "currentColor" : "none"} />
      {!compact && text}
    </button>
  );
}
