import { useState } from "react";
import { Bookmark, Lightbulb, LightbulbOff, Volume2, VolumeX } from "lucide-react";
import { useCinemaAudio } from "../hooks/useCinemaAudio";

interface Props {
  dim: boolean;
  onToggleDim: () => void;
  onWatchlist: () => void;
}

function Row(p: {
  label: string;
  muted: boolean;
  vol: number;
  onMute: (m: boolean) => void;
  onVol: (v: number) => void;
}) {
  return (
    <div>
      <label className="flex items-center justify-between">
        <span>{p.label}</span>
        <input type="checkbox" checked={!p.muted} onChange={(e) => p.onMute(!e.target.checked)} />
      </label>
      <input
        type="range"
        min={0}
        max={100}
        value={Math.round(p.vol * 100)}
        disabled={p.muted}
        onChange={(e) => p.onVol(Number(e.target.value) / 100)}
        className="mt-1 w-full accent-[#D4AF37]"
      />
    </div>
  );
}

export default function ControlBar({ dim, onToggleDim, onWatchlist }: Props) {
  const { settings: s, update } = useCinemaAudio();
  const [open, setOpen] = useState(false);
  const btn =
    "flex items-center gap-1.5 rounded-sm border border-gold/60 bg-black/60 px-3 py-1.5 font-mono text-xs tracking-wider text-gold backdrop-blur transition hover:bg-gold/10";
  const allMuted = s.sfxMuted && s.ambientMuted;
  return (
    <div className="fixed right-3 top-3 z-30 flex flex-wrap justify-end gap-2">
      <button className={btn} onClick={onWatchlist}>
        <Bookmark size={14} /> WATCHLIST
      </button>
      <div className="relative">
        <button className={btn} onClick={() => setOpen((o) => !o)}>
          {allMuted ? <VolumeX size={14} /> : <Volume2 size={14} />} SOUND
        </button>
        {open && (
          <div className="absolute right-0 top-full mt-2 w-64 space-y-3 rounded-sm border border-gold/60 bg-black/90 p-3 font-mono text-xs text-gold">
            <Row
              label="Background hum"
              muted={s.ambientMuted}
              vol={s.ambientVol}
              onMute={(m) => update({ ambientMuted: m })}
              onVol={(v) => update({ ambientVol: v })}
            />
            <Row
              label="Sound effects"
              muted={s.sfxMuted}
              vol={s.sfxVol}
              onMute={(m) => update({ sfxMuted: m })}
              onVol={(v) => update({ sfxVol: v })}
            />
          </div>
        )}
      </div>
      <button className={btn} onClick={onToggleDim}>
        {dim ? <LightbulbOff size={14} /> : <Lightbulb size={14} />} HOUSE LIGHTS: {dim ? "DIM" : "BRIGHT"}
      </button>
    </div>
  );
}