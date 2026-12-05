import { useEffect, useRef, useState } from "react";
import Icon from "../../components/Icon";
import { useToast } from "../../components/toastContext";
import { loadPdf, savePdf } from "../../lib/pdfStore";

/**
 * Shows the original PDF using the browser's built-in viewer. The file comes
 * from this browser's storage (saved at upload). `page` + `jump` move the
 * viewer when the student clicks a page reference.
 */
export default function PdfViewer({ doc, page, jump }) {
  const toast = useToast();
  const [url, setUrl] = useState(null);
  const [state, setState] = useState("loading"); // loading | ready | missing
  const [reload, setReload] = useState(0);
  const attach = useRef(null);

  useEffect(() => {
    let objectUrl = null;
    let cancelled = false;
    loadPdf(doc.id).then((blob) => {
      if (cancelled) return;
      if (blob) {
        objectUrl = URL.createObjectURL(blob);
        setUrl(objectUrl);
        setState("ready");
      } else {
        setUrl(null);
        setState("missing");
      }
    });
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [doc.id, reload]);

  async function attachFile(file) {
    if (!file) return;
    if (!file.name.toLowerCase().endsWith(".pdf")) {
      toast.error("That isn't a PDF");
      return;
    }
    await savePdf(doc.id, file);
    setReload((n) => n + 1);
    if (file.name !== doc.filename) toast.info("PDF attached", `Make sure it's the same file as ${doc.filename}.`);
  }

  if (state === "loading") {
    return (
      <div className="flex h-full flex-col gap-3 p-6">
        <div className="skeleton h-5 w-1/3" />
        <div className="skeleton flex-1 rounded-xl" />
      </div>
    );
  }

  if (state === "missing") {
    return (
      <div className="flex h-full flex-col">
        <div className="flex items-start gap-3 border-b border-line bg-surface px-5 py-4">
          <Icon name="info" className="mt-0.5 text-accent" />
          <div className="min-w-0 flex-1 text-sm">
            <p className="font-medium">The original PDF isn't saved in this browser</p>
            <p className="mt-0.5 text-muted">
              Chat and summaries still work. Attach the file to read it here.
            </p>
          </div>
          <button className="btn btn-secondary btn-sm" onClick={() => attach.current?.click()}>
            Attach PDF
          </button>
          <input
            ref={attach}
            type="file"
            accept="application/pdf,.pdf"
            className="hidden"
            onChange={(e) => attachFile(e.target.files?.[0])}
          />
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto p-5 sm:p-8">
          {doc.preview ? (
            <article className="mx-auto max-w-2xl rounded-xl border border-line bg-surface p-6 shadow-soft sm:p-8">
              <p className="eyebrow mb-4">Text preview</p>
              <p className="whitespace-pre-wrap text-[14px] leading-7 text-ink/85">{doc.preview}</p>
              {doc.previewTruncated && (
                <p className="mt-6 border-t border-line pt-4 text-[13px] text-subtle">
                  Preview of the first pages. Your questions search the whole document.
                </p>
              )}
            </article>
          ) : (
            <p className="text-center text-sm text-muted">No preview available.</p>
          )}
        </div>
      </div>
    );
  }

  return (
    <div className="flex h-full flex-col">
      <iframe
        // Changing the key reloads the viewer so it jumps to the requested page.
        key={`${page}-${jump}`}
        src={`${url}#page=${page || 1}&view=FitH`}
        title={`PDF: ${doc.filename}`}
        className="min-h-0 w-full flex-1 border-0 bg-sunken"
      />
      <div className="flex items-center justify-between border-t border-line px-4 py-2 text-[13px] text-muted lg:hidden">
        <span>Can't see the PDF on your phone?</span>
        <a href={url} target="_blank" rel="noreferrer" className="btn btn-ghost btn-sm text-accent">
          Open <Icon name="external" size={14} />
        </a>
      </div>
    </div>
  );
}
