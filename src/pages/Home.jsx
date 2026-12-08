import { Link, useNavigate } from "react-router-dom";
import Icon from "../components/Icon";
import Logo from "../components/Logo";
import { ThemeToggle } from "../components/Theme";
import { useLibrary } from "../lib/library";

export default function Home() {
  const navigate = useNavigate();
  const docs = useLibrary();
  const returning = docs.length > 0;

  return (
    <div className="min-h-screen bg-bg">
      {/* Nav */}
      <header className="sticky top-0 z-40 border-b border-line/60 bg-bg/80 backdrop-blur-md">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-5">
          <Logo />
          <nav className="hidden items-center gap-1 md:flex" aria-label="Sections">
            <a href="#features" className="btn btn-ghost btn-sm">Features</a>
            <a href="#how" className="btn btn-ghost btn-sm">How it works</a>
            <a href="#privacy" className="btn btn-ghost btn-sm">Privacy</a>
          </nav>
          <div className="flex items-center gap-1.5">
            <ThemeToggle />
            <Link to="/dashboard" className="btn btn-secondary btn-sm">
              {returning ? "Open dashboard" : "Open app"}
            </Link>
          </div>
        </div>
      </header>

      {/* Hero */}
      <section className="relative overflow-hidden">
        <div className="pointer-events-none absolute inset-0 bg-dots [mask-image:radial-gradient(ellipse_at_top,black_30%,transparent_70%)]" />
        <div
          className="pointer-events-none absolute left-1/2 top-[-180px] h-[420px] w-[820px] -translate-x-1/2 rounded-full opacity-25 blur-3xl dark:opacity-20"
          style={{ backgroundImage: "var(--gradient-accent)" }}
        />
        <div className="relative mx-auto max-w-6xl px-5 pb-16 pt-14 sm:pt-20 lg:pb-24">
          <div className="mx-auto max-w-3xl text-center">
            <span className="chip chip-accent animate-fade-up">
              <Icon name="sparkles" size={13} /> Your personal AI tutor, for any PDF
            </span>
            <h1
              className="mt-6 animate-fade-up text-[42px] font-semibold leading-[1.05] sm:text-6xl lg:text-[68px]"
              style={{ animationDelay: "60ms" }}
            >
              Study smarter.
              <br />
              <span className="text-gradient">Understand everything.</span>
            </h1>
            <p
              className="mx-auto mt-6 max-w-xl animate-fade-up text-lg leading-8 text-muted"
              style={{ animationDelay: "120ms" }}
            >
              Upload your lecture notes, textbooks or papers. StudyGen reads every page, summarises it, and answers
              your questions with the exact page each answer came from.
            </p>
            <div
              className="mt-9 flex animate-fade-up flex-col items-center justify-center gap-3 sm:flex-row"
              style={{ animationDelay: "180ms" }}
            >
              <button onClick={() => navigate("/upload")} className="btn btn-primary btn-lg w-full sm:w-auto">
                <Icon name="upload" strokeWidth={2} /> Upload your PDF
              </button>
              <a href="#features" className="btn btn-secondary btn-lg w-full sm:w-auto">
                Explore features
              </a>
            </div>
            <p className="mt-4 text-[13px] text-subtle">Free · No account · Powered by Google Gemini</p>
          </div>

          <ProductPreview />
        </div>
      </section>

      {/* Features */}
      <section id="features" className="scroll-mt-20 border-t border-line/70 bg-surface/50 py-20 sm:py-24">
        <div className="mx-auto max-w-6xl px-5">
          <SectionHeading
            eyebrow="Features"
            title="Everything you need to actually understand it"
            body="Not another chatbot. StudyGen stays grounded in your document, so you can trust what it tells you."
          />

          <div className="mt-12 grid gap-4 md:grid-cols-2">
            <Feature
              icon="sparkles"
              title="Summaries of the whole document"
              body="Not just the first page. StudyGen summarises a PDF section by section, so a 200-page textbook becomes a few minutes of reading."
            >
              <div className="space-y-2">
                {[92, 100, 76].map((w, i) => (
                  <div key={i} className="h-2 rounded-full bg-ink/10" style={{ width: `${w}%` }} />
                ))}
                <div className="flex gap-2 pt-1">
                  <span className="chip">Chapter 1–4</span>
                  <span className="chip">Chapter 5–8</span>
                </div>
              </div>
            </Feature>
            <Feature
              icon="chat"
              title="Chat with your documents"
              body="Ask anything, the way you'd ask a tutor. Every answer comes from your PDF and links to the page it came from."
            >
              <div className="space-y-2 text-[13px]">
                <div className="ml-auto w-fit rounded-2xl rounded-br-md bg-accent px-3 py-1.5 text-accent-ink">
                  What's the main argument in chapter 3?
                </div>
                <div className="w-fit max-w-[85%] rounded-2xl rounded-bl-md border border-line bg-surface px-3 py-1.5 text-muted">
                  The author argues… <span className="font-medium text-accent">page 41</span>
                </div>
              </div>
            </Feature>
            <Feature
              icon="quiz"
              title="Quizzes from your material"
              body="5, 10 or 15 multiple-choice questions at the difficulty you choose, written from your PDF, with an explanation and page for every answer."
            >
              <div className="space-y-1.5 text-[13px]">
                <div className="flex items-center gap-2 rounded-lg border border-success/50 bg-success/10 px-3 py-1.5">
                  <span className="grid h-5 w-5 place-items-center rounded bg-success text-white">
                    <Icon name="check" size={12} strokeWidth={2.6} />
                  </span>
                  The option your notes support
                </div>
                <div className="flex items-center gap-2 rounded-lg border border-line bg-surface px-3 py-1.5 text-muted">
                  <span className="grid h-5 w-5 place-items-center rounded border border-line text-[11px]">B</span>
                  A plausible distractor
                </div>
              </div>
            </Feature>
            <Feature
              icon="bulb"
              title="Key points & revision notes"
              body="Key ideas, definitions, formulas and important facts from the whole document, organised by topic, each linked to its page."
            >
              <div className="space-y-2 text-[13px]">
                <p>
                  <span className="font-semibold">Velocity</span>
                  <span className="text-muted">: rate of change of displacement</span>{" "}
                  <span className="font-medium text-accent">p.4</span>
                </p>
                <p className="w-fit rounded-md border border-line bg-surface px-2 py-0.5 font-mono">v = d / t</p>
              </div>
            </Feature>
          </div>
        </div>
      </section>

      {/* How it works */}
      <section id="how" className="scroll-mt-20 py-20 sm:py-24">
        <div className="mx-auto max-w-6xl px-5">
          <SectionHeading eyebrow="How it works" title="Upload. Understand. Master." />
          <ol className="relative mt-12 grid gap-4 md:grid-cols-3">
            {[
              {
                icon: "upload",
                title: "Upload",
                body: "Drop in any text-based PDF up to 20 MB: slides, notes, textbook chapters, research papers.",
              },
              {
                icon: "book",
                title: "Understand",
                body: "Read the summary, then ask questions about anything that's unclear. Answers cite their pages.",
              },
              {
                icon: "target",
                title: "Master",
                body: "Quiz yourself, revise the key points, and jump straight to the source page whenever you're unsure.",
              },
            ].map((s, i) => (
              <li key={s.title} className="card relative p-6">
                <div className="flex items-center justify-between">
                  <span className="grid h-10 w-10 place-items-center rounded-xl bg-accent-soft text-accent">
                    <Icon name={s.icon} />
                  </span>
                  <span className="font-display text-4xl font-semibold text-ink/[0.07]">0{i + 1}</span>
                </div>
                <h3 className="mt-5 text-lg font-semibold">{s.title}</h3>
                <p className="mt-1.5 text-[15px] leading-6 text-muted">{s.body}</p>
              </li>
            ))}
          </ol>
        </div>
      </section>

      {/* Privacy + CTA */}
      <section id="privacy" className="scroll-mt-20 px-5 pb-20 sm:pb-24">
        <div className="relative mx-auto max-w-6xl overflow-hidden rounded-3xl border border-line bg-ink px-6 py-12 text-bg sm:px-12 sm:py-16 dark:bg-surface dark:text-ink">
          <div
            className="pointer-events-none absolute -right-24 -top-24 h-72 w-72 rounded-full opacity-40 blur-3xl"
            style={{ backgroundImage: "var(--gradient-accent)" }}
          />
          <div className="relative grid items-center gap-10 md:grid-cols-[1.3fr_1fr]">
            <div>
              <span className="inline-flex items-center gap-2 text-sm font-medium opacity-80">
                <Icon name="shield" size={16} /> Clear about your data
              </span>
              <h2 className="mt-3 text-3xl font-semibold leading-tight sm:text-4xl">
                Your files stay on your computer.
              </h2>
              <p className="mt-4 max-w-lg text-[15px] leading-7 opacity-75">
                Your PDFs and their search index stay on your computer and are cleared automatically after 24 hours.
                To write summaries, answers, quizzes and notes, the relevant text is sent to Google's Gemini API (free
                tier). Don't upload documents you can't share with Google.
              </p>
            </div>
            <div className="flex flex-col gap-3 md:items-end">
              <button onClick={() => navigate("/upload")} className="btn btn-primary btn-lg w-full md:w-auto">
                <Icon name="upload" strokeWidth={2} /> Start with a PDF
              </button>
              <Link
                to="/dashboard"
                className="btn btn-lg w-full border border-bg/25 opacity-90 hover:bg-bg/10 dark:border-ink/20 dark:hover:bg-ink/5 hover:opacity-100 md:w-auto"
              >
                Go to dashboard <Icon name="arrowRight" size={16} />
              </Link>
            </div>
          </div>
        </div>
      </section>

      <footer className="border-t border-line">
        <div className="mx-auto flex max-w-6xl flex-col items-center justify-between gap-4 px-5 py-8 text-sm text-muted sm:flex-row">
          <Logo />
          <nav className="flex gap-5" aria-label="Footer">
            <a href="#features" className="hover:text-ink">Features</a>
            <a href="#how" className="hover:text-ink">How it works</a>
            <Link to="/dashboard" className="hover:text-ink">Dashboard</Link>
          </nav>
          <p className="text-subtle">Built for students · Powered by Google Gemini</p>
        </div>
      </footer>
    </div>
  );
}

