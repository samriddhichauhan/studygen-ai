import { useEffect, useState } from "react";
import Icon from "../../components/Icon";

const MAX_SELECTION = 4000;

/**
 * Floating "Explain with AI" button over text the student selects inside
 * `hostRef` (a position:relative element that scrolls with the text). The
 * page is read from the nearest [data-page] element. Works with the mouse and
 * with touch selection (long press), since it follows `selectionchange`.
 */
export default function SelectionExplain({ hostRef, onExplain, defaultPage = null }) {
  const [bubble, setBubble] = useState(null); // { text, page, top, left }

  useEffect(() => {
    let timer = null;
    function update() {
      const host = hostRef.current;
      const selection = window.getSelection();
      const text = selection?.toString().replace(/\s+/g, " ").trim() || "";
      if (!host || !selection || selection.isCollapsed || text.length < 3 || !host.contains(selection.anchorNode)) {
        setBubble(null);
        return;
      }
      const rect = selection.getRangeAt(0).getBoundingClientRect();
      const box = host.getBoundingClientRect();
      const node = selection.anchorNode.nodeType === 1 ? selection.anchorNode : selection.anchorNode.parentElement;
      const page = Number(node?.closest("[data-page]")?.dataset.page) || defaultPage;
      setBubble({
        text: text.slice(0, MAX_SELECTION),
        page,
        // Above the selection, or below it when it starts at the top of the text.
        top: rect.top - box.top >= 54 ? rect.top - box.top - 46 : rect.bottom - box.top + 8,
        left: Math.min(Math.max(rect.left - box.left + rect.width / 2, 90), box.width - 90),
      });
    }
    const onChange = () => {
      clearTimeout(timer);
      timer = setTimeout(update, 180);
    };
    document.addEventListener("selectionchange", onChange);
    return () => {
      clearTimeout(timer);
      document.removeEventListener("selectionchange", onChange);
    };
  }, [hostRef, defaultPage]);

  if (!bubble) return null;
  return (
    <button
      type="button"
      // Keep the selection while clicking.
      onMouseDown={(e) => e.preventDefault()}
      onClick={() => {
        onExplain({ text: bubble.text, page: bubble.page });
        window.getSelection()?.removeAllRanges();
        setBubble(null);
      }}
      style={{ top: bubble.top, left: bubble.left }}
      className="btn btn-primary btn-sm absolute z-20 -translate-x-1/2 animate-fade-in whitespace-nowrap shadow-lift"
    >
      <Icon name="wand" size={15} /> Explain with AI
    </button>
  );
}
