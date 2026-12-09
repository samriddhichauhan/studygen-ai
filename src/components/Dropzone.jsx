import { useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import Icon from "./Icon";
import { useToast } from "./toastContext";
import { MAX_UPLOAD_MB, uploadPdf, validatePdf } from "../lib/documents";

/**
 * Drag-and-drop PDF upload. On success it opens the new document's study
 * workspace. `size="lg"` is the hero version; `size="sm"` fits a sidebar card.
 */
export default function Dropzone({ size = "lg", className = "" }) {
  const navigate = useNavigate();
  const toast = useToast();
  const input = useRef(null);
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(null); // file name while uploading
  const [progress, setProgress] = useState({ stage: "uploading", fraction: 0 });
  const [error, setError] = useState("");

  async function handleFile(file) {
    if (!file || busy) return;
    const problem = validatePdf(file);
    if (problem) {
      setError(problem);
      return;
    }
    setError("");
    setBusy(file.name);
    setProgress({ stage: "uploading", fraction: 0 });
    try {
      const doc = await uploadPdf(file, setProgress);
      toast.success(
        doc.duplicate ? "You've uploaded this PDF before" : "Ready to study",
        doc.duplicate ? `Opened ${doc.filename} with its summary and progress` : `${doc.filename} · ${doc.pageCount} pages indexed`
      );
      navigate(`/study/${doc.id}`);
    } catch (err) {
      setError(err.message);
      toast.error("Upload failed", err.message);
      setBusy(null);
    }
  }

  const large = size === "lg";

  return (
    <div className={className}>
      <div
        role="button"
        tabIndex={busy ? -1 : 0}
        aria-busy={Boolean(busy)}
        aria-label="Upload a PDF"
        onClick={() => !busy && input.current?.click()}
        onKeyDown={(e) => {
          if ((e.key === "Enter" || e.key === " ") && !busy) {
            e.preventDefault();
            input.current?.click();
          }
        }}
        onDragOver={(e) => {
          e.preventDefault();
          if (!busy) setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          handleFile(e.dataTransfer.files?.[0]);
        }}
        className={[
          "group relative flex cursor-pointer flex-col items-center justify-center overflow-hidden rounded-2xl border-2 border-dashed text-center transition duration-200",
          large ? "gap-4 px-6 py-10 sm:py-12" : "gap-3 px-4 py-6",
          dragging
            ? "scale-[1.01] border-accent bg-accent-soft"
            : "border-line bg-surface hover:border-accent/50 hover:bg-accent-soft/40",
          busy ? "cursor-default border-solid border-accent/40" : "",
        ].join(" ")}
      >
        {busy ? (
          <>
            <div className="relative grid h-14 w-14 place-items-center rounded-2xl bg-accent-soft text-accent">
              <Icon name="file" size={26} />
              <span className="absolute -right-1 -top-1 h-3 w-3 animate-ping rounded-full bg-accent/60" />
            </div>
            <div className="max-w-full">
              <p className="truncate font-medium">{busy}</p>
              <p className="mt-1 text-sm text-muted" aria-live="polite">
                {progress.stage === "uploading"
                  ? `Uploading… ${Math.round(progress.fraction * 100)}%`
                  : "Reading every page and building your study index…"}
              </p>
            </div>
            <div
              className="h-1.5 w-full max-w-xs overflow-hidden rounded-full bg-sunken"
              role="progressbar"
              aria-label={progress.stage === "uploading" ? "Upload progress" : "Processing the PDF"}
              {...(progress.stage === "uploading"
                ? { "aria-valuemin": 0, "aria-valuemax": 100, "aria-valuenow": Math.round(progress.fraction * 100) }
                : {})}
            >
              {progress.stage === "uploading" ? (
                <div
                  className="h-full rounded-full transition-[width] duration-200"
                  style={{ width: `${Math.max(4, progress.fraction * 100)}%`, backgroundImage: "var(--gradient-accent)" }}
                />
              ) : (
                <div className="h-full w-2/5 animate-progress rounded-full" style={{ backgroundImage: "var(--gradient-accent)" }} />
              )}
            </div>
            <p className="text-xs text-subtle">
              {progress.stage === "uploading" ? "Step 1 of 2: sending the file" : "Step 2 of 2: large PDFs can take a minute"}
            </p>
          </>
        ) : (
          <>
            <div
              className={`grid place-items-center rounded-2xl text-white shadow-glow transition duration-200 group-hover:-translate-y-0.5 ${
                large ? "h-14 w-14" : "h-11 w-11"
              }`}
              style={{ backgroundImage: "var(--gradient-accent)" }}
            >
              <Icon name="upload" size={large ? 24 : 20} strokeWidth={2} />
            </div>
            <div>
              <p className={large ? "text-lg font-semibold" : "font-semibold"}>
                {dragging ? "Drop it here" : "Drop a PDF to start studying"}
              </p>
              <p className="mt-1 text-sm text-muted">
                or <span className="font-medium text-accent">browse your files</span> · up to {MAX_UPLOAD_MB} MB
              </p>
            </div>
          </>
        )}
        <input
          ref={input}
          type="file"
          accept="application/pdf,.pdf"
          className="hidden"
          onChange={(e) => {
            handleFile(e.target.files?.[0]);
            e.target.value = "";
          }}
        />
      </div>
      {error && !busy && (
        <p role="alert" className="mt-3 flex items-start gap-2 text-sm text-danger">
          <Icon name="alert" size={16} className="mt-0.5" />
          {error}
        </p>
      )}
    </div>
  );
}
