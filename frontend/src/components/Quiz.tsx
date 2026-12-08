import { useState } from "react";
import { AnimatePresence, motion } from "framer-motion";

interface Option {
  value: string;
  emoji: string;
  label: string;
}
interface Question {
  key: string;
  title: string;
  options: Option[];
}

const QUESTIONS: Question[] = [
  {
    key: "atmosphere",
    title: "If you were standing in a movie scene right now, where would you be?",
    options: [
      { value: "A", emoji: "🌧️", label: "Rainy neon streets at night" },
      { value: "B", emoji: "🔥", label: "By the fireplace with an old mystery" },
      { value: "C", emoji: "🚆", label: "Window seat on a speeding train" },
      { value: "D", emoji: "🎉", label: "A chaotic, crowded party" },
    ],
  },
  {
    key: "brain",
    title: "How hard should your brain work tonight?",
    options: [
      { value: "light", emoji: "🍿", label: "10%: pure popcorn mode" },
      { value: "medium", emoji: "🧩", label: "50%: keep me guessing" },
      { value: "deep", emoji: "📓", label: "90%: notebook out, theory time" },
    ],
  },
  {
    key: "character",
    title: "What gets you most in a character?",
    options: [
      { value: "wit", emoji: "🧠", label: "A brilliant mind" },
      { value: "tragic", emoji: "💔", label: "A tragic past" },
      { value: "humor", emoji: "😏", label: "Their sense of humor" },
      { value: "chaos", emoji: "🌀", label: "Chaotic energy" },
    ],
  },
    {
    key: "time",
    title: "How much time do you have tonight?",
    options: [
      { value: "short", emoji: "⏱️", label: "Under 100 minutes" },
      { value: "medium", emoji: "🎬", label: "About two hours" },
      { value: "long", emoji: "🌙", label: "All night, no limit" },
    ],
  },
];

export default function Quiz({ onDone }: { onDone: (answers: Record<string, string>) => void }) {
  const [step, setStep] = useState(0);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const q = QUESTIONS[step];

  const pick = (value: string) => {
    const next = { ...answers, [q.key]: value };
    setAnswers(next);
    if (step === QUESTIONS.length - 1) onDone(next);
    else setStep(step + 1);
  };

  return (
    <div className="rounded-sm border-2 border-gold/60 bg-black/40 p-4">
      <div className="mb-3 flex items-center justify-center gap-2">
        {QUESTIONS.map((_, i) => (
          <div
            key={i}
            className={`flex h-7 w-10 items-center justify-between border-2 px-0.5 ${
              i <= step ? "border-gold bg-gold/20" : "border-gold/30"
            }`}
          >
            <span className="h-2 w-1 bg-gold/60" />
            <span className="h-2 w-1 bg-gold/60" />
          </div>
        ))}
      </div>
      <AnimatePresence mode="wait">
        <motion.div
          key={step}
          initial={{ opacity: 0, x: 30 }}
          animate={{ opacity: 1, x: 0 }}
          exit={{ opacity: 0, x: -30 }}
          transition={{ duration: 0.25 }}
        >
          <p className="mb-1 text-center font-mono text-xs text-amber">
            FRAME {step + 1} / {QUESTIONS.length}
          </p>
          <h3 className="mb-4 text-center font-display text-lg text-gold">{q.title}</h3>
          <div className="grid gap-2 sm:grid-cols-2">
            {q.options.map((o) => (
              <button
                key={o.value}
                onClick={() => pick(o.value)}
                className="flex items-center gap-3 rounded-sm border border-gold/40 bg-white/5 px-4 py-3 text-left text-sm transition hover:border-amber hover:bg-gold/10"
              >
                <span className="text-2xl">{o.emoji}</span>
                {o.label}
              </button>
            ))}
          </div>
        </motion.div>
      </AnimatePresence>
    </div>
  );
}
