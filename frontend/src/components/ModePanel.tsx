export type ModeKind = "new" | "chat" | "undecided" | "quiz" | "zodiac" | "watched" | "films" | "now-showing";

const MODES: { kind: ModeKind; icon: string; title: string; tag: string }[] = [
  { kind: "now-showing", icon: "🎞️", title: "Vizyondakiler", tag: "Şu anda sinemalarda" },
  { kind: "undecided", icon: "🤷", title: "Can't decide?", tag: "Tell me a film you love" },
  { kind: "quiz", icon: "🎲", title: "Vibe Test", tag: "4 questions, 1 archetype" },
  { kind: "zodiac", icon: "🔮", title: "Zodiac", tag: "Your sign picks the film" },
  { kind: "watched", icon: "🎯", title: "From my films", tag: "Based on what I've watched" },
  { kind: "films", icon: "🍿", title: "My films", tag: "Watchlist and watched" },
];

interface Props {
  onPick: (k: ModeKind) => void;
  disabled: boolean;
}

export default function ModePanel({ onPick, disabled }: Props) {
  return (
    <aside className="flex flex-row flex-wrap gap-3 lg:flex-col lg:self-start lg:pt-2">
      <button
        onClick={() => onPick("new")}
        disabled={disabled}
        className="rounded-sm bg-gold px-4 py-3 font-display text-sm font-extrabold tracking-wider text-black shadow-[0_0_18px_rgba(212,175,55,0.5)] transition hover:bg-amber disabled:opacity-50"
      >
        ✨ NEW CHAT
      </button>
      {MODES.map((m) => (
        <button
          key={m.kind}
          onClick={() => onPick(m.kind)}
          disabled={disabled}
          className="rounded-sm border-2 border-double border-gold bg-gradient-to-b from-velvet2 to-velvet px-3 py-2 text-left transition hover:-translate-y-0.5 hover:shadow-[0_0_18px_rgba(255,183,3,0.4)] disabled:opacity-50"
        >
          <span className="font-display text-sm font-extrabold text-gold">
            {m.icon} {m.title}
          </span>
          <span className="block font-mono text-[11px] text-cream/80">{m.tag}</span>
        </button>
      ))}
    </aside>
  );
}