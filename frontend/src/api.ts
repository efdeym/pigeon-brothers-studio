import type {
  AiCheck,
  ChatBody,
  ChatResponse,
  Facets,
  Health,
  RecommendBody,
  RecommendResponse,
  Title,
  ChatSummary,
  ChatSession,
  ChatSaveBody,
  ChatRenameBody,
  ChatTitleBody,
  EasterEggMatch,
  Filters,
  WatchProvider,
  ProductionCompany,
} from "./types";

export const API = import.meta.env.VITE_API_URL ?? "http://127.0.0.1:8000";

export class ApiError extends Error {
  detail: unknown;
  constructor(message: string, detail?: unknown) {
    super(message);
    this.detail = detail;
  }
}

/** Posters served by the backend start with /api/: give them the backend address. */
export const posterSrc = (p: string | null) => (p && p.startsWith("/api/") ? API + p : p);

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(API + path, init);
  } catch {
    throw new ApiError("Can't reach the backend. Is `uvicorn main:app --port 8000` running?");
  }
  if (!res.ok) {
    let msg = res.statusText;
    let detail: unknown;
    try {
      detail = (await res.json()).detail;
      msg = typeof detail === "string" ? detail : JSON.stringify(detail);
    } catch {
      /* keep statusText */
    }
    throw new ApiError(msg, detail);
  }
  return res.json() as Promise<T>;
}

const post = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});
const q = (s: string) => encodeURIComponent(s);

export const recommend = (b: RecommendBody) => call<RecommendResponse>("/api/recommend", post(b));
export const matchEasterEgg = (text: string, lang: string) =>
  call<EasterEggMatch>("/api/easter-egg/match", post({ text, lang }));
export const recommendEasterEgg = (b: {
  egg_id: string;
  filters: Filters;
  exclude_ids: string[];
  count: number;
  lang: string;
}) => call<RecommendResponse>("/api/easter-egg/recommend", post(b));
export const localizePicks = (picks: Title[], model?: string) =>
  call<{ picks: Title[] }>("/api/localize", post({ picks, lang: "Turkish", model }))
    .then((result) => result.picks);
export const sendChat = (b: ChatBody) => call<ChatResponse>("/api/chat", post(b));
export const sendFeedback = (b: { title_id: string; title: string; action: string; card?: Title }) =>
  call<{ ok: boolean }>("/api/feedback", post(b));
export const getWatchlist = () => call<Title[]>("/api/watchlist");
export const getWatched = () => call<Title[]>("/api/watched");
export const getHealth = () => call<Health>("/api/health");
export const getModels = () => call<{ models: string[]; default: string | null }>("/api/models");
export const getFacets = () => call<Facets>("/api/facets");
export const getWatchProviders = (region: string) =>
  call<WatchProvider[]>(`/api/watch-providers?region=${q(region)}`);
export const searchCompanies = (query: string) =>
  call<ProductionCompany[]>(`/api/companies?q=${q(query)}`);
export const getNowShowing = (params: { region: string; genres: string[]; genres_all: boolean; exclude_genres: string[] }) => {
  const query = new URLSearchParams({ region: params.region, genres_all: String(params.genres_all) });
  params.genres.forEach((genre) => query.append("genres", genre));
  params.exclude_genres.forEach((genre) => query.append("exclude_genres", genre));
  return call<{ picks: Title[] }>(`/api/now-showing?${query}`);
};
export const generateChatTitle = (body: ChatTitleBody) =>
  call<{ title: string }>("/api/chat-title", post(body));
export const searchPeople = (text: string) => call<string[]>(`/api/people?q=${q(text)}`);
export const searchTitles = (text: string) =>
  call<{ id: string; title: string; year: number }[]>(`/api/titles?q=${q(text)}`);
export const aiCheck = (model?: string) => call<AiCheck>(`/api/ai-check${model ? `?model=${q(model)}` : ""}`);
export const getImdb = (imdbId: string) =>
  call<{ rating: number | null; enabled: boolean }>(`/api/imdb?imdb_id=${q(imdbId)}`);
export const getBuzz = (p: { title: string; year: number; tmdb_id: number; lang: string; model?: string; people: string[] }) => {
  const params = new URLSearchParams({
    title: p.title,
    year: String(p.year),
    tmdb_id: String(p.tmdb_id),
    lang: p.lang,
  });
  if (p.model) params.set("model", p.model);
  p.people.forEach((person) => params.append("people", person));
  return call<{ summary: string; sources: { title: string; href: string }[] }>(`/api/buzz?${params}`);
};
// ---- Chat history API ----

export const getChats = () =>
  call<ChatSummary[]>("/api/chats");


export const getChat = (chatId: string) =>
  call<ChatSession>(`/api/chats/${q(chatId)}`);


export const saveChat = (
  chatId: string,
  body: ChatSaveBody
) =>
  call<ChatSession>(`/api/chats/${q(chatId)}`, {
    method: "PUT",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(body),
  });


export const renameChat = (
  chatId: string,
  body: ChatRenameBody
) =>
  call<ChatSession>(`/api/chats/${q(chatId)}`, {
    method: "PATCH",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(body),
  });


export const deleteChat = (chatId: string) =>
  call<{ ok: boolean; id: string }>(
    `/api/chats/${q(chatId)}`,
    {
      method: "DELETE",
    }
  );