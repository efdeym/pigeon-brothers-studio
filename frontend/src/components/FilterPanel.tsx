import { useState } from "react";
import { FALLBACK_COUNTRIES } from "../data/countries";
import { countryOptions, normalizeSearch } from "../data/countryOptions";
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
const checkbox = "h-4 w-4 accent-amber [color-scheme:dark]";
const searchInput = "mt-1 w-full rounded-sm border border-gold/70 bg-[#292929] px-3 py-2 text-sm text-cream placeholder:text-cream/45 focus:border-amber focus:outline-none";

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
  const selectedGenres = f.genres ?? [];
  const selectedAvoidGenres = f.exclude_genres ?? [];
  const selectedCountries = [...new Set([...(f.countries ?? []), ...(f.country ? [f.country] : [])])];
  const [genreSearch, setGenreSearch] = useState("");
  const [avoidSearch, setAvoidSearch] = useState("");
  const [countrySearch, setCountrySearch] = useState("");
  const countryChoices = countryOptions(countries);
  const genreChoices = Array.from(new Set([...(facets?.genres ?? []), ...selectedGenres]));
  const visibleGenres = genreChoices.filter((genre) => normalizeSearch(genre).includes(normalizeSearch(genreSearch)));
  const visibleAvoidGenres = (facets?.genres ?? []).filter((genre) => normalizeSearch(genre).includes(normalizeSearch(avoidSearch)));
  const visibleCountries = countryChoices.filter((country) =>
    normalizeSearch(country.name).includes(normalizeSearch(countrySearch)),
  );
  const optionClass = (selected: boolean) =>
    `flex items-center gap-2 rounded-sm border px-2 py-1 ${selected ? "border-[#E8C547] bg-[#D4AF37]/10" : "border-transparent"}`;
  const toggleValue = (selected: string[], value: string, checked: boolean) => {
    const next = new Set(selected);
    if (checked) next.add(value);
    else next.delete(value);
    return [...next];
  };
  return (
    <aside className="min-w-0 space-y-4 rounded-sm border-2 border-gold/60 bg-black/50 p-4 text-base text-cream/90 lg:sticky lg:top-16 lg:h-[calc(100vh-5rem)] lg:max-h-[calc(100vh-5rem)] lg:self-start lg:overflow-y-auto">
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

      <fieldset className={lab}>
        <legend>Genre <span className="text-xs text-cream/50">(choose any number)</span></legend>
        <input aria-label="Search genres" value={genreSearch} onChange={(e) => setGenreSearch(e.target.value)} placeholder="Search genres..." className={searchInput} />
        <div className="mt-1 max-h-40 overflow-y-auto rounded-sm border border-gold/40 bg-black px-2 py-2">
          <label className={optionClass(selectedGenres.length === 0)}>
            <input
              type="checkbox"
              className={checkbox}
              checked={selectedGenres.length === 0}
              onChange={() => p.setFilter("genres", undefined)}
            />
            Any genre
          </label>
          {visibleGenres.map((genre) => (
            <label key={genre} className={optionClass(selectedGenres.includes(genre))}>
              <input
                type="checkbox"
                className={checkbox}
                checked={selectedGenres.includes(genre)}
                onChange={(e) => p.setFilter("genres", toggleValue(selectedGenres, genre, e.target.checked))}
              />
              {genre}
            </label>
          ))}
        </div>
      </fieldset>
      <fieldset className={lab}>
        <legend>Avoid genre <span className="text-xs text-cream/50">(choose any number)</span></legend>
        <input aria-label="Search avoid genres" value={avoidSearch} onChange={(e) => setAvoidSearch(e.target.value)} placeholder="Search genres..." className={searchInput} />
        <div className="mt-1 max-h-32 overflow-y-auto rounded-sm border border-gold/40 bg-black px-2 py-2">
          <label className={optionClass(selectedAvoidGenres.length === 0)}>
            <input
              type="checkbox"
              className={checkbox}
              checked={selectedAvoidGenres.length === 0}
              onChange={() => p.setFilter("exclude_genres", undefined)}
            />
            Nothing to avoid
          </label>
          {visibleAvoidGenres.map((genre) => (
            <label key={genre} className={optionClass(selectedAvoidGenres.includes(genre))}>
              <input
                type="checkbox"
                className={checkbox}
                checked={selectedAvoidGenres.includes(genre)}
                onChange={(e) => p.setFilter(
                  "exclude_genres",
                  toggleValue(selectedAvoidGenres, genre, e.target.checked),
                )}
              />
              {genre}
            </label>
          ))}
        </div>
      </fieldset>
      <fieldset className={lab}>
        <legend>Country <span className="text-xs text-cream/50">(choose any number)</span></legend>
        <input aria-label="Search countries" value={countrySearch} onChange={(e) => setCountrySearch(e.target.value)} placeholder="Search countries..." className={searchInput} />
        <div className="mt-1 max-h-40 overflow-y-auto rounded-sm border border-gold/40 bg-black px-2 py-2">
          <label className={optionClass(selectedCountries.length === 0)}>
            <input
              type="checkbox"
              className={checkbox}
              checked={selectedCountries.length === 0}
              onChange={() => p.setFilter("countries", undefined)}
            />
            Any country
          </label>
          {visibleCountries.map((country) => (
            <label key={country.code} className={optionClass(selectedCountries.includes(country.code))}>
              <input
                type="checkbox"
                className={checkbox}
                checked={selectedCountries.includes(country.code)}
                onChange={(e) => p.setFilter(
                  "countries",
                  toggleValue(selectedCountries, country.code, e.target.checked),
                )}
              />
              {country.name}{country.count ? ` (${country.count} local)` : ""}
            </label>
          ))}
        </div>
        <span className="mt-1 block text-xs text-cream/50">Countries with no local films are searched on the internet.</span>
      </fieldset>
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
        <input type="checkbox" className={`mt-1 ${checkbox}`} checked={p.web} onChange={(e) => p.setWeb(e.target.checked)} />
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