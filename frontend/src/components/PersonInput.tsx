import { useEffect, useState } from "react";
import { searchPeople } from "../api";

interface Props {
  value?: string;
  onChange: (name?: string) => void;
}

export default function PersonInput({ value, onChange }: Props) {
  const [text, setText] = useState(value ?? "");
  const [opts, setOpts] = useState<string[]>([]);
  const [open, setOpen] = useState(false);

  useEffect(() => setText(value ?? ""), [value]);
  useEffect(() => {
    if (!text.trim() || text === value) {
      setOpts([]);
      return;
    }
    const t = setTimeout(() => {
      searchPeople(text.trim()).then(setOpts).catch(() => setOpts([]));
    }, 250);
    return () => clearTimeout(t);
  }, [text, value]);

  const pick = (name: string) => {
    setText(name);
    setOpen(false);
    onChange(name);
  };

  return (
    <div className="relative">
      <input
        value={text}
        placeholder="Start typing a name…"
        onChange={(e) => {
          setText(e.target.value);
          setOpen(true);
          if (!e.target.value.trim()) onChange(undefined);
        }}
        onKeyDown={(e) => e.key === "Enter" && text.trim() && pick(text.trim())}
        onBlur={() => setTimeout(() => setOpen(false), 150)}
        className="w-full rounded-sm border border-gold/40 bg-black px-3 py-2 text-base text-gold focus:border-amber focus:outline-none"
      />
      {open && opts.length > 0 && (
        <ul className="absolute z-20 mt-1 max-h-56 w-full overflow-y-auto rounded-sm border border-gold/60 bg-black text-base">
          {opts.map((o) => (
            <li key={o}>
              <button onMouseDown={() => pick(o)} className="w-full px-3 py-1.5 text-left text-cream hover:bg-gold/20">
                {o}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}