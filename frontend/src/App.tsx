import { useEffect, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { Send } from "lucide-react";
import {
  ApiError,
  saveChat,
  getChat,
  getChats,
  renameChat,
  deleteChat,
  getFacets,
  getHealth,
  getModels,
  getWatchlist,
  generateChatTitle,
  recommend,
  localizePicks,
  sendChat,
  sendFeedback,
  matchEasterEgg,
  recommendEasterEgg,
} from "./api";
import { ASSETS } from "./config/assets";
import { useCinemaAudio } from "./hooks/useCinemaAudio";
import type { Base, ChatSummary, Chip, Facets, Filters, Health, RecommendResponse, Title, WatchProvider } from "./types";
import AIPanel from "./components/AIPanel";
import ControlBar from "./components/ControlBar";
import Curtains from "./components/Curtains";
import EmblemReveal from "./components/EmblemReveal";
import FilterPanel from "./components/FilterPanel";
import ChatHistory from "./components/ChatHistory";
import NowShowingModal from "./components/NowShowingModal";
import ModePanel from "./components/ModePanel";
import type { ModeKind } from "./components/ModePanel";
import MyFilmsModal from "./components/MyFilmsModal";
import PopcornLoader from "./components/PopcornLoader";
import PosterCard from "./components/PosterCard";
import Quiz from "./components/Quiz";
import SafeImage from "./components/SafeImage";
import Ticket from "./components/Ticket";
import ZodiacPicker from "./components/ZodiacPicker";

type Lang = "Turkish" | "English";
type Stage = "idle" | "interview" | "refine";
type LastRun = {
  base: Base;
  soft: Filters;
  said: string;
  locked: Filters;
  lang?: Lang;
  eggId?: string;
};
type ItemBody =
  | { kind: "bot"; text: string; chips?: Chip[]; noMatch?: boolean }
  | { kind: "user"; text: string }
  | { kind: "welcome" }
  | { kind: "quiz" }
  | { kind: "zodiac" }
  | { kind: "results"; data: RecommendResponse; lang?: Lang };
type Item = ItemBody & { id: number };

const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));
const errText = (e: unknown) => (e instanceof Error ? e.message : String(e));

function isNoMatchNotice(item: Item): boolean {
  if (item.kind !== "bot") return false;
  return item.noMatch === true
    || item.text.startsWith("No film matches all your filters.")
    || item.text.startsWith("Filtrelerinin hepsine uyan film bulamadım.")
    || item.text.startsWith("I couldn't find a film featuring both ")
    || item.text.includes("oyuncularının ikisinin de yer aldığı ve diğer filtrelere uyan bir film bulamadım.")
    || item.text.startsWith("I couldn't find a film matching the ")
    || item.text.includes("temalı uygun film bulamadım.");
}

function hideNoMatchAlongsideResults(items: Item[]): Item[] {
  return items.some((item) => item.kind === "results")
    ? items.filter((item) => !isNoMatchNotice(item))
    : items;
}

function isNoMatchError(error: unknown): boolean {
  if (!(error instanceof ApiError) || !error.detail || typeof error.detail !== "object") {
    return false;
  }
  const code = (error.detail as { code?: unknown }).code;
  return code === "NO_MATCH" || code === "THEME_NO_MATCH" || code === "ACTORS_NO_COMMON_MOVIES";
}

const TR_WORDS = new Set(["selam", "merhaba", "naber", "istiyorum", "olsun", "evet", "hayır", "hayir", "dizi", "izlemek", "türk", "aile", "komik", "korku", "ben", "bana", "öner", "oner", "ne", "nasıl", "nasil", "romantik", "komedi", "yilbasi", "film", "filmi", "filmler", "bir", "ve", "temali", "guzel", "cok", "icin", "olan"]);
const EN_WORDS = new Set(["the", "is", "are", "what", "want", "movie", "movies", "film", "films", "something", "please", "hello", "hi", "yes", "no", "funny", "scary", "me", "my", "i", "like", "looking", "for", "romantic", "comedy", "christmas", "new", "year", "recommend", "watch", "with", "and", "a", "to", "do"]);

function detectLang(text: string): Lang | null {
  const words = text.toLowerCase()
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/ı/g, "i")
    .match(/[a-z]+/g) ?? [];
  let tr = 0;
  let en = 0;
  const turkishWords = new Set([...TR_WORDS, "naptin", "oynasin", "oynadigi", "cadilar", "bayrami", "turkiye", "turk"]);
  words.forEach((w) => {
    if (turkishWords.has(w)) tr++;
    if (EN_WORDS.has(w)) en++;
  });
  return tr > en ? "Turkish" : en > tr ? "English" : null;
}

function describeFilters(f: Filters, tr: boolean): string {
  const parts: string[] = [];
  if (f.min_year != null || f.max_year != null) {
    parts.push(`${f.min_year ?? "…"}–${f.max_year ?? "…"}`);
  }
  const countries = [...new Set([...(f.countries ?? []), ...(f.country ? [f.country] : [])])];
  if (countries.length) parts.push(`${tr ? "ülke" : "country"}: ${countries.join(", ")}`);
  if (f.exclude_countries?.length) {
    const names = f.exclude_countries.map((country) =>
      country === "TR" ? (tr ? "Türkiye" : "Turkey") : country
    );
    parts.push(tr ? `${names.join(", ")} filmleri olmasın` : `${names.join(", ")} films excluded`);
  }
  if (f.person) parts.push(`${tr ? "oyuncu/yönetmen" : "person"}: ${f.person}`);
  if (f.persons?.length) {
    parts.push(`${tr ? "oyuncular" : "actors"}: ${f.persons.join(f.persons_all === false ? " / " : " + ")}`);
  }
  if (f.exclude_persons?.length) {
    parts.push(`${tr ? "hariç tutulan oyuncu" : "excluding actors"}: ${f.exclude_persons.join(", ")}`);
  }
  if (f.directors?.length) {
    parts.push(`${tr ? "yönetmenler" : "directors"}: ${f.directors.join(", ")}`);
  }
  if (f.max_cert) parts.push(`${tr ? "yaş sınırı ≤" : "age ≤"} ${f.max_cert}`);
  if (f.max_runtime) parts.push(`≤ ${f.max_runtime} ${tr ? "dk" : "min"}`);
  if (f.min_rating) parts.push(`${tr ? "TMDB puanı" : "TMDB rating"} ≥ ${f.min_rating}`);
  if (f.mood_genres?.length) {
    parts.push(`${tr ? "ruh hâli türü" : "mood genre"}: ${f.mood_genres.join("/")}`);
  }
  if (f.genres?.length) {
    parts.push(`${tr ? "seçilen tür" : "selected genre"}: ${f.genres.join(f.genres_all ? " + " : "/")}`);
  }
  if (f.exclude_genres?.length) parts.push(`${tr ? "hariç" : "not"} ${f.exclude_genres.join("/")}`);
  if (f.required_themes?.length) {
    const names: Record<string, string> = tr
      ? { yilbasi: "Yılbaşı / Noel", halloween: "Cadılar Bayramı", superkahraman: "Süperkahraman" }
      : { yilbasi: "Christmas / New Year's", halloween: "Halloween", superkahraman: "Superhero" };
    parts.push(`${tr ? "zorunlu tema" : "required theme"}: ${f.required_themes.map((x) => names[x] ?? x).join("/")}`);
  }
  if (f.exclude_themes?.length) {
    parts.push(`${tr ? "hariç tutulan tema" : "excluded theme"}: ${f.exclude_themes.join("/")}`);
  }
  if (f.exclude_people?.length) {
    parts.push(`${tr ? "hariç tutulan kişi" : "excluding people"}: ${f.exclude_people.join(", ")}`);
  }
  if (f.exclude_collections?.length) {
    parts.push(`${tr ? "hariç tutulan seri" : "excluded series"}: ${f.exclude_collections.join("/")}`);
  }
  if (f.movie_query) parts.push(`${tr ? "film/seri" : "movie/series"}: ${f.movie_query}`);
  else if (f.include_movie_ids?.length) {
    parts.push(`${tr ? "film kimlikleri" : "movie IDs"}: ${f.include_movie_ids.join(", ")}`);
  }
  if (f.watch_providers?.length) {
    const names = f.watch_providers.map((id) => f.provider_names?.[String(id)] ?? String(id));
    parts.push(`${tr ? "platform" : "platform"}: ${names.join("/")}`);
  }
  if (f.arthouse) {
    const relaxed = new Set(f.arthouse_relaxed ?? []);
    const relaxLabels = [
      relaxed.has("rating") ? (tr ? "puan sınırı gevşetildi" : "rating relaxed") : "",
      relaxed.has("votes") ? (tr ? "oy aralığı genişletildi" : "vote range widened") : "",
      relaxed.has("popularity") ? (tr ? "popülerlik sınırı gevşetildi" : "popularity relaxed") : "",
      relaxed.has("family") ? (tr ? "aile/animasyon filmleri dahil" : "family/animation films included") : "",
    ].filter(Boolean);
    parts.push(
      `${tr
        ? "niş sanat sineması (TMDB puanı ≥7, 50–5000 oy, popülerlik ≤50; aile/animasyon hariç)"
        : "arthouse (TMDB rating ≥7, 50–5000 votes, popularity ≤50; no family or animation)"}${relaxLabels.length ? ` (${relaxLabels.join(", ")})` : ""}`
    );
  }
  return parts.join(", ");
}

