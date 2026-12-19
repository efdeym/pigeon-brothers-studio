import { useEffect, useState } from "react";
import type { ReactNode } from "react";
import { ChevronDown, X } from "lucide-react";
import { getWatchProviders } from "../api";
import { FALLBACK_COUNTRIES } from "../data/countries";
import { countryOptions, normalizeSearch } from "../data/countryOptions";
import type { Facets, Filters, WatchProvider } from "../types";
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
  lang: "English" | "Turkish";
  openSections: Record<string, boolean>;
  onToggleSection: (section: string) => void;
  setFilter: <K extends keyof Filters>(key: K, value: Filters[K] | undefined) => void;
  setProviderSelection: (providers: WatchProvider[]) => void;
  setYears: (from?: number, to?: number) => void;
  clear: () => void;
  onQuickPick: () => void;
  disabled: boolean;
}

type SectionId =
  | "period"
  | "genres"
  | "avoid"
  | "countries"
  | "platform"
  | "age"
  | "runtime"
  | "rating"
  | "internet";

interface Chip {
  id: string;
  label: string;
  remove: () => void;
}

interface ProviderSearchState {
  region: string;
  results: WatchProvider[];
  error?: string;
}

const THIS_YEAR = new Date().getFullYear();
const checkbox = "h-4 w-4 accent-amber [color-scheme:dark]";
const searchInput = "mt-1 w-full rounded-sm border border-gold/70 bg-[#292929] px-3 py-2 text-sm text-cream placeholder:text-cream/45 focus:border-amber focus:outline-none";
const optionClass = (selected: boolean) =>
  `flex items-center gap-2 rounded-sm border px-2 py-1 ${selected ? "border-[#E8C547] bg-[#D4AF37]/10" : "border-transparent"}`;
const choiceClass = (selected: boolean) =>
  `w-full rounded-sm border px-2 py-1 text-left ${selected ? "border-[#E8C547] bg-[#D4AF37]/10" : "border-transparent hover:border-gold/40"}`;

const WEB_TEXT: Record<string, string> = {
  no_key: "No TMDB key in the backend, so internet search can't run. Copy keys.bat.example to keys.bat, add your key, and start with run_backend.bat.",
  offline: "No internet connection right now.",
};

