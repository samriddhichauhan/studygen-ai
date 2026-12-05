// Fixed sample content for previewing the Quiz and Key Points experiences
// before their backend exists. Always shown under a "Sample" label and never
// presented as generated from the student's document.

export const SAMPLE_QUIZ = {
  title: "How learning sticks",
  questions: [
    {
      question: "Which study technique is most strongly linked to long-term retention?",
      options: ["Re-reading notes", "Highlighting key passages", "Retrieval practice (self-testing)", "Studying with music"],
      answer: 2,
      difficulty: "easy",
      explanation:
        "Pulling information out of memory strengthens it far more than reviewing it again. That's why quizzing yourself beats re-reading.",
    },
    {
      question: "What does 'spaced repetition' mean?",
      options: [
        "Reviewing material at increasing intervals over time",
        "Studying one subject for many hours in a row",
        "Repeating a fact out loud several times",
        "Taking a long break before every exam",
      ],
      answer: 0,
      difficulty: "medium",
      explanation:
        "Reviewing just as you're about to forget (after a day, then a few days, then a week) builds durable memories with less total study time.",
    },
    {
      question: "Interleaving is when you…",
      options: [
        "Study only your weakest topic",
        "Mix different topics or problem types in one session",
        "Explain a topic to someone else",
        "Summarise each chapter in one sentence",
      ],
      answer: 1,
      difficulty: "hard",
      explanation:
        "Mixing problem types forces you to choose the right method each time, which improves transfer to exams even though it feels harder.",
    },
  ],
};

export const SAMPLE_KEY_POINTS = [
  {
    type: "topics",
    items: [
      { term: "Retrieval practice", detail: "testing yourself instead of re-reading" },
      { term: "Spaced repetition", detail: "reviewing at growing intervals" },
      { term: "Interleaving", detail: "mixing topics within a session" },
    ],
  },
  {
    type: "definitions",
    items: [
      { term: "Forgetting curve", detail: "the rapid drop in recall after learning, unless information is reviewed" },
      { term: "Desirable difficulty", detail: "a learning challenge that feels harder but improves long-term retention" },
    ],
  },
  {
    type: "formulas",
    items: [{ term: "R = e^(−t / S)", detail: "Ebbinghaus model: retention R falls with time t; S is the memory's strength." }],
  },
  {
    type: "concepts",
    items: [
      { term: "Encoding vs. retrieval", detail: "getting information in is only half of learning; practising getting it out is the other half" },
    ],
  },
  {
    type: "facts",
    items: [{ term: "Sleep consolidates memory", detail: "reviewing before sleep helps new material stick" }],
  },
];
