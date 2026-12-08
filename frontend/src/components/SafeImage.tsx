import { useState } from "react";
import type { CSSProperties } from "react";

interface Props {
  srcs: string[]; // tried in order; the last one is the "expected file" shown in the wireframe
  alt: string;
  hint?: string;
  className?: string;
  style?: CSSProperties;
}

export default function SafeImage({ srcs, alt, hint, className = "", style }: Props) {
  const [idx, setIdx] = useState(0);
  const src = srcs[idx];

  if (!src) {
    return (
      <div
        className={`flex flex-col items-center justify-center gap-1 border border-dashed border-gold/60 bg-black/40 p-2 text-center font-mono text-[10px] text-gold/80 ${className}`}
        style={style}
      >
        <span className="break-all">{srcs[srcs.length - 1]}</span>
        {hint && <span className="opacity-70">{hint}</span>}
      </div>
    );
  }
  return <img src={src} alt={alt} className={className} style={style} onError={() => setIdx((i) => i + 1)} />;
}