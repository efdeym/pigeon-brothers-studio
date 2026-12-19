import { useState } from "react";
import { X } from "lucide-react";
import { getNowShowing } from "../api";
import { countryOptions } from "../data/countryOptions";
import type { Filters, Title } from "../types";
import PosterCard from "./PosterCard";

interface Props {
  countries: { code: string; name: string; count: number }[];
  filters: Filters;
  saved: Set<string>;
  onWatch: (title: Title) => void;
  onClose: () => void;
}

export default function NowShowingModal({ countries, filters, saved, onWatch, onClose }: Props) {
  const [region, setRegion] = useState("TR");
  const [picks, setPicks] = useState<Title[]>([]);
  const [searched, setSearched] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const options = countryOptions(countries);
  const selectedCountry = options.find((country) => country.code === region)?.name ?? "Türkiye";

  const search = async () => {
    setLoading(true);
    setError("");
    try {
      const result = await getNowShowing({
        region,
        genres: filters.genres ?? [],
        genres_all: filters.genres_all ?? false,
        exclude_genres: filters.exclude_genres ?? [],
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
          <h2 id="now-showing-title" className="font-display text-xl text-gold">🎞️ Vizyondakiler</h2>
          <button onClick={onClose} aria-label="Kapat" className="rounded p-1 text-gold hover:bg-gold/10"><X size={20} /></button>
        </div>
        <div className="mb-4 flex flex-wrap items-end gap-3">
          <label className="min-w-[220px] flex-1 text-sm text-cream/80">
            Ülke
            <select
              value={region}
              onChange={(event) => {
                setRegion(event.target.value);
                setSearched(false);
                setPicks([]);
              }}
              className="mt-1 w-full rounded-sm border border-gold/70 bg-[#292929] px-3 py-2 text-cream focus:border-amber focus:outline-none"
            >
              {options.map((country) => <option key={country.code} value={country.code}>{country.name}</option>)}
            </select>
          </label>
          <button
            onClick={() => void search()}
            disabled={loading}
            className="rounded-sm bg-gold px-4 py-2 font-display text-sm font-bold text-black hover:bg-amber disabled:opacity-50"
          >
            {loading ? "Yükleniyor…" : "Filmleri göster"}
          </button>
        </div>
        {error && <p role="alert" className="mb-3 rounded-sm border border-amber/50 bg-amber/10 p-3 text-amber">{error}</p>}
        {searched && !loading && picks.length === 0 && !error && (
          <p className="rounded-sm border border-gold/30 bg-black/30 p-4 text-center text-cream/80">
            {selectedCountry} için şu anda vizyonda, seçili tür filtrelerine uyan film bulunamadı.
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
                lang="Turkish"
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
