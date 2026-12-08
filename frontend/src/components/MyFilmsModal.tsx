import { useEffect, useState } from "react";
import { X } from "lucide-react";
import { getWatched, getWatchlist, posterSrc, searchTitles, sendFeedback } from "../api";
import { ASSETS } from "../config/assets";
import type { Title } from "../types";
import SafeImage from "./SafeImage";

interface Props {
  open: boolean;
  onClose: () => void;
  onRecommend: () => void;
  onWatchlistChanged: (ids: string[]) => void;
}

export default function MyFilmsModal({ open, onClose, onRecommend, onWatchlistChanged }: Props) {
  const [tab, setTab] = useState<"watchlist" | "watched">("watchlist");
  const [items, setItems] = useState<Title[]>([]);
  const [error, setError] = useState("");
  const [text, setText] = useState("");
  const [opts, setOpts] = useState<{ id: string; title: string; year: number }[]>([]);

  const load = () =>
    (tab === "watchlist" ? getWatchlist() : getWatched())
      .then((xs) => {
        setItems(xs);
        setError("");
        if (tab === "watchlist") onWatchlistChanged(xs.map((x) => x.id));
      })
      .catch((e: Error) => setError(e.message));

  useEffect(() => {
    if (open) void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, tab]);

  useEffect(() => {
    if (!text.trim()) {
      setOpts([]);
      return;
    }
    const t = setTimeout(() => searchTitles(text.trim()).then(setOpts).catch(() => setOpts([])), 250);
    return () => clearTimeout(t);
  }, [text]);

  const act = async (t: Title, action: string) => {
    await sendFeedback({ title_id: t.id, title: t.title, action, card: t });
    await load();
  };
  const addWatched = async (o: { id: string; title: string }) => {
    await sendFeedback({ title_id: o.id, title: o.title, action: "watched" });
    setText("");
    setOpts([]);
    await load();
  };

  if (!open) return null;
  const tabBtn = (k: "watchlist" | "watched", label: string) => (
    <button
      onClick={() => setTab(k)}
      className={`rounded-sm px-4 py-1.5 font-mono text-sm ${tab === k ? "bg-gold text-black" : "border border-gold/50 text-gold"}`}
    >
      {label}
    </button>
  );
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4" onClick={onClose}>
      <div onClick={(e) => e.stopPropagation()} className="max-h-[85vh] w-full max-w-lg overflow-y-auto rounded-sm border-2 border-gold bg-cinema p-4">
        <div className="mb-3 flex items-center justify-between">
          <h2 className="font-display text-xl text-gold">🍿 My films</h2>
          <button onClick={onClose} aria-label="Close"><X size={18} className="text-gold" /></button>
        </div>
        <div className="mb-3 flex gap-2">{tabBtn("watchlist", "Watchlist")}{tabBtn("watched", "Watched")}</div>

        {tab === "watched" && (
          <div className="relative mb-3">
            <input
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder="Add a film you've watched…"
              className="w-full rounded-sm border border-gold/40 bg-black px-3 py-2 text-base text-gold focus:border-amber focus:outline-none"
            />
            {opts.length > 0 && (
              <ul className="absolute z-10 mt-1 w-full rounded-sm border border-gold/60 bg-black">
                {opts.map((o) => (
                  <li key={o.id}>
                    <button onClick={() => addWatched(o)} className="w-full px-3 py-1.5 text-left text-cream hover:bg-gold/20">
                      {o.title} <span className="text-cream/50">({o.year})</span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
            <button
              disabled={items.length === 0}
              onClick={() => {
                onClose();
                onRecommend();
              }}
              className="mt-2 w-full rounded-sm bg-gold py-2 font-display text-sm font-bold tracking-wider text-black hover:bg-amber disabled:opacity-40"
            >
              🎯 RECOMMEND FROM MY WATCHED FILMS
            </button>
          </div>
        )}

        {error && <p className="text-amber">{error}</p>}
        {!error && items.length === 0 && <p className="text-sm text-cream/60">Nothing here yet.</p>}
        <ul className="space-y-2">
          {items.map((t) => (
            <li key={t.id} className="flex items-center gap-3 rounded-sm border border-gold/30 p-2">
              <SafeImage srcs={[posterSrc(t.poster), ASSETS.images.posters[0]].filter((s): s is string => Boolean(s))} alt={t.title} className="h-16 w-11 object-cover" />
              <div className="flex-1">
                <p className="font-display text-sm text-gold">{t.title}</p>
                <p className="font-mono text-xs text-cream/60">{t.year}</p>
              </div>
              {tab === "watchlist" && (
                <button onClick={() => act(t, "watched")} className="font-mono text-xs text-amber underline">watched</button>
              )}
              <button onClick={() => act(t, tab === "watchlist" ? "unwatchlist" : "unwatched")} className="font-mono text-xs text-cream/60 underline hover:text-cream">
                remove
              </button>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}