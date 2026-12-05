import { useState } from "react";
import Icon from "../../components/Icon";
import QuizPlayer from "../quiz/QuizPlayer";
import KeyPointsView from "../keypoints/KeyPointsView";
import { SAMPLE_KEY_POINTS, SAMPLE_QUIZ } from "./samples";

const FEATURES = {
  quiz: {
    icon: "quiz",
    title: "Quizzes are coming soon",
    body: "StudyGen will write multiple-choice questions from this document, explain every answer, and link each one to its page.",
    bullets: ["Four options per question", "Easy, medium and hard questions", "Score summary and explanations", "Retake any time"],
    sampleLabel: "Try a sample quiz",
  },
  keypoints: {
    icon: "bulb",
    title: "Key points are coming soon",
    body: "StudyGen will pull this document's important topics, definitions, formulas and facts into one page for quick revision.",
    bullets: ["Important topics", "Definitions and formulas", "Key concepts", "Must-know facts with page links"],
    sampleLabel: "Preview sample notes",
  },
};

/**
 * Placeholder for features whose backend isn't built yet. Offers a clearly
 * labelled sample so the experience can be tried without implying it was
 * generated from the student's PDF.
 */
export default function ComingSoonPanel({ feature, onAsk }) {
  const f = FEATURES[feature];
  const [sample, setSample] = useState(false);

  if (sample) {
    return (
      <div className="px-5 py-6 sm:px-8">
        <div className="mx-auto mb-6 flex max-w-2xl items-center justify-between gap-3 rounded-xl border border-warn/30 bg-warn/10 px-4 py-2.5 text-sm">
          <span>
            <span className="font-semibold text-warn">Sample</span>{" "}
            <span className="text-muted">General study-skills content, not generated from your document.</span>
          </span>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => setSample(false)}>
            Close
          </button>
        </div>
        {feature === "quiz" ? <QuizPlayer quiz={SAMPLE_QUIZ} /> : <KeyPointsView sections={SAMPLE_KEY_POINTS} />}
      </div>
    );
  }

  return (
    <div className="mx-auto flex min-h-full max-w-xl flex-col justify-center px-5 py-10 sm:px-8">
      <div className="flex items-center gap-3">
        <span className="grid h-12 w-12 place-items-center rounded-2xl bg-sunken text-muted">
          <Icon name={f.icon} size={22} />
        </span>
        <span className="chip chip-soon">Coming soon</span>
      </div>
      <h2 className="mt-5 text-2xl font-semibold">{f.title}</h2>
      <p className="mt-2 leading-7 text-muted">{f.body}</p>
      <ul className="mt-5 grid gap-2 sm:grid-cols-2">
        {f.bullets.map((b) => (
          <li key={b} className="flex items-center gap-2 text-sm">
            <Icon name="check" size={15} className="text-accent" strokeWidth={2.2} /> {b}
          </li>
        ))}
      </ul>
      <div className="mt-8 flex flex-wrap gap-2">
        <button type="button" className="btn btn-secondary btn-md" onClick={() => setSample(true)}>
          <Icon name="eye" size={17} /> {f.sampleLabel}
        </button>
        <button type="button" className="btn btn-ghost btn-md" onClick={onAsk}>
          <Icon name="chat" size={17} /> Ask the tutor instead
        </button>
      </div>
      <p className="mt-4 text-[13px] text-subtle">
        Until then, try asking: “Quiz me on this document” or “List the key definitions.”
      </p>
    </div>
  );
}