function SectionHeading({ eyebrow, title, body }) {
  return (
    <div className="mx-auto max-w-2xl text-center">
      <p className="eyebrow">{eyebrow}</p>
      <h2 className="mt-3 text-3xl font-semibold leading-tight sm:text-[40px]">{title}</h2>
      {body && <p className="mt-4 text-[17px] leading-7 text-muted">{body}</p>}
    </div>
  );
}

function Feature({ icon, title, body, children }) {
  return (
    <div className="card card-hover flex flex-col p-6 sm:p-7">
      <span className="grid h-10 w-10 place-items-center rounded-xl bg-accent-soft text-accent">
        <Icon name={icon} />
      </span>
      <h3 className="mt-5 text-lg font-semibold">{title}</h3>
      <p className="mt-1.5 text-[15px] leading-6 text-muted">{body}</p>
      {children && <div className="mt-auto pt-6"><div className="rounded-xl border border-line bg-sunken/60 p-4">{children}</div></div>}
    </div>
  );
}

/** Illustrated, non-interactive preview of the study workspace. */
function ProductPreview() {
  return (
    <div className="relative mx-auto mt-14 max-w-5xl animate-fade-up sm:mt-20" style={{ animationDelay: "240ms" }} aria-hidden="true">
      <div className="card overflow-hidden shadow-lift">
        <div className="flex items-center gap-2 border-b border-line bg-sunken/70 px-4 py-3">
          <span className="h-2.5 w-2.5 rounded-full bg-ink/15" />
          <span className="h-2.5 w-2.5 rounded-full bg-ink/15" />
          <span className="h-2.5 w-2.5 rounded-full bg-ink/15" />
          <span className="ml-3 truncate text-xs text-subtle">Biology 101: Cell Structure.pdf</span>
        </div>
        <div className="grid md:grid-cols-[1.1fr_1fr]">
          {/* Page */}
          <div className="hidden border-r border-line bg-sunken/40 p-6 md:block">
            <div className="mx-auto max-w-sm rounded-lg bg-white p-6 shadow-soft dark:bg-[#1d2030]">
              <div className="h-3 w-1/2 rounded bg-ink/20" />
              <div className="mt-4 space-y-2">
                {[100, 94, 98, 70].map((w, i) => (
                  <div key={i} className="h-2 rounded bg-ink/10" style={{ width: `${w}%` }} />
                ))}
              </div>
              <div className="mt-3 space-y-2 rounded-md bg-accent/10 p-1.5 ring-1 ring-accent/30">
                <div className="h-2 w-[96%] rounded bg-accent/40" />
                <div className="h-2 w-[80%] rounded bg-accent/40" />
              </div>
              <div className="mt-3 space-y-2">
                {[100, 88, 95, 60, 92, 84].map((w, i) => (
                  <div key={i} className="h-2 rounded bg-ink/10" style={{ width: `${w}%` }} />
                ))}
              </div>
              <p className="mt-5 text-center text-[10px] text-subtle">— 12 —</p>
            </div>
          </div>
          {/* Chat */}
          <div className="flex flex-col p-5 sm:p-6">
            <div className="flex gap-1 rounded-xl bg-sunken p-1 text-xs font-medium">
              <span className="rounded-lg px-3 py-1.5 text-muted">Summary</span>
              <span className="rounded-lg bg-surface px-3 py-1.5 shadow-soft">Chat</span>
              <span className="hidden rounded-lg px-3 py-1.5 text-subtle sm:inline">Quiz</span>
              <span className="hidden rounded-lg px-3 py-1.5 text-subtle sm:inline">Key points</span>
            </div>
            <div className="mt-5 space-y-4 text-[13.5px] leading-6">
              <div className="ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-md bg-accent px-3.5 py-2 text-accent-ink">
                Why do cells need mitochondria?
              </div>
              <div className="flex gap-2.5">
                <span className="mt-0.5 grid h-7 w-7 shrink-0 place-items-center rounded-full bg-accent-soft text-accent">
                  <Icon name="sparkles" size={14} />
                </span>
                <div className="rounded-2xl rounded-tl-md border border-line bg-surface px-3.5 py-2.5 text-ink/90">
                  Mitochondria produce <strong>ATP</strong>, the energy the cell uses for almost everything it does. The
                  more energy a cell needs, the more mitochondria it has.
                  <div className="mt-2.5 flex gap-1.5">
                    <span className="chip chip-accent">Page 12</span>
                    <span className="chip">Page 14</span>
                  </div>
                </div>
              </div>
            </div>
            <div className="mt-auto pt-6">
              <div className="flex items-center gap-2 rounded-xl border border-line bg-surface px-3.5 py-2.5 text-[13px] text-subtle">
                Ask a follow-up…
                <span className="ml-auto grid h-7 w-7 place-items-center rounded-lg text-white" style={{ backgroundImage: "var(--gradient-accent)" }}>
                  <Icon name="send" size={14} strokeWidth={2} />
                </span>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
