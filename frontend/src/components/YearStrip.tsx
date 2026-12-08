import { useEffect, useRef, useState } from "react";

interface Props {
  from?: number;
  to?: number;
  min: number;
  max: number;
  onChange: (from?: number, to?: number) => void;
}

export default function YearStrip({ from, to, min, max, onChange }: Props) {
  const [anchor, setAnchor] = useState<number | null>(null);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (el) el.scrollLeft = el.scrollWidth; // start at the recent end
  }, [min, max]);

  const years = Array.from({ length: max - min + 1 }, (_, i) => min + i);
  const inRange = (y: number) => (from === undefined && to === undefined ? false : y >= (from ?? 0) && y <= (to ?? 9999));
  const click = (y: number) => {
    if (anchor === null) {
      setAnchor(y);
      onChange(y, y);
    } else {
      onChange(Math.min(anchor, y), Math.max(anchor, y));
      setAnchor(null);
    }
  };
  const label = from === undefined && to === undefined ? "Any year" : from === to ? `${from}` : `${from} – ${to}`;

  return (
    <div>
      <div className="mb-1 flex items-center justify-between">
        <span className="font-display text-lg text-amber">{label}</span>
        {(from !== undefined || to !== undefined) && (
          <button
            onClick={() => {
              setAnchor(null);
              onChange(undefined, undefined);
            }}
            className="text-sm text-cream/60 underline hover:text-cream"
          >
            clear
          </button>
        )}
      </div>
      <div ref={ref} className="flex overflow-x-auto rounded-sm bg-black py-1">
        {years.map((y) => (
          <button
            key={y}
            onClick={() => click(y)}
            className={`flex h-16 w-12 shrink-0 flex-col items-center justify-between border-x border-black py-1 transition ${
              inRange(y) ? "bg-amber text-black" : "bg-[#2b2118] text-cream/80 hover:bg-[#3a2c20]"
            }`}
          >
            <span className="h-1.5 w-4 rounded-sm bg-cinema" />
            <span className="font-mono text-sm">{y}</span>
            <span className="h-1.5 w-4 rounded-sm bg-cinema" />
          </button>
        ))}
      </div>
      <p className="mt-1 text-xs text-cream/50">
        {anchor === null ? "Click a start year, then an end year." : "Now click the end year."}
      </p>
    </div>
  );
}