function AccordionSection({
  id,
  title,
  count,
  open,
  onToggle,
  children,
}: {
  id: SectionId;
  title: string;
  count: number;
  open: boolean;
  onToggle: () => void;
  children: ReactNode;
}) {
  return (
    <section className="rounded-sm border border-gold/30 bg-black/20">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={`filter-section-${id}`}
        onClick={onToggle}
        className="flex w-full items-center justify-between gap-2 px-2 py-2 text-left font-display text-sm text-gold hover:bg-gold/5"
      >
        <span>{title}{count > 0 ? ` (${count})` : ""}</span>
        <ChevronDown size={16} className={`shrink-0 transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
      {open && <div id={`filter-section-${id}`} className="px-2 pb-2">{children}</div>}
    </section>
  );
}

export default function FilterPanel(p: Props) {
  const { filters: f, facets } = p;
  const countries = countryOptions(facets?.countries ?? FALLBACK_COUNTRIES);
  const countryNames = new Map(countries.map((country) => [country.code, country.name]));
  const selectedGenres = f.genres ?? [];
  const selectedAvoidGenres = f.exclude_genres ?? [];
  const selectedCountries = [...new Set([...(f.countries ?? []), ...(f.country ? [f.country] : [])])];
  const selectedProviders = f.watch_providers ?? [];
  const hasSelectedProviders = selectedProviders.length > 0;
  const watchRegion = f.country ?? f.countries?.[0] ?? "TR";
  const genreChoices = Array.from(new Set([...(facets?.genres ?? []), ...selectedGenres]));
  const [genreSearch, setGenreSearch] = useState("");
  const [avoidSearch, setAvoidSearch] = useState("");
  const [countrySearch, setCountrySearch] = useState("");
  const [providerSearch, setProviderSearch] = useState("");
  const [providerState, setProviderState] = useState<ProviderSearchState | null>(null);
  const [providerCatalog, setProviderCatalog] = useState<WatchProvider[]>([]);
  const providerOptions = providerState?.region === watchRegion ? providerState.results : [];
  const providerError = providerState?.region === watchRegion ? providerState.error ?? "" : "";
  const providerLoading = Boolean(
    p.openSections.platform && providerState?.region !== watchRegion && !providerError,
  );
  useEffect(() => {
    if (!p.openSections.platform && !hasSelectedProviders) return;
    let active = true;
    getWatchProviders(watchRegion)
      .then((providers) => {
        if (!active) return;
        setProviderState({ region: watchRegion, results: providers });
        setProviderCatalog((previous) => {
          const byId = new Map(previous.map((provider) => [provider.provider_id, provider]));
          providers.forEach((provider) => byId.set(provider.provider_id, provider));
          return [...byId.values()];
        });
      })
      .catch((error: unknown) => {
        if (active) {
          setProviderState({
            region: watchRegion,
            results: [],
            error: error instanceof Error ? error.message : String(error),
          });
        }
      });
    return () => {
      active = false;
    };
  }, [watchRegion, p.openSections.platform, hasSelectedProviders]);

  const visibleGenres = genreChoices.filter((genre) =>
    normalizeSearch(genre).includes(normalizeSearch(genreSearch)),
  );
  const visibleAvoidGenres = (facets?.genres ?? []).filter((genre) =>
    normalizeSearch(genre).includes(normalizeSearch(avoidSearch)),
  );
  const visibleCountries = countries.filter((country) =>
    normalizeSearch(country.name).includes(normalizeSearch(countrySearch)),
  );
  const visibleProviders = providerOptions.filter((provider) =>
    normalizeSearch(provider.provider_name).includes(normalizeSearch(providerSearch)),
  );
  const selectedProviderNames = new Map(
    [
      ...Object.entries(f.provider_names ?? {}).map(([id, name]) => [Number(id), name] as const),
      ...providerCatalog.map((provider) => [provider.provider_id, provider.provider_name] as const),
    ],
  );
  const chips: Chip[] = [];
  const addStringChips = (
    key: "genres" | "exclude_genres" | "mood_genres" | "exclude_countries" | "exclude_persons" | "directors" | "persons" | "required_themes" | "exclude_themes" | "exclude_collections" | "exclude_people",
    prefix: string,
    values: string[] | undefined,
  ) => {
    values?.forEach((value) => chips.push({
      id: `${key}:${value}`,
      label: `${prefix}: ${value}`,
      remove: () => p.setFilter(key, (f[key] ?? []).filter((item) => item !== value)),
    }));
  };
  const addNumberChips = (values: number[]) => {
    values.forEach((value) => {
      chips.push({
        id: `watch_providers:${value}`,
        label: `Platform: ${selectedProviderNames.get(value) ?? `#${value}`}`,
        remove: () => p.setProviderSelection(providerOptionsFor(selectedProviders.filter((item) => item !== value))),
      });
    });
  };
  addStringChips("genres", "Genre", f.genres);
  addStringChips("exclude_genres", "Avoid", f.exclude_genres);
  addStringChips("mood_genres", "Mood", f.mood_genres);
  if (selectedCountries.length) {
    chips.push({
      id: "countries",
      label: `Country: ${selectedCountries.map((code) => countryNames.get(code) ?? code).join(", ")}`,
      remove: () => p.setFilter("countries", undefined),
    });
  }
  addNumberChips(selectedProviders);
  addStringChips("exclude_countries", "Exclude country", f.exclude_countries);
  addStringChips("persons", "Cast", f.persons);
  addStringChips("directors", "Director", f.directors);
  addStringChips("exclude_persons", "Avoid person", f.exclude_persons);
  addStringChips("required_themes", "Theme", f.required_themes);
  addStringChips("exclude_themes", "Avoid theme", f.exclude_themes);
  addStringChips("exclude_collections", "Avoid collection", f.exclude_collections);
  addStringChips("exclude_people", "Avoid person", f.exclude_people);
  if (f.person) {
    chips.push({ id: "person", label: `Person: ${f.person}`, remove: () => p.setFilter("person", undefined) });
  }
  if (f.min_year !== undefined || f.max_year !== undefined) {
    chips.push({
      id: "period",
      label: `Period: ${f.min_year ?? "…"}–${f.max_year ?? "…"}`,
      remove: () => p.setYears(undefined, undefined),
    });
  }
  if (f.max_cert) {
    chips.push({ id: "max_cert", label: `Age rating: ${f.max_cert}`, remove: () => p.setFilter("max_cert", undefined) });
  }
  if (f.max_runtime !== undefined) {
    chips.push({ id: "max_runtime", label: `Length: ≤ ${f.max_runtime} min`, remove: () => p.setFilter("max_runtime", undefined) });
  }
  if (f.min_rating !== undefined) {
    chips.push({ id: "min_rating", label: `TMDB rating: ≥ ${f.min_rating}`, remove: () => p.setFilter("min_rating", undefined) });
  }
  if (f.arthouse) {
    chips.push({ id: "arthouse", label: "Arthouse", remove: () => p.setFilter("arthouse", undefined) });
  }
  const platformSelected = selectedProviders.length > 0;
  const platformWarning = p.lang === "Turkish"
    ? "Platform bilgisi değişebilir; bu film artık bu platformda olmayabilir."
    : "Platform information may change; this film may no longer be on this platform.";
  const platformAttribution = p.lang === "Turkish"
    ? "Platform verileri: JustWatch"
    : "Platform data: JustWatch";
  const section = (id: SectionId) => ({
    open: Boolean(p.openSections[id]),
    onToggle: () => p.onToggleSection(id),
  });
  const toggleValue = <T,>(selected: T[], value: T, checked: boolean) => {
    const next = new Set(selected);
    if (checked) next.add(value);
    else next.delete(value);
    return [...next];
  };
  const providerOptionsFor = (ids: number[]) => ids.map((id) => ({
    provider_id: id,
    provider_name: selectedProviderNames.get(id) ?? `#${id}`,
    display_priority: 0,
    logo_path: null,
  }));
  const providerOption = (provider: WatchProvider) => (
    <label key={provider.provider_id} className={optionClass(selectedProviders.includes(provider.provider_id))}>
      <input
        type="checkbox"
        className={checkbox}
        checked={selectedProviders.includes(provider.provider_id)}
        onChange={(event) => p.setProviderSelection(
          providerOptionsFor(toggleValue(selectedProviders, provider.provider_id, event.target.checked))
            .map((selected) => selected.provider_id === provider.provider_id
              ? provider
              : selected),
        )}
      />
      {provider.provider_name}
    </label>
  );
  return (
    <aside className="min-w-0 space-y-3 rounded-sm border-2 border-gold/60 bg-black/50 p-3 text-base text-cream/90 lg:sticky lg:top-16 lg:h-[calc(100vh-5rem)] lg:max-h-[calc(100vh-5rem)] lg:self-start lg:overflow-y-auto">
      <h2 className="font-display text-xl text-gold">
        🎚️ Filters {chips.length > 0 && <span className="ml-1 rounded-full bg-amber px-2 text-sm text-black">{chips.length}</span>}
      </h2>
      {chips.length > 0 && (
        <div aria-label="Selected filters" className="flex max-h-32 flex-wrap gap-1.5 overflow-y-auto rounded-sm border border-gold/20 bg-black/30 p-2">
          {chips.map((chip) => (
            <span key={chip.id} className="inline-flex max-w-full items-center gap-1 rounded-full border border-gold/50 bg-gold/10 px-2 py-1 text-xs text-cream">
              <span className="truncate">{chip.label}</span>
              <button
                type="button"
                aria-label={`Remove ${chip.label}`}
                onClick={chip.remove}
                className="shrink-0 rounded-full text-amber hover:text-yellow-200"
              >
                <X size={12} />
              </button>
            </span>
          ))}
        </div>
      )}
      {p.facetsNote && <p className="rounded-sm bg-amber/20 p-2 text-sm text-amber">{p.facetsNote}</p>}
      {platformSelected && (
        <div className="space-y-1 rounded-sm border border-amber/50 bg-amber/10 p-2">
          <p className="text-xs text-amber">{platformWarning}</p>
          <p className="text-[10px] text-cream/55">{platformAttribution}</p>
        </div>
      )}

      <AccordionSection id="period" title="Era" count={Number(f.min_year !== undefined || f.max_year !== undefined)} {...section("period")}>
        <YearStrip
          from={f.min_year}
          to={f.max_year}
          min={facets?.years.min ?? 1920}
          max={Math.max(facets?.years.max ?? THIS_YEAR, THIS_YEAR)}
          onChange={p.setYears}
        />
      </AccordionSection>

      <AccordionSection id="genres" title="Genre" count={selectedGenres.length} {...section("genres")}>
        <input aria-label="Search genres" value={genreSearch} onChange={(event) => setGenreSearch(event.target.value)} placeholder="Search genres..." className={searchInput} />
        <div className="mt-1 max-h-40 overflow-y-auto rounded-sm border border-gold/40 bg-black px-2 py-2">
          <label className={optionClass(selectedGenres.length === 0)}>
            <input type="checkbox" className={checkbox} checked={selectedGenres.length === 0} onChange={() => p.setFilter("genres", undefined)} />
            Any genre
          </label>
          {visibleGenres.map((genre) => (
            <label key={genre} className={optionClass(selectedGenres.includes(genre))}>
              <input
                type="checkbox"
                className={checkbox}
                checked={selectedGenres.includes(genre)}
                onChange={(event) => p.setFilter("genres", toggleValue(selectedGenres, genre, event.target.checked))}
              />
              {genre}
            </label>
          ))}
        </div>
      </AccordionSection>

      <AccordionSection id="avoid" title="Avoid genre" count={selectedAvoidGenres.length} {...section("avoid")}>
        <input aria-label="Search avoid genres" value={avoidSearch} onChange={(event) => setAvoidSearch(event.target.value)} placeholder="Search genres..." className={searchInput} />
        <div className="mt-1 max-h-32 overflow-y-auto rounded-sm border border-gold/40 bg-black px-2 py-2">
          <label className={optionClass(selectedAvoidGenres.length === 0)}>
            <input type="checkbox" className={checkbox} checked={selectedAvoidGenres.length === 0} onChange={() => p.setFilter("exclude_genres", undefined)} />
            Nothing to avoid
          </label>
          {visibleAvoidGenres.map((genre) => (
            <label key={genre} className={optionClass(selectedAvoidGenres.includes(genre))}>
              <input
                type="checkbox"
                className={checkbox}
                checked={selectedAvoidGenres.includes(genre)}
                onChange={(event) => p.setFilter(
                  "exclude_genres",
                  toggleValue(selectedAvoidGenres, genre, event.target.checked),
                )}
              />
              {genre}
            </label>
          ))}
        </div>
      </AccordionSection>

      <AccordionSection id="countries" title="Country" count={selectedCountries.length} {...section("countries")}>
        <input aria-label="Search countries" value={countrySearch} onChange={(event) => setCountrySearch(event.target.value)} placeholder="Search countries..." className={searchInput} />
        <div className="mt-1 max-h-40 overflow-y-auto rounded-sm border border-gold/40 bg-black px-2 py-2">
          <label className={optionClass(selectedCountries.length === 0)}>
            <input type="checkbox" className={checkbox} checked={selectedCountries.length === 0} onChange={() => p.setFilter("countries", undefined)} />
            Any country
          </label>
          {visibleCountries.map((country) => (
            <label key={country.code} className={optionClass(selectedCountries.includes(country.code))}>
              <input
                type="checkbox"
                className={checkbox}
                checked={selectedCountries.includes(country.code)}
                onChange={(event) => p.setFilter(
                  "countries",
                  toggleValue(selectedCountries, country.code, event.target.checked),
                )}
              />
              {country.name}{country.count ? ` (${country.count} local)` : ""}
            </label>
          ))}
        </div>
        <span className="mt-1 block text-xs text-cream/50">Countries with no local films are searched on the internet.</span>
      </AccordionSection>

      <AccordionSection id="platform" title="Platform" count={selectedProviders.length} {...section("platform")}>
        <input aria-label="Search platforms" value={providerSearch} onChange={(event) => setProviderSearch(event.target.value)} placeholder="Search platforms..." className={searchInput} />
        <div className="mt-1 max-h-40 overflow-y-auto rounded-sm border border-gold/40 bg-black px-2 py-2">
          {providerLoading && <p className="py-2 text-xs text-cream/60">Loading platforms...</p>}
          {providerError && <p role="alert" className="py-2 text-xs text-amber">{providerError}</p>}
          {!providerLoading && !providerError && visibleProviders.map(providerOption)}
          {!providerLoading && !providerError && providerOptions.length === 0 && (
            <p className="py-2 text-xs text-cream/60">No streaming platforms were returned for this country.</p>
          )}
          {!providerLoading && !providerError && providerOptions.length > 0 && visibleProviders.length === 0 && (
            <p className="py-2 text-xs text-cream/60">No matching platforms.</p>
          )}
        </div>
        <p className="mt-1 text-[10px] text-cream/50">{platformAttribution}</p>
        {platformSelected && <p className="mt-1 text-xs text-amber">{platformWarning}</p>}
      </AccordionSection>

      <AccordionSection id="age" title="Age rating" count={Number(Boolean(f.max_cert))} {...section("age")}>
        <div className="mt-1 space-y-0.5">
          {[
            ["", "Any"],
            ["PG", "Family (G, PG)"],
            ["PG-13", "Up to PG-13"],
            ["R", "Up to R"],
          ].map(([value, label]) => (
            <button
              key={value || "any"}
              type="button"
              aria-pressed={(f.max_cert ?? "") === value}
              className={choiceClass((f.max_cert ?? "") === value)}
              onClick={() => p.setFilter("max_cert", value ? (f.max_cert === value ? undefined : value) : undefined)}
            >
              {label}
            </button>
          ))}
        </div>
        {f.max_cert && !p.hasCerts && (
          <span className="mt-1 block text-xs text-amber">Age ratings are not downloaded yet: run fetch_extras.py.</span>
        )}
      </AccordionSection>

      <AccordionSection id="runtime" title="Length" count={Number(f.max_runtime !== undefined)} {...section("runtime")}>
        <div className="mt-1 space-y-0.5">
          {[["", "Any length"], ["90", "Up to 90 min"], ["99", "Under 100 min"], ["120", "Up to 2 h"], ["150", "Up to 2.5 h"]].map(([value, label]) => {
            const runtime = value ? Number(value) : undefined;
            const selected = f.max_runtime === runtime;
            return (
              <button
                key={value || "any"}
                type="button"
                aria-pressed={selected}
                className={choiceClass(selected)}
                onClick={() => p.setFilter("max_runtime", runtime === undefined || selected ? undefined : runtime)}
              >
                {label}
              </button>
            );
          })}
          {f.max_runtime !== undefined && ![90, 99, 120, 150].includes(f.max_runtime) && (
            <button type="button" aria-pressed="true" className={choiceClass(true)} onClick={() => p.setFilter("max_runtime", undefined)}>
              Up to {f.max_runtime} min
            </button>
          )}
        </div>
      </AccordionSection>

      <AccordionSection id="rating" title="Minimum TMDB rating" count={Number(f.min_rating !== undefined)} {...section("rating")}>
        <div className="mt-1 space-y-0.5">
          {[["", "Any"], ["6", "6+"], ["7", "7+"], ["8", "8+"]].map(([value, label]) => {
            const rating = value ? Number(value) : undefined;
            const selected = f.min_rating === rating;
            return (
              <button
                key={value || "any"}
                type="button"
                aria-pressed={selected}
                className={choiceClass(selected)}
                onClick={() => p.setFilter("min_rating", rating === undefined || selected ? undefined : rating)}
              >
                {label}
              </button>
            );
          })}
          {f.min_rating !== undefined && ![6, 7, 8].includes(f.min_rating) && (
            <button type="button" aria-pressed="true" className={choiceClass(true)} onClick={() => p.setFilter("min_rating", undefined)}>
              {f.min_rating}+
            </button>
          )}
        </div>
      </AccordionSection>

      <AccordionSection id="internet" title="Internet search" count={Number(p.web)} {...section("internet")}>
        <label className="flex items-start gap-2 text-sm text-cream/80">
          <input type="checkbox" className={`mt-1 ${checkbox}`} checked={p.web} onChange={(event) => p.setWeb(event.target.checked)} />
          <span>
            Search the internet too (TMDB)
            {p.web && p.webReason !== "ok" && (
              <span className="mt-1 block text-xs text-amber">{WEB_TEXT[p.webReason] ?? "Internet search is not ready."}</span>
            )}
          </span>
        </label>
      </AccordionSection>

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
