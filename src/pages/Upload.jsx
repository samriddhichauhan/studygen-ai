import Dropzone from "../components/Dropzone";
import Icon from "../components/Icon";

export default function Upload() {
  return (
    <div className="mx-auto flex min-h-full max-w-2xl flex-col justify-center px-5 py-10 sm:py-16">
      <div className="text-center">
        <p className="eyebrow">New study session</p>
        <h1 className="mt-3 text-3xl font-semibold sm:text-4xl">What are you studying today?</h1>
        <p className="mx-auto mt-3 max-w-md text-muted">
          Add a PDF and StudyGen will read every page, so you can summarise it and ask questions straight away.
        </p>
      </div>

      <Dropzone className="mt-10" />

      <ul className="mt-8 grid gap-3 text-sm sm:grid-cols-3">
        {[
          { icon: "file", title: "Text-based PDFs", body: "Notes, slides, chapters, papers" },
          { icon: "layers", title: "Up to 1,000 pages", body: "Every page is searchable" },
          { icon: "shield", title: "Stored on your machine", body: "Text sent to Gemini to answer" },
        ].map((t) => (
          <li key={t.title} className="flex items-start gap-3 rounded-xl px-3 py-2.5">
            <Icon name={t.icon} size={18} className="mt-0.5 text-accent" />
            <div>
              <p className="font-medium">{t.title}</p>
              <p className="text-muted">{t.body}</p>
            </div>
          </li>
        ))}
      </ul>
      <p className="mt-6 text-center text-[13px] text-subtle">
        Scanned PDFs (photos of pages) can't be read yet, because they need OCR.
      </p>
    </div>
  );
}
