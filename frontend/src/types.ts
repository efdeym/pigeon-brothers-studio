export interface Title {
  id: string;
  tmdb_id: number;
  title: string;
  year: number;
  rating: number;
  runtime: number;
  genres: string[];
  countries: string[];
  cert: string;
  director: string;
  cast: string[];
  imdb_id: string;
  imdb_rating: number | null;
  why: string;
  synopsis: string;
  overview: string;
  relaxed_filters?: string[];
  providers?: string[];
  poster_slot: number;
  poster: string | null;
  source: "local" | "web";
}

export interface Ticket {
  date: string;
  seat: string;
}

export interface RecommendResponse {
  archetype: string;
  intro: string;
  relaxed: boolean;
  dropped: string[];
  used_web: boolean;
  unrecognized_exclusions?: string[];
  query: string;
  picks: Title[];
  closest_picks?: Title[];
  ticket: Ticket;
}

export interface EasterEggMatch {
  matched: boolean;
  id?: string;
  message?: string;
}

export interface Filters {
  max_runtime?: number;
  min_year?: number;
  max_year?: number;
  min_rating?: number;
  mood_genres?: string[];
  genres?: string[];
  genres_all?: boolean;
  exclude_genres?: string[];
  exclude_persons?: string[];
  required_themes?: string[];
  exclude_themes?: string[];
  exclude_collections?: string[];
  include_movie_ids?: number[];
  movie_query?: string;
  exclude_people?: string[];
  country?: string;
  countries?: string[];
  exclude_countries?: string[];
  arthouse?: boolean;
  arthouse_relaxed?: string[];
  person?: string;
  persons?: string[];
  persons_all?: boolean;
  directors?: string[];
  person_role?: "cast" | "director";
  max_cert?: string;
  watch_providers?: number[];
  provider_names?: Record<string, string>;
  companies?: number[];
  company_names?: Record<string, string>;
  providers?: string[];
}

export interface RecommendBody {
  mode: "mood" | "zodiac" | "test" | "watched";
  text?: string;
  said?: string;
  zodiac?: string;
  answers?: Record<string, string>;
  filters?: Filters;
  locked?: Filters;
  exclude_ids?: string[];
  count?: number;
  lang?: string;
  model?: string;
  web?: boolean;
  archetype?: string;
  fast_swap?: boolean;
}

export type Base = Pick<RecommendBody, "mode" | "text" | "zodiac" | "answers">;

export interface Chip {
  id: string;
  label: string;
}

export interface ChatBody {
  action: "start" | "answer" | "refine" | "pick";
  text: string;
  chip_id: string;
  state: Record<string, unknown>;
  flow: "normal" | "undecided";
  lang: string;
  ui_filters: Filters;
}

export interface ChatResponse {
  reply: string;
  chips: Chip[];
  ready: boolean;
  state: Record<string, unknown>;
  taste: string;
  said: string;
  filters: Filters;
  archetype: string;
  exclude_ids: string[];
}

export interface Facets {
  countries: { code: string; name: string; count: number }[];
  genres: string[];
  years: { min: number; max: number };
}

export interface WatchProvider {
  provider_id: number;
  provider_name: string;
  display_priority: number;
  logo_path: string | null;
}

export interface ProductionCompany {
  id: number;
  name: string;
  logo_path: string | null;
}

export interface Health {
  model: string | null;
  titles: number;
  has_certs: boolean;
  web_reason: string; // ok | no_key | offline
}

export interface AiCheck {
  checks: { status: "ok" | "bad" | "info"; text: string }[];
  model: string | null;
}
// ---- Chat history types ----

export interface ChatSummary {
  id: string;
  title: string;
  created_at: number;
  updated_at: number;
}

export interface ChatSession extends ChatSummary {
  payload: Record<string, unknown>;
}

export interface ChatSaveBody {
  title: string;
  payload: Record<string, unknown>;
}

export interface ChatRenameBody {
  title: string;
}

export interface ChatTitleBody {
  text: string;
  model?: string;
}