const ALL_SLOTS = ["mood", "age", "genre", "person", "era", "country", "extra"];
const DEFAULT_TASTE = "a well-loved, highly rated film";
const initialChatState = (flow: "normal" | "undecided"): Record<string, unknown> => ({
  flow,
  slot: flow === "undecided" ? "loved" : "mood",
  asked: [],
  filters: {},
  moods: [],
  said: [],
  archetype: "",
  seen: [],
  skipped: [],
  loved_matched: false,
  unsupported: [],
  rating_source: null,
  intent_checked: false,
  loved_title: "",
  loved_genres: [],
  loved_keywords: [],
  why_chips: [],
  why_primary: null,
  why_selected: "",
});

const moodQuestion = (lang: Lang): Extract<ItemBody, { kind: "bot" }> => ({
  kind: "bot",
  text: lang === "Turkish"
    ? "Bu akşam nasıl bir ruh halindesin?"
    : "What mood are you in tonight?",
  chips: [
    { id: "laugh", label: lang === "Turkish" ? "😂 Güldür beni" : "😂 Make me laugh" },
    { id: "cry", label: lang === "Turkish" ? "😢 Biraz ağlat" : "😢 A little cry" },
    { id: "thrill", label: lang === "Turkish" ? "😱 Heyecanlandır" : "😱 Edge of my seat" },
    { id: "romance", label: lang === "Turkish" ? "💕 Romantik olsun" : "💕 Romantic" },
    { id: "mind", label: lang === "Turkish" ? "🧠 Kafa karıştırsın" : "🧠 Mind-bending" },
  ],
});

function Bubble({ who, children }: { who: "bot" | "user"; children: React.ReactNode }) {
  return (
    <div className={`flex ${who === "user" ? "justify-end" : "justify-start"}`}>
      <div
        className={`max-w-[85%] whitespace-pre-line rounded-2xl px-4 py-2 text-base ${
          who === "user" ? "rounded-tr-sm bg-velvet text-cream" : "rounded-tl-sm border border-gold/25 bg-white/5 text-cream"
        }`}
      >
        {children}
      </div>
    </div>
  );
}
const SESSION_KEY = "pigeon-brothers-session-v1";

function stripLegacyStudioFilter(value: object): Record<string, unknown> {
  const cleaned = Object.fromEntries(
    Object.entries(value).filter(([key]) => key !== "companies" && key !== "company_names"),
  );
  const nestedFilters = cleaned.filters;
  if (nestedFilters && typeof nestedFilters === "object" && !Array.isArray(nestedFilters)) {
    cleaned.filters = stripLegacyStudioFilter(nestedFilters);
  }
  return cleaned;
}

type SessionData = {
  version: 1;
  chatId?: string;
  items: Item[];
  filters: Filters;
  count: number;
  web: boolean;
  model: string;
  lang: Lang;
  stage: Stage;
  turns: number;
  input: string;
  disliked: string[];
  shown: string[];
  id: number;
  chatState: Record<string, unknown>;
  flow: "normal" | "undecided";
  archetype: string;
  lastTaste: string;
  lastRun: LastRun | null;
  filterSections?: Record<string, boolean>;
};

