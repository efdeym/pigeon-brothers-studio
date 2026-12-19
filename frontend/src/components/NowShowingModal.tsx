import { useState } from "react";
import { X } from "lucide-react";
import { getNowShowing } from "../api";
import type { Filters, Title } from "../types";
import PosterCard from "./PosterCard";

interface Props {
  filters: Filters;
  saved: Set<string>;
  lang: "English" | "Turkish";
  onWatch: (title: Title) => void;
  onClose: () => void;
}

export default function NowShowingModal({ filters, saved, lang, onWatch, onClose }: Props) {
  const [picks, setPicks] = useState<Title[]>([]);
  const [searched, setSearched] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const selectedCountries = [...new Set([...(filters.countries ?? []), ...(filters.country ? [filters.country] : [])])];

  const search = async () => {
    setLoading(true);
    setError("");
    try {
      const result = await getNowShowing({
        genres: filters.genres ?? [],
        genres_all: filters.genres_all ?? false,
        exclude_genres: filters.exclude_genres ?? [],
        lang,
        min_rating: filters.min_rating,
        max_runtime: filters.max_runtime,
        min_year: filters.min_year,
        max_year: filters.max_year,
        max_cert: filters.max_cert,
        countries: selectedCountries,
        exclude_countries: filters.exclude_countries ?? [],
        watch_providers: filters.watch_providers ?? [],
      });
      setPicks(result.picks);
      setSearched(true);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4" onClick={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="now-showing-title"
        onClick={(event) => event.stopPropagation()}
        className="max-h-[90vh] w-full max-w-5xl overflow-y-auto rounded-sm border-2 border-gold bg-cinema p-4 text-cream shadow-[0_0_40px_rgba(212,175,55,0.2)]"
      >
        <div className="mb-4 flex items-center justify-between">
          <h2 id="now-showing-title" className="font-display text-xl text-gold">
            {lang === "Turkish" ? "🎞️ Vizyondakiler" : "🎞️ Now showing"}
          </h2>
          <button onClick={onClose} aria-label={lang === "Turkish" ? "Kapat" : "Close"} className="rounded p-1 text-gold hover:bg-gold/10"><X size={20} /></button>
        </div>
        <div className="mb-4 flex flex-wrap items-end gap-3">
          <button
            onClick={() => void search()}
            disabled={loading}
            className="rounded-sm bg-gold px-4 py-2 font-display text-sm font-bold text-black hover:bg-amber disabled:opacity-50"
          >
            {loading
              ? lang === "Turkish" ? "Yükleniyor…" : "Loading…"
              : lang === "Turkish" ? "Filmleri göster" : "Show films"}
          </button>
        </div>
        {error && <p role="alert" className="mb-3 rounded-sm border border-amber/50 bg-amber/10 p-3 text-amber">{error}</p>}
        {searched && !loading && picks.length === 0 && !error && (
          <p className="rounded-sm border border-gold/30 bg-black/30 p-4 text-center text-cream/80">
            {lang === "Turkish"
              ? "Türkiye için şu anda vizyonda, seçili filtrelere uyan film bulunamadı."
              : "No now-showing films in Turkey match the selected filters."}
          </p>
        )}
        {picks.length > 0 && (
          <div className="grid gap-4 [grid-template-columns:repeat(auto-fill,minmax(230px,1fr))]">
            {picks.map((title) => (
              <PosterCard
                key={title.id}
                title={title}
                saved={saved.has(title.id)}
                disliked={false}
                busy={false}
                lang={lang}
                model=""
                nowShowing
                onWatch={() => onWatch(title)}
                onSwap={() => {}}
                onSeen={() => {}}
                onDislike={() => {}}
              />
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
