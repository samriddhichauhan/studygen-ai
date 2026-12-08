import { useEffect, useRef, useState } from "react";
import Icon from "../../components/Icon";
import SelectionExplain from "../explain/SelectionExplain";

// pdf.js is large, so it is loaded only when a PDF is first shown.
let pdfjsPromise = null;
function loadPdfjs() {
  pdfjsPromise ??= Promise.all([import("pdfjs-dist"), import("pdfjs-dist/build/pdf.worker.min.mjs?url")]).then(
    ([pdfjs, worker]) => {
      pdfjs.GlobalWorkerOptions.workerSrc = worker.default;
      return pdfjs;
    }
  );
  return pdfjsPromise;
}

const GAP = 16; // px between pages
const MAX_SCALE = 2;

/**
 * The PDF drawn with pdf.js: pages are rendered as they come into view, with
 * a selectable text layer so the student can select text and ask AI Explain.
 * Reports the page in view (onVisiblePage) and scrolls to `page` when `jump` changes.
 */
export default function PdfReader({ url, page, jump, onVisiblePage, onExplain }) {
  const scroller = useRef(null);
  const content = useRef(null);
  const [pdfjs, setPdfjs] = useState(null);
  const [pdf, setPdf] = useState(null);
  const [base, setBase] = useState(null); // page 1 size at scale 1
  const [width, setWidth] = useState(0);
  const [zoom, setZoom] = useState(1);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    let doc = null;
    setPdf(null);
    setError("");
    loadPdfjs()
      .then(async (lib) => {
        doc = await lib.getDocument({ url, isEvalSupported: false }).promise;
        const first = await doc.getPage(1);
        const vp = first.getViewport({ scale: 1 });
        if (cancelled) return doc.destroy();
        setPdfjs(lib);
        setBase({ w: vp.width, h: vp.height });
        setPdf(doc);
      })
      .catch((err) => !cancelled && setError(err?.message || "This PDF couldn't be displayed."));
    return () => {
      cancelled = true;
      doc?.destroy();
    };
  }, [url]);

  // Fit the page width to the pane (re-rendered when the pane is resized).
  useEffect(() => {
    const el = scroller.current;
    if (!el) return;
    let t = null;
    const ro = new ResizeObserver(() => {
      clearTimeout(t);
      t = setTimeout(() => setWidth(el.clientWidth), 120);
    });
    ro.observe(el);
    setWidth(el.clientWidth);
    return () => {
      clearTimeout(t);
      ro.disconnect();
    };
  }, [pdf]);

  const scale = base && width ? Math.min(MAX_SCALE * zoom, ((width - 32) / base.w) * zoom) : 0;

  // Scroll to the requested page.
  useEffect(() => {
    if (!pdf || !scale || !page) return;
    const el = content.current?.querySelector(`[data-page="${page}"]`);
    if (el) scroller.current.scrollTo({ top: el.offsetTop - GAP, behavior: jump ? "smooth" : "auto" });
    // Only when a jump is requested or the document first appears.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jump, pdf, base]);

  function onScroll() {
    const el = scroller.current;
    if (!el || !content.current) return;
    const line = el.scrollTop + el.clientHeight * 0.35;
    for (const pageEl of content.current.children) {
      if (pageEl.dataset.page && pageEl.offsetTop + pageEl.offsetHeight > line) {
        onVisiblePage?.(Number(pageEl.dataset.page));
        return;
      }
    }
  }

  if (error) {
    return (
      <div className="flex h-full flex-col items-center justify-center p-8 text-center">
        <Icon name="alert" size={22} className="text-danger" />
        <p className="mt-3 font-medium">This PDF couldn't be displayed here</p>
        <p className="mt-1 text-sm text-muted">{error} Try the browser viewer instead.</p>
      </div>
    );
  }

  return (
    <div className="relative h-full">
      <div ref={scroller} onScroll={onScroll} className="h-full overflow-auto bg-sunken/70" aria-label="PDF pages">
        {!pdf || !scale ? (
          <div className="mx-auto flex max-w-2xl flex-col gap-4 p-6" aria-busy="true">
            <div className="skeleton h-[60vh] rounded-lg" />
          </div>
        ) : (
          <div ref={content} className="relative mx-auto py-4" style={{ width: base.w * scale + 2 }}>
            {Array.from({ length: pdf.numPages }, (_, i) => (
              <PdfPage key={i + 1} pdfjs={pdfjs} pdf={pdf} number={i + 1} scale={scale} estimate={{ w: base.w * scale, h: base.h * scale }} root={scroller} />
            ))}
            <SelectionExplain hostRef={content} onExplain={onExplain} />
          </div>
        )}
      </div>
      {pdf && (
        <div className="absolute bottom-3 right-3 flex items-center gap-0.5 rounded-xl border border-line bg-surface/95 p-1 shadow-soft backdrop-blur">
          <button type="button" className="btn btn-ghost btn-icon h-8 w-8" aria-label="Zoom out" title="Zoom out"
            disabled={zoom <= 0.6} onClick={() => setZoom((z) => Math.max(0.6, +(z - 0.2).toFixed(1)))}>
            <span className="text-lg leading-none">−</span>
          </button>
          <button type="button" className="btn btn-ghost h-8 rounded-lg px-1.5 text-xs tabular-nums" title="Fit to width" onClick={() => setZoom(1)}>
            {Math.round(zoom * 100)}%
          </button>
          <button type="button" className="btn btn-ghost btn-icon h-8 w-8" aria-label="Zoom in" title="Zoom in"
            disabled={zoom >= 2} onClick={() => setZoom((z) => Math.min(2, +(z + 0.2).toFixed(1)))}>
            <Icon name="plus" size={16} />
          </button>
        </div>
      )}
    </div>
  );
}

function PdfPage({ pdfjs, pdf, number, scale, estimate, root }) {
  const box = useRef(null);
  const canvasRef = useRef(null);
  const textRef = useRef(null);
  const [near, setNear] = useState(number <= 2);
  const [size, setSize] = useState(null);

  // Render only pages near the visible area.
  useEffect(() => {
    const el = box.current;
    const io = new IntersectionObserver(([entry]) => entry.isIntersecting && setNear(true), {
      root: root.current,
      rootMargin: "800px 0px",
    });
    io.observe(el);
    return () => io.disconnect();
  }, [root]);

  useEffect(() => {
    if (!near) return;
    let cancelled = false;
    let renderTask = null;
    let textLayer = null;
    (async () => {
      const page = await pdf.getPage(number);
      if (cancelled) return;
      const viewport = page.getViewport({ scale });
      const ratio = window.devicePixelRatio || 1;
      const canvas = canvasRef.current;
      canvas.width = Math.floor(viewport.width * ratio);
      canvas.height = Math.floor(viewport.height * ratio);
      canvas.style.width = `${Math.floor(viewport.width)}px`;
      canvas.style.height = `${Math.floor(viewport.height)}px`;
      setSize({ w: viewport.width, h: viewport.height });
      renderTask = page.render({ canvas, viewport, transform: ratio !== 1 ? [ratio, 0, 0, ratio, 0, 0] : null });
      const text = textRef.current;
      text.replaceChildren();
      textLayer = new pdfjs.TextLayer({ textContentSource: page.streamTextContent(), container: text, viewport });
      await Promise.all([renderTask.promise, textLayer.render()]);
    })().catch((err) => {
      if (err?.name !== "RenderingCancelledException" && !cancelled) console.warn("PDF page", number, err);
    });
    return () => {
      cancelled = true;
      renderTask?.cancel();
      textLayer?.cancel();
    };
  }, [near, pdf, pdfjs, number, scale]);

  return (
    <div
      ref={box}
      data-page={number}
      className="pdf-page mx-auto mb-4 bg-white shadow-soft ring-1 ring-black/5"
      style={{
        width: size?.w ?? estimate.w,
        height: size?.h ?? estimate.h,
        "--total-scale-factor": scale,
      }}
    >
      <canvas ref={canvasRef} className="block" aria-label={`Page ${number}`} />
      <div ref={textRef} className="textLayer" />
    </div>
  );
}
