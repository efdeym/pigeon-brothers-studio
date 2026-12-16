import { FALLBACK_COUNTRIES } from "../data/countries";
import type { Facets, Filters } from "../types";
import YearStrip from "./YearStrip";

interface Props {
  filters: Filters;
  facets: Facets | null;
  facetsNote: string;
  hasCerts: boolean;
  webReason: string;
  count: number;
  setCount: (n: number) => void;
  web: boolean;
  setWeb: (b: boolean) => void;
  setFilter: <K extends keyof Filters>(key: K, value: Filters[K] | undefined) => void;
  setYears: (from?: number, to?: number) => void;
  clear: () => void;
  onQuickPick: () => void;
  disabled: boolean;
}

const sel = "mt-1 w-full rounded-sm border border-gold/40 bg-black px-3 py-2 text-base text-gold focus:border-amber focus:outline-none";
const lab = "block text-sm text-cream/80";

const WEB_TEXT: Record<string, string> = {
  no_key: "No TMDB key in the backend, so internet search can't run. Copy keys.bat.example to keys.bat, add your key, and start with run_backend.bat.",
  offline: "No internet connection right now.",
};

export default function FilterPanel(p: Props) {
  const { filters: f, facets } = p;
  const num = (v: string) => (v ? Number(v) : undefined);
  const thisYear = new Date().getFullYear();
  const active = Object.keys(f).length;
  const countries = facets?.countries ?? FALLBACK_COUNTRIES;
  return (
    <aside className="space-y-4 rounded-sm border-2 border-gold/60 bg-black/50 p-4 text-base text-cream/90 lg:sticky lg:top-16 lg:max-h-[calc(100vh-5rem)] lg:self-start lg:overflow-y-auto">
      <h2 className="font-display text-xl text-gold">
        🎚️ Filters {active > 0 && <span className="ml-1 rounded-full bg-amber px-2 text-sm text-black">{active}</span>}
      </h2>
      {p.facetsNote && <p className="rounded-sm bg-amber/20 p-2 text-sm text-amber">{p.facetsNote}</p>}

      <YearStrip
        from={f.min_year}
        to={f.max_year}
        min={facets?.years.min ?? 1920}
        max={Math.max(facets?.years.max ?? thisYear, thisYear)}
        onChange={p.setYears}
      />

      <label className={lab}>
        Genre
        <select className={sel} value={f.genres?.[0] ?? ""} onChange={(e) => p.setFilter("genres", e.target.value ? [e.target.value] : undefined)}>
          <option value="">Any genre</option>
          {facets?.genres.map((g) => <option key={g} value={g}>{g}</option>)}
        </select>
      </label>
      <label className={lab}>
        Avoid genre
        <select className={sel} value={f.exclude_genres?.[0] ?? ""} onChange={(e) => p.setFilter("exclude_genres", e.target.value ? [e.target.value] : undefined)}>
          <option value="">Nothing to avoid</option>
          {facets?.genres.map((g) => <option key={g} value={g}>{g}</option>)}
        </select>
      </label>
      <label className={lab}>
        Country
        <select className={sel} value={f.country ?? ""} onChange={(e) => p.setFilter("country", e.target.value || undefined)}>
          <option value="">Any country</option>
          {countries.map((c) => (
            <option key={c.code} value={c.code}>
              {c.name}{c.count ? ` (${c.count} local)` : ""}
            </option>
          ))}
        </select>
        <span className="mt-1 block text-xs text-cream/50">Countries with no local films are searched on the internet.</span>
      </label>
      <label className={lab}>
        Age rating
        <select className={sel} value={f.max_cert ?? ""} onChange={(e) => p.setFilter("max_cert", e.target.value || undefined)}>
          <option value="">Any</option>
          <option value="PG">Family (G, PG)</option>
          <option value="PG-13">Up to PG-13</option>
          <option value="R">Up to R</option>
        </select>
        {f.max_cert && !p.hasCerts && (
          <span className="mt-1 block text-xs text-amber">Age ratings are not downloaded yet: run fetch_extras.py.</span>
        )}
      </label>
      <label className={lab}>
  Length
  <select
    className={sel}
    value={f.max_runtime ?? ""}
    onChange={(e) =>
      p.setFilter("max_runtime", num(e.target.value))
    }
  >
    <option value="">Any length</option>
    <option value="90">Up to 90 min</option>
    <option value="99">Under 100 min</option>
    <option value="120">Up to 2 h</option>
    <option value="150">Up to 2.5 h</option>

    {f.max_runtime !== undefined &&
      ![90, 99, 120, 150].includes(f.max_runtime) && (
        <option value={f.max_runtime}>
          Up to {f.max_runtime} min
        </option>
      )}
  </select>
</label>
      <label className={lab}>
  Minimum TMDB rating
  <select
    className={sel}
    value={f.min_rating ?? ""}
    onChange={(e) =>
      p.setFilter("min_rating", num(e.target.value))
    }
  >
    <option value="">Any</option>
    <option value="6">6+</option>
    <option value="7">7+</option>
    <option value="8">8+</option>

    {f.min_rating !== undefined &&
      ![6, 7, 8].includes(f.min_rating) && (
        <option value={f.min_rating}>
          {Math.abs(
            f.min_rating - Math.round(f.min_rating * 100000) / 100000
          ) < 0.000002 &&
          f.min_rating > Math.round(f.min_rating * 100000) / 100000
            ? `Above ${Math.round(f.min_rating * 100000) / 100000}`
            : `${f.min_rating}+`}
        </option>
      )}
  </select>
</label>
      <label className="flex items-start gap-2 text-sm text-cream/80">
        <input type="checkbox" className="mt-1" checked={p.web} onChange={(e) => p.setWeb(e.target.checked)} />
        <span>
          Search the internet too (TMDB)
          {p.web && p.webReason !== "ok" && (
            <span className="mt-1 block text-xs text-amber">{WEB_TEXT[p.webReason] ?? "Internet search is not ready."}</span>
          )}
        </span>
      </label>

      <button
        onClick={p.onQuickPick}
        disabled={p.disabled}
        className="w-full rounded-sm bg-gold px-4 py-3 font-display text-sm font-extrabold tracking-wider text-black shadow-[0_0_18px_rgba(212,175,55,0.5)] transition hover:bg-amber disabled:opacity-50"
      >
        🎬 RECOMMEND ME A FILM
      </button>
      <button onClick={p.clear} className="w-full rounded-sm border border-gold/50 py-2 text-gold hover:bg-gold/10">
        Clear all filters
      </button>
      <p className="text-xs text-cream/50">
        Filters you set here are strict: they are never loosened silently. There is no profanity data, so "Up to PG-13" is the closest filter.
      </p>
    </aside>
  );
}