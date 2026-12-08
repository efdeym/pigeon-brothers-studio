const SIGNS = [
  ["aries", "♈", "Aries"],
  ["taurus", "♉", "Taurus"],
  ["gemini", "♊", "Gemini"],
  ["cancer", "♋", "Cancer"],
  ["leo", "♌", "Leo"],
  ["virgo", "♍", "Virgo"],
  ["libra", "♎", "Libra"],
  ["scorpio", "♏", "Scorpio"],
  ["sagittarius", "♐", "Sagittarius"],
  ["capricorn", "♑", "Capricorn"],
  ["aquarius", "♒", "Aquarius"],
  ["pisces", "♓", "Pisces"],
] as const;

export default function ZodiacPicker({ onPick }: { onPick: (key: string, label: string) => void }) {
  return (
    <div className="rounded-sm border-2 border-gold/60 bg-black/40 p-4">
      <h3 className="mb-3 text-center font-display text-lg text-gold">Which star are you under?</h3>
      <div className="grid grid-cols-3 gap-2 sm:grid-cols-4">
        {SIGNS.map(([key, glyph, label]) => (
          <button
            key={key}
            onClick={() => onPick(key, label)}
            className="flex flex-col items-center rounded-sm border border-gold/40 bg-white/5 py-3 transition hover:border-amber hover:bg-gold/10"
          >
            <span className="text-2xl text-amber">{glyph + "\uFE0E"}</span>
            <span className="font-mono text-xs">{label}</span>
          </button>
        ))}
      </div>
    </div>
  );
}