function loadSession(): SessionData | null {
  try {
    const raw = sessionStorage.getItem(SESSION_KEY);

    if (!raw) return null;

    const data = JSON.parse(raw) as SessionData;

    if (
      data.version !== 1 ||
      !Array.isArray(data.items) ||
      !Array.isArray(data.shown) ||
      !Array.isArray(data.disliked) ||
      !data.filters ||
      !data.chatState
    ) {
      return null;
    }

    data.filters = stripLegacyStudioFilter(data.filters) as Filters;
    data.chatState = stripLegacyStudioFilter(data.chatState);
    if (data.lastRun) {
      data.lastRun.soft = stripLegacyStudioFilter(data.lastRun.soft) as Filters;
      data.lastRun.locked = stripLegacyStudioFilter(data.lastRun.locked) as Filters;
      data.lastRun.base = stripLegacyStudioFilter(data.lastRun.base) as Base;
    }
    return data;
  } catch {
    return null;
  }
}
export default function App() {
  const audio = useCinemaAudio();
  const { setHum } = audio;
  const [restoredSession] = useState<SessionData | null>(
  loadSession
  );
  const [curtainOpen, setCurtainOpen] = useState(Boolean(restoredSession?.items.length));
  const [curtainDone, setCurtainDone] = useState(Boolean(restoredSession?.items.length));
  const [dim, setDim] = useState(true);
  const [items, setItems] = useState<Item[]>(
    () => hideNoMatchAlongsideResults(restoredSession?.items ?? [])
  );
  const [phase, setPhase] = useState<"popcorn" | "emblem" | null>(null);
  const [thinking, setThinking] = useState(false);
  const [input, setInput] = useState(restoredSession?.input ?? "");
  const [filters, setFilters] = useState<Filters>(restoredSession?.filters ?? {});
  const [filterSections, setFilterSections] = useState<Record<string, boolean>>(
    restoredSession?.filterSections ?? {},
  );
  const [count, setCount] = useState(restoredSession?.count ?? 3);
  const [web, setWeb] = useState(restoredSession?.web ?? true);
  const [facets, setFacets] = useState<Facets | null>(null);
  const [facetsNote, setFacetsNote] = useState("");
  const [models, setModels] = useState<string[]>([]);
  const [model, setModel] = useState(restoredSession?.model ?? "");
  const [health, setHealth] = useState<Health | null>(null);
  const [saved, setSaved] = useState<Set<string>>(new Set());
  const [disliked, setDisliked] = useState<Set<string>>(new Set(restoredSession?.disliked ?? []));
  const [busyId, setBusyId] = useState<string | null>(null);
  const [filmsOpen, setFilmsOpen] = useState(false);
  const [nowShowingOpen, setNowShowingOpen] = useState(false);
  const [aiOpen, setAiOpen] = useState(false);
  const [lang, setLangState] = useState<Lang>(restoredSession?.lang ?? "English"); // English until the viewer writes Turkish
  const [stage, setStageState] = useState<Stage>(restoredSession?.stage ?? "idle");
  const [turns, setTurns] = useState(restoredSession?.turns ?? 0);
  const [backendNote, setBackendNote] = useState("");
  const [activeChatId, setActiveChatId] = useState(() => restoredSession?.chatId ?? crypto.randomUUID());
  const [openingChat, setOpeningChat] = useState(false);
  const [managingChat, setManagingChat] = useState(false);
  const saveQueue = useRef<Promise<void>>(Promise.resolve());
  const chatTitles = useRef(new Map<string, Promise<string>>());
  const queuedSnapshots = useRef(new Map<string, string>());
  const [saveError, setSaveError] = useState("");
  const [history, setHistory] = useState<ChatSummary[]>([]);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [historyError, setHistoryError] = useState("");
  const refreshHistory = async () => {
    setHistoryLoading(true);
    setHistoryError("");
    try { await saveQueue.current; setHistory(await getChats()); }
    catch (e) { setHistoryError(errText(e)); }
    finally { setHistoryLoading(false); }
  };
  useEffect(() => { void refreshHistory(); }, []);

  const idRef = useRef(restoredSession?.id ?? 0);
  const shown = useRef<Set<string>>(new Set(restoredSession?.shown ?? []));
  const chatState = useRef<Record<string, unknown>>(restoredSession?.chatState ?? {});
  const flowRef = useRef<"normal" | "undecided">(restoredSession?.flow ?? "normal");
  const stageRef = useRef<Stage>(restoredSession?.stage ?? "idle");
  const langRef = useRef<Lang>(restoredSession?.lang ?? "English");
  const archetype = useRef(restoredSession?.archetype ?? "");
  const lastTaste = useRef(restoredSession?.lastTaste ?? "");
  const lastRun = useRef<LastRun | null>(restoredSession?.lastRun ?? null);
  const boxRef = useRef<HTMLDivElement | null>(null);
  const lastRef = useRef<HTMLDivElement | null>(null);

  const busy =
  phase !== null ||
  thinking ||
  openingChat ||
  managingChat;
  const tr = (en: string, trText: string) => (langRef.current === "Turkish" ? trText : en);
  const setStage = (s: Stage) => {
    stageRef.current = s;
    setStageState(s);
  };

  // ---- helpers ----
  const push = (body: ItemBody): number => {
    const id = ++idRef.current;
    setItems((xs) => [...xs, { ...body, id }]);
    return id;
  };
  const replaceItem = (id: number, body: ItemBody) => setItems((xs) => xs.map((i) => (i.id === id ? { ...body, id } : i)));
  const note = (text: string, chips?: Chip[], noMatch = false) =>
    push({ kind: "bot", text, chips, noMatch });
  const userSay = (text: string) => {
    setTurns((n) => n + 1);
    push({ kind: "user", text });
  };

  const syncFilters = (next: Filters) => {
  setFilters(next);

  chatState.current = {
    ...chatState.current,
    filters: { ...next },
  };

  if (lastRun.current) {
    lastRun.current = {
      ...lastRun.current,
      soft: { ...next },
      locked: { ...next },
    };
  }
};
  const setFilter = <K extends keyof Filters>(
  key: K,
  value: Filters[K] | undefined
) => {
  const next = { ...filters };

  const empty =
    value === undefined ||
    (value as unknown) === "" ||
    (typeof value === "number" && !value) ||
    (Array.isArray(value) && value.length === 0);

  if (empty) {
    delete next[key];
  } else {
    next[key] = value as Filters[K];
  }
  if (key === "countries") delete next.country;
  if (key === "country") delete next.countries;

  syncFilters(next);
};

const setProviderSelection = (providers: WatchProvider[]) => {
  const next = { ...filters };
  if (providers.length) {
    next.watch_providers = providers.map((provider) => provider.provider_id);
    next.provider_names = Object.fromEntries(
      providers.map((provider) => [provider.provider_id, provider.provider_name]),
    );
  } else {
    delete next.watch_providers;
    delete next.provider_names;
  }
  syncFilters(next);
};

const toggleFilterSection = (section: string) => {
  setFilterSections((previous) => ({ ...previous, [section]: !previous[section] }));
};

const setYears = (a?: number, b?: number) => {
  const next = { ...filters };

  if (a) next.min_year = a;
  else delete next.min_year;

  if (b) next.max_year = b;
  else delete next.max_year;

  syncFilters(next);
};
  /** Turns an error into a chat message that says WHY nothing was found. */
  const explain = (e: unknown, active: Filters): { text: string; chips?: Chip[] } => {
    const d = e instanceof ApiError && e.detail && typeof e.detail === "object"
      ? (e.detail as {
        code?: string;
        web?: string;
        relaxed?: boolean;
        dropped?: string[];
        unrecognized_exclusions?: string[];
        unresolved_exclusions?: string[];
        unresolved_collections?: string[];
        unresolved_people?: string[];
        suggestions?: Record<string, string>;
        required_themes?: string[];
        arthouse_relaxable?: string[];
        actors?: string[];
        relaxable?: string[];
      })
      : null;
    const relaxationChoices = (
      filters: Filters,
      diagnosedArthouse?: string[],
      arthouseOnly = false,
    ): Chip[] => {
      const choices: Chip[] = [];
      if (!arthouseOnly) {
        if (filters.min_year != null || filters.max_year != null) {
          const era = filters.min_year != null && filters.max_year != null
            ? `${filters.min_year}-${filters.max_year}`
            : filters.min_year != null
              ? `${filters.min_year}+`
              : `<=${filters.max_year}`;
          choices.push({
            id: "relax:era",
            label: tr(`Remove ${era} year filter`, `${era} dönem filtresini kaldır`),
          });
        }
        for (const genre of filters.mood_genres ?? []) {
          choices.push({
            id: `relax:mood-genre:${encodeURIComponent(genre)}`,
            label: tr(`Remove mood genre: ${genre}`, `Ruh hâli türünü kaldır: ${genre}`),
          });
        }
        for (const genre of filters.genres ?? []) {
          choices.push({
            id: `relax:genre:${encodeURIComponent(genre)}`,
            label: tr(`Remove selected genre: ${genre}`, `Seçilen türü kaldır: ${genre}`),
          });
        }
        if (filters.watch_providers?.length) {
          choices.push({
            id: "relax:platform",
            label: tr("Remove platform filter", "Platform filtresini kaldır"),
          });
        }
      }
      if (filters.arthouse) {
        const relaxed = new Set(filters.arthouse_relaxed ?? []);
        const arthouseOptions = [
          ["rating", tr("Relax the rating threshold", "Puan sınırını gevşet")],
          ["votes", tr("Widen the vote range", "Oy aralığını genişlet")],
          ["popularity", tr("Relax the popularity threshold", "Popülerlik sınırını gevşet")],
          ["family", tr("Include family/animation films", "Aile/animasyon filmlerini dahil et")],
        ] as const;
        arthouseOptions.forEach(([key, label]) => {
          if (!relaxed.has(key) && diagnosedArthouse?.includes(key)) {
            choices.push({ id: `relax:arthouse:${key}`, label });
          }
        });
      }
      return choices;
    };
    if (d?.code === "UNRESOLVED_EXCLUSION") {
      const cols = d.unresolved_collections ?? [];
      const ppl = d.unresolved_people ?? [];
      const suggestions = d.suggestions ?? {};
      const lines: string[] = [];
      if (cols.length) {
        lines.push(tr(
          `I couldn't reliably match the excluded series (${cols.join(", ")}) in the local film dataset. Please clarify the exact series name so I don't recommend conflicting films.`,
          `Hariç tutmak istediğin seriyi (${cols.join(", ")}) yerel film veri setinde güvenilir şekilde eşleştiremedim. Çelişkili film önermemek için seri adını netleştirebilir misin?`,
        ));
      }
      if (ppl.length) {
        const hint = ppl
          .map((p) => (suggestions[p] ? `${p} (${tr("did you mean", "bunu mu demek istedin")}: ${suggestions[p]}?)` : p))
          .join(", ");
        lines.push(tr(
          `I couldn't verify the excluded person (${hint}) cleanly. Please confirm the exact actor/director name.`,
          `Hariç tutmak istediğin kişiyi (${hint}) netleştiremedim. Oyuncu/yönetmen adını doğrulayabilir misin?`,
        ));
      }
      return {
        text: lines.join("\n") || tr(
          "An exclusion filter couldn't be verified in the dataset. Please clarify it.",
          "Hariç tutma filtresi yerel veri setinde doğrulanamadı. Lütfen netleştir.",
        ),
        chips: [{ id: "ui:new", label: tr("New chat", "Yeni sohbet") }],
      };
    }
    const unrecognizedExclusions = d?.unrecognized_exclusions ?? [];
    const exclusionWarning = unrecognizedExclusions.map((phrase) =>
      tr(
        `I couldn't recognize "${phrase}" as a genre or series, so I continued with the other filters.`,
        `"${phrase}" ifadesini tür ya da seri olarak tanıyamadım; diğer filtrelerle devam ettim.`,
      )
    ).join("\n");
    if (d?.code === "UNRESOLVED_EXCLUSIONS") {
      const series = (d.unresolved_exclusions ?? []).map((phrase) =>
        tr(
          `I couldn't verify "${phrase}" as a complete film series in the local catalog.`,
          `"${phrase}" ifadesini yerel katalogda tam bir film serisi olarak doğrulayamadım.`,
        )
      );
      const people = (d.unresolved_people ?? []).map((name) =>
        tr(
          `I couldn't match excluded actor "${name}" to local cast data.`,
          `"${name}" hariç tutulan oyuncusunu yerel oyuncu verisinde eşleştiremedim.`,
        )
      );
      return {
        text: [
          ...series,
          ...people,
          tr(
            "I did not search or return films because that could violate your exclusion. Please clarify the exact series/actor.",
            "Hariç tutma kısıtını ihlal etmemek için arama yapmadım ve film döndürmedim. Lütfen seri/oyuncu adını netleştir.",
          ),
        ].join("\n"),
        chips: [
          { id: "ui:new", label: tr("New chat", "Yeni sohbet") },
        ],
      };
    }
    if (d?.code === "THEME_NO_MATCH") {
      const themes = (d.required_themes ?? []).map((theme) =>
        theme === "yilbasi" ? tr("Christmas / New Year's", "Yılbaşı / Noel") : theme
      );
      const theme = themes.join(", ") || tr("holiday", "yılbaşı");
      const choices = relaxationChoices(active, d?.arthouse_relaxable);
      return {
        text: tr(
          `I couldn't find a film matching the ${theme} theme. Choose a filter below to relax while keeping the theme.`,
          `${theme} temalı uygun film bulamadım. Temayı koruyarak gevşetmek istediğin filtreyi aşağıdan seç.`,
        ) + (exclusionWarning ? `\n${exclusionWarning}` : ""),
        chips: [...choices, { id: "ui:new", label: tr("New chat", "Yeni sohbet") }],
      };
    }
    if (d?.code === "ACTORS_NO_COMMON_MOVIES") {
      const actors = (d.actors ?? []).join(tr(" and ", " ve "));
      return {
        text: tr(
          `I couldn't find a film featuring both ${actors} while matching the other filters. Which filter would you like to change?`,
          `${actors} oyuncularının ikisinin de yer aldığı ve diğer filtrelere uyan bir film bulamadım. Hangi filtreyi değiştirmek istersin?`,
        ),
        chips: [
          ...relaxationChoices(active, d?.arthouse_relaxable),
          { id: "ui:new", label: tr("New chat", "Yeni sohbet") },
        ],
      };
    }
    if (d?.code === "NO_MATCH") {
      const w = d.web ?? "";
      const effectiveFilters = active;
      const relaxChips = relaxationChoices(
        effectiveFilters,
        d?.arthouse_relaxable,
        Boolean(effectiveFilters.arthouse),
      );
      const why =
        w === "off" ? tr("Internet search is switched off (checkbox in the filters).", "İnternet araması kapalı (filtrelerdeki kutu).")
        : w === "no_key" ? tr("Internet search is on, but the backend has no TMDB key. Put your key in keys.bat and start the backend with run_backend.bat.", "İnternet araması açık ama backend'de TMDB anahtarı yok. Anahtarını keys.bat dosyasına yaz ve backend'i run_backend.bat ile başlat.")
        : w === "offline" ? tr("Internet search failed: no connection.", "İnternet araması başarısız: bağlantı yok.")
        : w.startsWith("error") ? tr(`Internet search failed (${w}).`, `İnternet araması başarısız oldu (${w}).`)
        : w === "ok" ? tr("I searched the internet too and found nothing.", "İnternette de aradım, bir şey bulamadım.")
        : "";
      const fl = describeFilters(effectiveFilters, langRef.current === "Turkish");
      const noMatchMessages: string[] = [];
      if (effectiveFilters.arthouse) {
        const arthouseMessage = d?.arthouse_relaxable === undefined
          ? tr(
            "I couldn't diagnose individual arthouse criteria because web discovery isn't available.",
            "Web keşfi kullanılamadığı için niş sanat sineması ölçütlerini ayrı ayrı teşhis edemedim.",
          )
          : d.arthouse_relaxable.length
            ? tr(
              "I couldn't find films matching the niche arthouse criteria. The options below are the conditions whose removal found candidates.",
              "Niş sanat sineması ölçütlerine uyan film bulamadım. Aşağıdaki seçenekler, kaldırıldığında aday bulunan koşullardır.",
            )
            : tr(
              "I couldn't find films matching the niche arthouse criteria. Removing any one arthouse condition alone found no candidates; other filters may be limiting the search.",
              "Niş sanat sineması ölçütlerine uyan film bulamadım. Tek bir niş sanat koşulunu kaldırmak da aday bulmadı; aramayı diğer filtreler sınırlıyor olabilir.",
            );
        noMatchMessages.push(arthouseMessage);
      }
      if (effectiveFilters.watch_providers?.length) {
        noMatchMessages.push(tr(
          "No films match the selected platform and the other filters. Which filter would you like to loosen?",
          "Seçili platform ve diğer filtrelerle eşleşen film bulamadım. Hangi filtreyi gevşetmek istersin?",
        ));
      }
      if (!noMatchMessages.length) {
        noMatchMessages.push(tr("No film matches all your filters.", "Filtrelerinin hepsine uyan film bulamadım."));
      }
      return {
        text: [
          ...noMatchMessages,
          fl && tr(`Active filters: ${fl}.`, `Etkin filtreler: ${fl}.`),
          why,
          exclusionWarning,
        ].filter(Boolean).join("\n"),
        chips: [...relaxChips, { id: "ui:new", label: tr("New chat", "Yeni sohbet") }],
      };
    }
    const msg = errText(e);
    if (msg === "NO_WATCHED") {
      return { text: tr("Add some watched films first (My films → Watched).", "Önce izlediğin filmleri ekle (My films → Watched).") };
    }
    return { text: `🎞️ ${tr("The projector jammed", "Projektör takıldı")}: ${msg}` };
  };

  // Save the last settled session; never restore an in-flight request.
  useEffect(() => {
    if (busy || busyId !== null) return;
    const snapshot: SessionData = {
      version: 1, chatId: activeChatId, items, filters, count, web, model, lang, stage, turns, input,
      disliked: [...disliked], shown: [...shown.current], id: idRef.current,
      chatState: chatState.current, flow: flowRef.current,
      archetype: archetype.current, lastTaste: lastTaste.current,
      lastRun: lastRun.current,
      filterSections,
    };
    try {
      sessionStorage.setItem(SESSION_KEY, JSON.stringify(snapshot));
    } catch (error) {
      console.warn("Could not save the current session", error);
    }
    if (!items.some(it => it.kind === "user" || it.kind === "bot" || it.kind === "results")) return;
    const payload = { ...snapshot, input: "" };
    const serialized = JSON.stringify(payload);
    if (queuedSnapshots.current.get(activeChatId) === serialized) return;
    queuedSnapshots.current.set(activeChatId, serialized);
    const first = items.find(it => it.kind === "user");
    const chatId = activeChatId;
    let titlePromise = Promise.resolve("Yeni sohbet");
    if (first?.kind === "user") {
      titlePromise = chatTitles.current.get(chatId) ?? generateChatTitle({ text: first.text, model: model || undefined })
        .then((result) => {
          if (!result.title.trim()) throw new Error("The title service returned an empty title.");
          return result.title.trim();
        })
        .catch((error: unknown) => {
          console.error("Could not generate a Turkish chat title", error);
          chatTitles.current.delete(chatId);
          throw error;
        });
      chatTitles.current.set(chatId, titlePromise);
    }
    saveQueue.current = saveQueue.current.then(async () => {
      try {
        const title = await titlePromise;
        const savedChat = await saveChat(chatId, { title: title.slice(0, 100), payload });
        setHistory(prev => [savedChat, ...prev.filter(c => c.id !== chatId)]);
        setSaveError("");
      } catch (e) {
        if (queuedSnapshots.current.get(chatId) === serialized) queuedSnapshots.current.delete(chatId);
        setSaveError(errText(e));
      }
    });
  }, [activeChatId, items, filters, filterSections, count, web, model, lang, stage, turns, input, disliked, busy, busyId]);

  // ---- effects ----
  useEffect(() => {
    getHealth()
      .then((h) => {
        setHealth(h);
        if (!h.model) setBackendNote("No chat model found. Run: ollama pull qwen2.5:7b");
        else if (!h.titles) setBackendNote("The film index is empty. Run: python ingest.py");
      })
      .catch((e: Error) => setBackendNote(e.message));
    getModels().then((m) => setModels(m.models)).catch(() => {});
    getFacets().then(setFacets).catch((e: Error) => setFacetsNote(`Couldn't load the film index: ${e.message}`));
    getWatchlist().then((xs) => setSaved(new Set(xs.map((x) => x.id)))).catch(() => {});
  }, []);

  useEffect(() => {
    setHum(curtainOpen && dim);
    return () => setHum(false);
  }, [curtainOpen, dim, setHum]);

  useEffect(() => {
    const box = boxRef.current;
    const last = items[items.length - 1];
    if (!box || !last) return;
    if (last.kind === "results" && lastRef.current) box.scrollTo({ top: lastRef.current.offsetTop - 8, behavior: "smooth" });
    else box.scrollTo({ top: box.scrollHeight, behavior: "smooth" });
  }, [items]);

  // ---- recommendation ----
  const run = async (base: Base, soft: Filters, said: string, locked: Filters = filters) => {
    setItems((xs) => xs.filter((item) => !isNoMatchNotice(item)));
    const resultLang = langRef.current;
    const localize = (en: string, tur: string) => resultLang === "Turkish" ? tur : en;
    lastRun.current = { base, soft, said, locked, lang: resultLang };
    lastTaste.current = base.text || lastTaste.current;
    setPhase("popcorn");
    audio.loop("popcorn", true); // plays for as long as the search takes
    const started = Date.now();
    let data: RecommendResponse | null = null;
    let failure: unknown = null;
    try {
      const response = await recommend({
        ...base, said, filters: soft, locked, exclude_ids: [...shown.current], count,
        lang: resultLang, model: model || undefined, web, archetype: archetype.current,
      });
      if (!response.picks.length && !response.closest_picks?.length) {
        throw new ApiError("No matching films", { code: "NO_MATCH" });
      }
      data = response;
      const left = 500 - (Date.now() - started);
      if (left > 0) await sleep(left);
    } catch (e) {
      failure = e;
    }
    audio.loop("popcorn", false);
    if (!data) {
      setItems(xs => xs.filter(item => item.kind !== "results"));
      setPhase(null);
      setStage("refine"); // what the viewer types next adjusts this search
      const x = explain(failure, { ...soft, ...locked });
      note(x.text, x.chips, isNoMatchError(failure));
      return;
    }

    setPhase("emblem");
    audio.play("drumroll");
    await sleep(600);
    const closestPicks = data.closest_picks ?? [];
    [...data.picks, ...closestPicks].forEach((p) => shown.current.add(p.id));
    lastTaste.current = data.query;
    setStage("refine");
    setPhase(null);
    audio.play("coo", 2000); // one coo, two seconds at most
    window.setTimeout(() => audio.play("ticketTear"), 450);

    const totalPicks = data.picks.length + closestPicks.length;
    if (totalPicks < Math.max(3, count)) {
      note(localize(
        `Only ${totalPicks} safe match(es) were available without relaxing your required filters.`,
        `Zorunlu filtrelerini koruyarak yalnızca ${totalPicks} güvenli eşleşme bulabildim.`,
      ));
    }
    data.unrecognized_exclusions?.forEach((phrase) => {
      note(localize(
        `I couldn't recognize "${phrase}" as a genre or series, so I continued with the other filters.`,
        `"${phrase}" ifadesini tür ya da seri olarak tanıyamadım; diğer filtrelerle devam ettim.`,
      ));
    });
    if (data.used_web) note(localize("I also searched the internet (TMDB) for this.", "Bunun için internette de (TMDB) aradım."));
    const resultItemId = push({ kind: "results", data, lang: resultLang });
    if (resultLang === "Turkish") {
      window.requestAnimationFrame(() => {
        window.requestAnimationFrame(() => {
          void localizePicks([...data.picks, ...closestPicks], model || undefined)
            .then((localized) => {
              const byId = new Map(localized.map((pick) => [pick.id, pick]));
              setItems((xs) => xs.map((item) =>
                item.id === resultItemId && item.kind === "results"
                  ? {
                      ...item,
                      data: {
                        ...item.data,
                        picks: item.data.picks.map((pick) => byId.get(pick.id) ?? pick),
                        closest_picks: (item.data.closest_picks ?? []).map((pick) => byId.get(pick.id) ?? pick),
                      },
                    }
                  : item
              ));
            })
            .catch((error: unknown) => {
              console.error("Could not localize recommendation cards", error);
            });
        });
      });
    }

      push({
        kind: "bot",
        text: localize(
          "Not quite right? Refine your recommendations.",
          "Tam istediğin gibi değil mi? Önerilerini kişiselleştir."
        ),
        chips: [
          {
            id: "r_funny",
            label: localize("😂 Funnier", "😂 Daha komik")
          },
          {
            id: "r_romance",
            label: localize("💕 More romantic", "💕 Daha romantik")
          },
          {
            id: "r_cry",
            label: localize("😢 More emotional", "😢 Daha duygusal")
          },
          {
            id: "r_dark",
            label: localize("🌑 Darker", "🌑 Daha karanlık")
          },
          {
            id: "r_short",
            label: localize("⏱ Under 100 min", "⏱ 100 dk altı")
          },
          {
            id: "r_new",
            label: localize("🎬 More recent", "🎬 Daha yeni")
          },
          {
            id: "r_rating",
            label: localize("⭐ Rating 7+", "⭐ 7 ve üzeri puan")
          }
        ]
      });
  };

  const quickPick = () => {
    if (busy) return;
    archetype.current = "";
    push({ kind: "user", text: "🎬 Recommend me a film" });
    void run({ mode: "mood", text: lastTaste.current || DEFAULT_TASTE }, {}, "");
  };
  // ---- chat (instant: fixed questions, no LLM) ----
  const runEasterEgg = async (eggId: string) => {
    const resultLang = langRef.current;
    lastRun.current = {
      base: { mode: "mood", text: "" },
      soft: filters,
      said: "",
      locked: filters,
      lang: resultLang,
      eggId,
    };
    setPhase("popcorn");
    setThinking(false);
    audio.loop("popcorn", true);
    try {
      const data = await recommendEasterEgg({
        egg_id: eggId,
        filters,
        exclude_ids: [...shown.current],
        count: 3,
        lang: resultLang,
      });
      audio.loop("popcorn", false);
      if (!data.picks.length) {
        setPhase(null);
        setStage("refine");
        note(resultLang === "Turkish"
          ? "Bu gizli seçkide seçili filtrelerine ve izleme geçmişine uyan film bulamadım."
          : "I couldn't find a film in this hidden collection that matches your selected filters and viewing history.",
          undefined, true);
        return;
      }

      setPhase("emblem");
      audio.play("drumroll");
      await sleep(600);
      data.picks.forEach((pick) => shown.current.add(pick.id));
      setStage("refine");
      setPhase(null);
      audio.play("coo", 2000);
      window.setTimeout(() => audio.play("ticketTear"), 450);
      push({ kind: "results", data, lang: resultLang });
      if (data.picks.length < 3) {
        note(resultLang === "Turkish"
          ? `Filtrelerin ve izleme geçmişin nedeniyle bu gizli seçkiden yalnızca ${data.picks.length} film bulabildim.`
          : `Your filters and viewing history left only ${data.picks.length} film(s) in this hidden collection.`);
      }
    } catch (error) {
      audio.loop("popcorn", false);
      setPhase(null);
      setStage("refine");
      note(errText(error));
    }
  };

  const chatCall = async (action: "start" | "answer" | "refine" | "pick", text = "", chipId = "") => {
    setThinking(true);
    try {
      const res = await sendChat({
        action, text, chip_id: chipId, state: chatState.current, flow: flowRef.current,
        lang: langRef.current, ui_filters: filters,
      });
      const previousBase = lastRun.current?.base;

      const keepZodiac =
        (action === "refine" || action === "pick") &&
        previousBase?.mode === "zodiac";

      chatState.current = res.state;
      syncFilters(res.filters);

      if (keepZodiac) {
        chatState.current.archetype = archetype.current;
      } else {
        archetype.current = res.archetype;
      }

      lastTaste.current = res.taste;
      res.exclude_ids.forEach((id) => shown.current.add(id));
      if (res.reply) {
        const moodQuestionText = langRef.current === "Turkish"
          ? "Bu akşam nasıl bir ruh halindesin?"
          : "What mood are you in tonight?";
        const questionAlreadyShown = items.some(
          (item) => item.kind === "bot" && item.text === moodQuestionText
        );
        const replyText = questionAlreadyShown
          ? res.reply.replace(new RegExp(`\\n*${moodQuestionText.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}$`), "").trim()
          : res.reply;
        const reply: ItemBody = {
          kind: "bot",
          text: replyText,
          chips: res.ready ? undefined : res.chips,
        };
        if ((action !== "start" || text.trim()) && replyText) push(reply);
      }
      setThinking(false);
      if (res.ready) {
  if (keepZodiac && previousBase) {
    await run(
      {
        ...previousBase,
        text: res.taste,
      },
      res.filters,
      res.said,
      res.filters
    );
  } else {
    await run(
      { mode: "mood", text: res.taste },
      res.filters,
      res.said,
      res.filters
    );
  }
}
    } catch (e) {
      const x = explain(e, filters);
      note(x.text, x.chips);
    } finally {
      setThinking(false);
    }
  };

  const sendText = (text: string, chip?: Chip) => {
    const t = text.trim();
    if (!t || busy) return;
    setInput("");
    if (!chip) {
      const nextLang = detectLang(t) ?? langRef.current;
      langRef.current = nextLang;
      setLangState(nextLang);
    }
    setThinking(true);
    void (async () => {
      let match;
      try {
        match = await matchEasterEgg(t, langRef.current);
      } catch (error) {
        console.error("Could not check the hidden cinema door", error);
      }

      userSay(t);
      if (match?.matched && match.id && match.message) {
        push({ kind: "bot", text: match.message });
        await runEasterEgg(match.id);
        return;
      }

      setThinking(false);
      if (stageRef.current === "refine") void chatCall("refine", t, chip?.id ?? "");
      else if (stageRef.current === "interview") void chatCall("answer", t, chip?.id ?? "");
      else {
        flowRef.current = "normal";
        chatState.current = initialChatState("normal");
        setStage("interview");
        void chatCall("start", t);
      }
    })();
  };

  const onChip = (c: Chip) => {
    if (c.id.startsWith("relax:")) {
      const lr = lastRun.current;
      if (!lr) return;
      const nextFilters = { ...lr.soft, ...lr.locked };
      if (c.id === "relax:era") {
        delete nextFilters.min_year;
        delete nextFilters.max_year;
      } else if (c.id.startsWith("relax:mood-genre:")) {
        const genre = decodeURIComponent(c.id.slice("relax:mood-genre:".length));
        nextFilters.mood_genres = nextFilters.mood_genres?.filter((item) => item !== genre);
        if (!nextFilters.mood_genres?.length) delete nextFilters.mood_genres;
      } else if (c.id.startsWith("relax:genre:")) {
        const genre = decodeURIComponent(c.id.slice("relax:genre:".length));
        nextFilters.genres = nextFilters.genres?.filter((item) => item !== genre);
        if (!nextFilters.genres?.length) {
          delete nextFilters.genres;
          delete nextFilters.genres_all;
        }
      } else if (c.id === "relax:platform") {
        delete nextFilters.watch_providers;
      } else if (c.id.startsWith("relax:arthouse:")) {
        const option = c.id.slice("relax:arthouse:".length);
        nextFilters.arthouse_relaxed = [
          ...new Set([...(nextFilters.arthouse_relaxed ?? []), option]),
        ];
      }
      syncFilters(nextFilters);
      void run(lr.base, nextFilters, lr.said, nextFilters);
      return;
    }
    if (c.id === "ui:new") return void startMode("new");
    sendText(c.label, c);
  };

  const openChat = async (chatId: string) => {
  if (busy || busyId !== null || openingChat) return;
  if (chatId === activeChatId) return;

  setOpeningChat(true);
  setHistoryError("");

  try {
    await saveQueue.current;

    const session = await getChat(chatId);
    const data = session.payload as unknown as SessionData;

    if (
      data.version !== 1 ||
      !Array.isArray(data.items) ||
      !Array.isArray(data.shown) ||
      !Array.isArray(data.disliked) ||
      !data.filters ||
      !data.chatState ||
      !["idle", "interview", "refine"].includes(data.stage)
    ) {
      throw new Error("Invalid saved chat");
    }
    data.filters = stripLegacyStudioFilter(data.filters) as Filters;
    data.chatState = stripLegacyStudioFilter(data.chatState);
    if (data.lastRun) {
      data.lastRun.soft = stripLegacyStudioFilter(data.lastRun.soft) as Filters;
      data.lastRun.locked = stripLegacyStudioFilter(data.lastRun.locked) as Filters;
      data.lastRun.base = stripLegacyStudioFilter(data.lastRun.base) as Base;
    }

    queuedSnapshots.current.set(
      chatId,
      JSON.stringify({
        ...data,
        chatId,
        input: "",
      })
    );

    idRef.current = data.id;
    shown.current = new Set(data.shown);
    chatState.current = data.chatState;
    flowRef.current = data.flow;
    langRef.current = data.lang;
    archetype.current = data.archetype;
    lastTaste.current = data.lastTaste;
    lastRun.current = data.lastRun;

    setActiveChatId(chatId);
    setItems(hideNoMatchAlongsideResults(data.items));
    setFilters(data.filters);
    setFilterSections(data.filterSections ?? {});
    setCount(data.count);
    setWeb(data.web);
    setModel(data.model);
    setLangState(data.lang);
    setStage(data.stage);
    setTurns(data.turns);
    setDisliked(new Set(data.disliked));
    setInput("");

    setCurtainOpen(true);
    setCurtainDone(true);
  } catch (e) {
    setHistoryError(errText(e));
  } finally {
    setOpeningChat(false);
  }
};

const handleRenameChat = async (
  chatId: string,
  title: string
) => {
  if (busy || busyId !== null) return;

  const cleanTitle = title.trim();

  if (!cleanTitle) return;

  if (cleanTitle.length > 100) {
    setHistoryError(
      lang === "Turkish"
        ? "Sohbet başlığı en fazla 100 karakter olabilir."
        : "Chat title cannot exceed 100 characters."
    );
    return;
  }

  setManagingChat(true);
  setHistoryError("");

  try {
    await saveQueue.current;

    const updated = await renameChat(chatId, {
      title: cleanTitle,
    });

    setHistory((prev) =>
      prev.map((chat) =>
        chat.id === chatId ? updated : chat
      )
    );
  } catch (e) {
    setHistoryError(errText(e));
  } finally {
    setManagingChat(false);
  }
};

const handleDeleteChat = async (chatId: string) => {
  if (busy || busyId !== null) return;

  setManagingChat(true);
  setHistoryError("");

  try {
    await saveQueue.current;

    await deleteChat(chatId);

    queuedSnapshots.current.delete(chatId);

    setHistory((prev) =>
      prev.filter((chat) => chat.id !== chatId)
    );

    if (chatId === activeChatId) {
      setActiveChatId(crypto.randomUUID());

      resetAll();

      flowRef.current = "normal";

      push({ kind: "welcome" });
    }

    setSaveError("");
  } catch (e) {
    setHistoryError(errText(e));
  } finally {
    setManagingChat(false);
  }
};

  const resetAll = () => {
    langRef.current = "English";
    setLangState("English");
    setItems([]);
    setFilters({});
    setFilterSections({});
    shown.current = new Set();
    chatState.current = {};
    lastRun.current = null;
    archetype.current = "";
    lastTaste.current = "";
    flowRef.current = "normal";
    setTurns(0);
    setStage("idle");
    setInput("");
  };

  function startMode(k: ModeKind) {
    if (busy || busyId !== null) return;
    if (k === "films") return setFilmsOpen(true);
    if (k === "now-showing") return setNowShowingOpen(true);
    if (k === "new") {
      setActiveChatId(crypto.randomUUID());
      resetAll();
      push({ kind: "welcome" });
      return;
    }
    if (k === "quiz") return void push({ kind: "quiz" });
    if (k === "zodiac") return void push({ kind: "zodiac" });
    if (k === "watched") {
      archetype.current = "";
      return void run({ mode: "watched" }, {}, "");
    }
    // chat / undecided: a fresh interview
    lastRun.current = null;
    archetype.current = "";
    lastTaste.current = "";
    flowRef.current = k === "undecided" ? "undecided" : "normal";
    chatState.current = initialChatState(flowRef.current);
    setStage("interview");
    setTurns(0);
    if (k === "undecided") userSay("🤷 I don't know what to watch");
    const immediateChips: Chip[] = k === "undecided"
      ? [
          { id: "loved", label: langRef.current === "Turkish" ? "Çok sevdiğim bir film var" : "I have a favorite film" },
          { id: "_skip", label: langRef.current === "Turkish" ? "Aklıma gelmiyor" : "I can't think of one" },
        ]
      : moodQuestion(langRef.current).chips ?? [];
    push(k === "undecided"
      ? {
          kind: "bot",
          text: langRef.current === "Turkish"
            ? "Çok sevdiğin bir filmin adını yaz, oradan başlayalım."
            : "Name a film you love and we'll start from there.",
          chips: immediateChips,
        }
      : moodQuestion(langRef.current));
  }

  // ---- cards ----
  const replacePick = async (resultId: number, t: Title, action: "swap" | "watched") => {
    const lr = lastRun.current;
    if (!lr || busyId) return;
    setBusyId(t.id);
    try {
      await sendFeedback({ title_id: t.id, title: t.title, action, card: t });
      shown.current.add(t.id);
           const data = lr.eggId
             ? await recommendEasterEgg({
               egg_id: lr.eggId,
               filters: { ...lr.soft, ...lr.locked },
               exclude_ids: [...shown.current],
               count: 1,
               lang: lr.lang ?? langRef.current,
             })
             : await recommend({
               ...lr.base,
               said: lr.said,
               filters: lr.soft,
               locked: lr.locked,
               exclude_ids: [...shown.current],
               count: 1,
               lang: lr.lang ?? langRef.current,
               model: model || undefined,
               web,
               archetype: archetype.current,
               fast_swap: true,
             });
      const fresh = data.picks[0] ?? data.closest_picks?.[0];
      if (!fresh) throw new Error("No replacement film matched the active filters.");
      shown.current.add(fresh.id);
      setItems((xs) =>
        xs.map((it) => {
          if (it.kind !== "results" || it.id !== resultId) return it;
          const nextPicks = it.data.picks.filter((p) => p.id !== t.id);
          const nextClosest = (it.data.closest_picks ?? []).filter((p) => p.id !== t.id);
          const replacement = { ...fresh, poster_slot: t.poster_slot };
          if (fresh.relaxed_filters?.length) nextClosest.push(replacement);
          else nextPicks.push(replacement);
          return {
            ...it,
            data: { ...it.data, picks: nextPicks, closest_picks: nextClosest },
          };
        }),
      );
    } catch (e) {
      const x = explain(e, { ...lr.soft, ...lr.locked });
      note(x.text, x.chips);
    } finally {
      setBusyId(null);
    }
  };
  const dislikeTitle = async (t: Title) => {
    if (busyId || disliked.has(t.id)) return;

    setBusyId(t.id);

    try {
      await sendFeedback({
        title_id: t.id,
        title: t.title,
        action: "dislike",
        card: t,
      });

      shown.current.add(t.id);

      setDisliked((prev) => {
        const next = new Set(prev);
        next.add(t.id);
        return next;
      });
    } catch (e) {
      note(explain(e, filters).text);
    } finally {
      setBusyId(null);
    }
  };
  const toggleWatch = async (t: Title) => {
    const isSaved = saved.has(t.id);
    try {
      await sendFeedback({ title_id: t.id, title: t.title, action: isSaved ? "unwatchlist" : "watchlist", card: t });
      setSaved((prev) => {
        const next = new Set(prev);
        if (isSaved) next.delete(t.id);
        else next.add(t.id);
        return next;
      });
    } catch (e) {
      note(explain(e, filters).text);
    }
  };

  const enter = () => {
    audio.play("curtainOpen");
    setCurtainOpen(true);
    push({ kind: "welcome" });
  };

  // ---- render ----
  const lastIdx = items.length - 1;
  return (
    <div className={`relative min-h-screen transition-colors duration-700 ${dim ? "bg-cinema" : "bg-[#2a1a1c]"}`}>
      {dim && (
        <motion.div
          className="pointer-events-none fixed inset-x-0 top-0 h-[70vh]"
          style={{ clipPath: "polygon(42% 0, 58% 0, 100% 100%, 0 100%)", background: "linear-gradient(180deg, rgba(255,183,3,0.22), transparent)" }}
          animate={{ opacity: [0.55, 0.85, 0.6] }}
          transition={{ duration: 3, repeat: Infinity }}
        />
      )}
      {curtainDone && <ControlBar dim={dim} onToggleDim={() => setDim((d) => !d)} />}

      <main className="relative mx-auto max-w-[1500px] px-3 pb-6 pt-16">
        <h1 className="mb-4 text-center font-display text-2xl font-extrabold tracking-[0.2em] text-gold drop-shadow-[0_0_12px_rgba(212,175,55,0.5)] sm:text-3xl">
          PIGEON BROTHERS STUDIO
        </h1>

        <div className="grid grid-cols-1 gap-4 lg:grid-cols-[210px_minmax(0,1fr)_340px]">
          <div className="min-w-0 space-y-4 lg:self-start">
            <ModePanel onPick={startMode} disabled={busy} />
            <ChatHistory
  chats={history}
  loading={historyLoading}
  error={saveError || historyError}
  activeId={activeChatId}
  disabled={busy || busyId !== null}
  lang={lang}
  onRefresh={() => void refreshHistory()}
  onOpen={(id) => void openChat(id)}
  onRename={(id, title) => void handleRenameChat(id, title)}
onDelete={(id) => void handleDeleteChat(id)}
/>
          </div>

          <section className="relative flex min-h-0 min-w-0 flex-col self-start overflow-hidden rounded-md border-[6px] border-double border-gold bg-gradient-to-b from-[#1b1214] to-cinema shadow-[0_0_60px_rgba(212,175,55,0.2)] lg:sticky lg:top-16 lg:h-[calc(100vh-5rem)]">
            <div className="flex shrink-0 items-center gap-3 border-b border-gold/30 bg-black/40 px-4 py-2">
              <SafeImage srcs={[ASSETS.images.projectionist]} alt="The Chief Projectionist" hint="512x512" className="h-12 w-12 rounded-full border-2 border-gold object-cover" />
              <span className="flex-1 font-display text-sm tracking-[0.25em] text-gold">THE CHIEF PROJECTIONIST</span>
              <button onClick={() => setAiOpen(true)} className="rounded-sm border border-gold/50 px-2 py-1 font-mono text-xs text-gold hover:bg-gold/10">
                {health?.model ? `🟢 AI: ${model || health.model}` : "🔴 AI offline"}
              </button>
            </div>
            {backendNote && <div className="shrink-0 bg-amber px-4 py-1.5 text-center font-mono text-xs text-black">⚠ {backendNote}</div>}

            <div ref={boxRef} className="relative h-[62vh] min-h-0 flex-1 space-y-4 overflow-y-auto px-4 py-4 lg:h-auto lg:min-h-0 lg:flex-1">
              {items.map((it, idx) => (
                <div key={it.id} ref={idx === lastIdx ? lastRef : undefined}>
                  {it.kind === "bot" && (
                    <div className="space-y-2">
                      <Bubble who="bot">{it.text}</Bubble>
                      {it.chips && it.chips.length > 0 &&
                        (idx === lastIdx || it.chips.some((c) => c.id.startsWith("ui:"))) && (
                        <div className="flex flex-wrap gap-2 pl-1">
                          {it.chips.map((c) => (
                            <button key={c.id} disabled={busy || idx !== lastIdx} onClick={() => onChip(c)} className="rounded-full border border-gold/60 bg-gold/10 px-3 py-1.5 font-mono text-sm text-gold transition hover:bg-gold hover:text-black">
                              {c.label}
                            </button>
                          ))}
                        </div>
                      )}
                    </div>
                  )}
                  {it.kind === "user" && <Bubble who="user">{it.text}</Bubble>}

                  {it.kind === "welcome" && (
                    <div className="rounded-sm border-2 border-gold/70 bg-black/40 p-5 text-center shadow-[0_0_30px_rgba(212,175,55,0.15)]">
                      <p className="font-display text-xs tracking-[0.4em] text-amber">★ NOW SHOWING ★</p>
                      <h2 className="mt-2 font-display text-2xl text-gold">Welcome, dear guest</h2>
                      <p className="mx-auto mt-2 max-w-md text-base text-cream/80">
                        I'm the Chief Projectionist. Chat with me (I understand English and Turkish), or pick a mode on the left. Use the filters on the right to be exact.
                      </p>
                      <div className="mt-4 flex flex-wrap justify-center gap-2">
                        {([["💬 Chat with me", "chat"], ["🎲 Vibe Test", "quiz"], ["🔮 Zodiac", "zodiac"], ["🤷 Can't decide?", "undecided"]] as [string, ModeKind][]).map(([label, k]) => (
                          <button key={k} onClick={() => startMode(k)} disabled={busy} className="rounded-full border border-gold bg-gold/10 px-4 py-2 font-mono text-sm text-gold transition hover:bg-gold hover:text-black disabled:opacity-50">
                            {label}
                          </button>
                        ))}
                      </div>
                    </div>
                  )}

                  {it.kind === "quiz" && (
                    <Quiz
                      onDone={(answers) => {
                        replaceItem(it.id, { kind: "user", text: "🎲 Vibe test complete" });
                        archetype.current = "";
                        chatState.current = { flow: "normal", slot: "", asked: ALL_SLOTS, filters: {}, moods: [], said: [], archetype: "", seen: [] };
                        setStage("refine");
                        void run({ mode: "test", answers }, {}, "");
                      }}
                    />
                  )}
                  {it.kind === "zodiac" && (
                    <ZodiacPicker
                      onPick={(key, label) => {
                        replaceItem(it.id, { kind: "user", text: `🔮 ${label}` });
                        archetype.current = `The ${label} Stargazer`;
                        chatState.current = { flow: "normal", slot: "", asked: ALL_SLOTS, filters: {}, moods: [], said: [], archetype: archetype.current, seen: [] };
                        setStage("refine");
                        void run({ mode: "zodiac", zodiac: key }, {}, label);
                      }}
                    />
                  )}

                  {it.kind === "results" && (() => {
                    const closest = it.data.closest_picks ?? [];
                    const resultLang = it.lang ?? lang;
                    const relaxed = [...new Set(closest.flatMap((pick) => pick.relaxed_filters ?? []))];
                    return (
                      <div className="space-y-4">
                        {it.data.intro && <Bubble who="bot">{it.data.intro}</Bubble>}
                        {[...it.data.picks, ...(it.data.closest_picks ?? [])]
                          .some((pick) => (pick.providers?.length ?? 0) > 0) && (
                          <div className="space-y-1 rounded-sm border border-amber/50 bg-amber/10 p-2">
                        <p className="text-center text-xs text-amber">
                          {resultLang === "Turkish"
                            ? "Platform bilgisi değişebilir; bu film artık bu platformda olmayabilir."
                            : "Platform information may change; this film may no longer be on this platform."}
                        </p>
                        <p className="text-center text-[10px] text-cream/55">
                          {resultLang === "Turkish" ? "Platform verileri: JustWatch" : "Platform data: JustWatch"}
                        </p>
                          </div>
                        )}
                        <Ticket ticket={it.data.ticket} archetype={it.data.archetype} lang={resultLang} />
                        {it.data.picks.length > 0 && (
                          <div className="grid gap-4 [grid-template-columns:repeat(auto-fill,minmax(250px,1fr))]">
                            {it.data.picks.map((p) => (
                              <PosterCard
                                key={p.id}
                                title={p}
                                saved={saved.has(p.id)}
                                disliked={disliked.has(p.id)}
                                busy={busyId === p.id}
                                lang={resultLang}
                                model={model}
                                onWatch={() => toggleWatch(p)}
                                onSwap={() => replacePick(it.id, p, "swap")}
                                onSeen={() => replacePick(it.id, p, "watched")}
                                onDislike={() => dislikeTitle(p)}
                              />
                            ))}
                          </div>
                        )}
                        {closest.length > 0 && (
                          <section className="space-y-3">
                            <div className="text-center">
                              <h3 className="font-display text-lg text-amber">
                                {resultLang === "Turkish" ? "En yakın eşleşmeler" : "Closest matches"}
                              </h3>
                              <p className="font-mono text-sm text-cream/60">
                                {resultLang === "Turkish" ? "Gevşetilen filtreler: " : "Relaxed filters: "}
                                {relaxed.join(", ")}
                              </p>
                            </div>
                            <div className="grid gap-4 [grid-template-columns:repeat(auto-fill,minmax(250px,1fr))]">
                              {closest.map((p) => (
                                <div key={p.id} className="space-y-2">
                                  <p className="text-center font-mono text-xs text-amber/80">
                                    {resultLang === "Turkish" ? "Gevşetilen: " : "Relaxed: "}
                                    {(p.relaxed_filters ?? []).join(", ")}
                                  </p>
                                  <PosterCard
                                    title={p}
                                    saved={saved.has(p.id)}
                                    disliked={disliked.has(p.id)}
                                    busy={busyId === p.id}
                                    lang={resultLang}
                                    model={model}
                                    onWatch={() => toggleWatch(p)}
                                    onSwap={() => replacePick(it.id, p, "swap")}
                                    onSeen={() => replacePick(it.id, p, "watched")}
                                    onDislike={() => dislikeTitle(p)}
                                  />
                                </div>
                              ))}
                            </div>
                          </section>
                        )}
                        <p className="text-center font-mono text-sm text-cream/50">
                          {resultLang === "Turkish"
                            ? 'Tam istediğin gibi değil mi? "daha karanlık", "daha kısa" veya "Türk filmi" gibi değişiklikler isteyebilir ya da yeni sohbet başlatabilirsin.'
                            : 'Not quite right? Tell me what to change: "darker", "shorter", "a Turkish film"… or start a New chat.'}
                        </p>
                      </div>
                    );
                  })()}
                </div>
              ))}
            </div>

            {stage === "interview" && turns > 0 && !busy && (
              <div className="shrink-0 border-t border-gold/20 bg-black/30 px-4 py-2 text-center">
                <button onClick={() => void chatCall("pick")} className="rounded-full border border-amber px-4 py-1 font-mono text-sm text-amber transition hover:bg-amber hover:text-black">
                  🎬 Just pick for me
                </button>
              </div>
            )}

            <div className="flex shrink-0 gap-2 border-t border-gold/30 bg-black/50 p-3">
              <input
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && sendText(input)}
                disabled={busy}
                placeholder="Type here, or pick an answer above…"
                className="flex-1 rounded-sm border border-gold/40 bg-black/60 px-3 py-2 text-base text-cream placeholder:text-cream/40 focus:border-amber focus:outline-none disabled:opacity-50"
              />
              <button onClick={() => sendText(input)} disabled={busy || !input.trim()} className="flex items-center gap-2 rounded-sm bg-gold px-4 py-2 font-display text-sm font-bold tracking-wider text-black transition hover:bg-amber disabled:opacity-40">
                <Send size={16} /> SEND
              </button>
            </div>

            <AnimatePresence>
              {phase === "popcorn" && <PopcornLoader key="popcorn" />}
              {phase === "emblem" && <EmblemReveal key="emblem" />}
            </AnimatePresence>
            <div className={`pointer-events-none absolute inset-0 z-20 ${dim ? "shadow-[inset_0_0_140px_rgba(0,0,0,0.85)]" : "shadow-[inset_0_0_90px_rgba(0,0,0,0.45)]"}`} />
          </section>

          <FilterPanel
            filters={filters}
            facets={facets}
            facetsNote={facetsNote}
            hasCerts={health?.has_certs ?? false}
            webReason={health?.web_reason ?? "ok"}
            count={count}
            setCount={setCount}
            web={web}
            setWeb={setWeb}
            setFilter={setFilter}
            setProviderSelection={setProviderSelection}
            setYears={setYears}
            lang={lang}
            openSections={filterSections}
            onToggleSection={toggleFilterSection}
            clear={() => syncFilters({})}
            onQuickPick={quickPick}
            disabled={busy}
          />
        </div>

        <p className="mt-4 text-center font-mono text-[11px] text-cream/40">
          Runs on your computer. Film data and posters courtesy of TMDB. This product uses the TMDB API but is not endorsed or certified by TMDB.
        </p>
      </main>

      {!curtainDone && <Curtains open={curtainOpen} onEnter={enter} onOpened={() => setCurtainDone(true)} />}
      <MyFilmsModal
        open={filmsOpen}
        onClose={() => setFilmsOpen(false)}
        onRecommend={() => startMode("watched")}
        onWatchlistChanged={(ids) => setSaved(new Set(ids))}
      />
      {nowShowingOpen && (
        <NowShowingModal
          filters={filters}
          lang={lang}
          saved={saved}
          onWatch={(title) => void toggleWatch(title)}
          onClose={() => setNowShowingOpen(false)}
        />
      )}
      <AIPanel open={aiOpen} onClose={() => setAiOpen(false)} models={models} model={model} setModel={setModel} activeModel={health?.model ?? null} />
    </div>
  );
}
