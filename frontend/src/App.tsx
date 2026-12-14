import { useEffect, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { Send } from "lucide-react";
import {
  ApiError, getFacets, getHealth, getModels, getWatchlist, recommend, sendChat, sendFeedback,
} from "./api";
import { ASSETS } from "./config/assets";
import { useCinemaAudio } from "./hooks/useCinemaAudio";
import type { Base, Chip, Facets, Filters, Health, RecommendResponse, Title } from "./types";
import AIPanel from "./components/AIPanel";
import ControlBar from "./components/ControlBar";
import Curtains from "./components/Curtains";
import EmblemReveal from "./components/EmblemReveal";
import FilterPanel from "./components/FilterPanel";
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
type ItemBody =
  | { kind: "bot"; text: string; chips?: Chip[] }
  | { kind: "user"; text: string }
  | { kind: "welcome" }
  | { kind: "quiz" }
  | { kind: "zodiac" }
  | { kind: "results"; data: RecommendResponse };
type Item = ItemBody & { id: number };

const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));
const errText = (e: unknown) => (e instanceof Error ? e.message : String(e));

const TR_CHARS = /[çğıöşüÇĞİÖŞÜ]/;
const TR_WORDS = new Set(["selam", "merhaba", "naber", "istiyorum", "olsun", "evet", "hayır", "hayir", "dizi", "izlemek", "türk", "aile", "komik", "korku", "ben", "bana", "öner", "oner", "ne", "nasıl"]);
const EN_WORDS = new Set(["the", "is", "are", "what", "want", "movie", "something", "please", "hello", "hi", "yes", "no", "funny", "scary", "me", "my"]);

function detectLang(text: string): Lang | null {
  if (TR_CHARS.test(text)) return "Turkish";
  const words = text.toLowerCase().match(/[a-zçğıöşü]+/g) ?? [];
  let tr = 0;
  let en = 0;
  words.forEach((w) => {
    if (TR_WORDS.has(w)) tr++;
    if (EN_WORDS.has(w)) en++;
  });
  return tr > en ? "Turkish" : en > 0 ? "English" : null;
}

function describeFilters(f: Filters, tr: boolean): string {
  const parts: string[] = [];
  if (f.min_year || f.max_year) parts.push(`${f.min_year ?? "…"}–${f.max_year ?? "…"}`);
  if (f.country) parts.push(`${tr ? "ülke" : "country"}: ${f.country}`);
  if (f.person) parts.push(f.person);
  if (f.max_cert) parts.push(`${tr ? "yaş sınırı ≤" : "age ≤"} ${f.max_cert}`);
  if (f.max_runtime) parts.push(`≤ ${f.max_runtime} ${tr ? "dk" : "min"}`);
  if (f.min_rating) parts.push(`${tr ? "TMDB puanı" : "TMDB rating"} ≥ ${f.min_rating}`);
  if (f.genres?.length) parts.push(f.genres.join("/"));
  if (f.exclude_genres?.length) parts.push(`${tr ? "hariç" : "not"} ${f.exclude_genres.join("/")}`);
  return parts.join(", ");
}

const DROP_LABEL: Record<string, [string, string]> = {
  genres: ["genre", "tür"], min_rating: ["minimum TMDB rating", "minimum TMDB puanı"],
  max_runtime: ["length", "süre"], min_year: ["start year", "başlangıç yılı"], max_year: ["end year", "bitiş yılı"],
};
const ALL_SLOTS = ["mood", "age", "genre", "person", "era", "country", "extra"];
const DEFAULT_TASTE = "a well-loved, highly rated film";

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

export default function App() {
  const audio = useCinemaAudio();
  const { setHum } = audio;

  const [curtainOpen, setCurtainOpen] = useState(false);
  const [curtainDone, setCurtainDone] = useState(false);
  const [dim, setDim] = useState(true);
  const [items, setItems] = useState<Item[]>([]);
  const [phase, setPhase] = useState<"popcorn" | "emblem" | null>(null);
  const [thinking, setThinking] = useState(false);
  const [input, setInput] = useState("");
  const [filters, setFilters] = useState<Filters>({});
  const [count, setCount] = useState(3);
  const [web, setWeb] = useState(true);
  const [facets, setFacets] = useState<Facets | null>(null);
  const [facetsNote, setFacetsNote] = useState("");
  const [models, setModels] = useState<string[]>([]);
  const [model, setModel] = useState("");
  const [health, setHealth] = useState<Health | null>(null);
  const [saved, setSaved] = useState<Set<string>>(new Set());
  const [busyId, setBusyId] = useState<string | null>(null);
  const [filmsOpen, setFilmsOpen] = useState(false);
  const [aiOpen, setAiOpen] = useState(false);
  const [lang, setLangState] = useState<Lang>("English"); // English until the viewer writes Turkish
  const [stage, setStageState] = useState<Stage>("idle");
  const [turns, setTurns] = useState(0);
  const [backendNote, setBackendNote] = useState("");

  const idRef = useRef(0);
  const shown = useRef<Set<string>>(new Set());
  const chatState = useRef<Record<string, unknown>>({});
  const flowRef = useRef<"normal" | "undecided">("normal");
  const stageRef = useRef<Stage>("idle");
  const langRef = useRef<Lang>("English");
  const archetype = useRef("");
  const lastTaste = useRef("");
  const lastRun = useRef<{ base: Base; soft: Filters; said: string; locked: Filters } | null>(null);
  const boxRef = useRef<HTMLDivElement | null>(null);
  const lastRef = useRef<HTMLDivElement | null>(null);

  const busy = phase !== null || thinking;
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
  const note = (text: string, chips?: Chip[]) => push({ kind: "bot", text, chips });
  const userSay = (text: string) => {
    const l = detectLang(text);
    if (l) {
      langRef.current = l;
      setLangState(l);
    }
    setTurns((n) => n + 1);
    push({ kind: "user", text });
  };

  const setFilter = <K extends keyof Filters>(key: K, value: Filters[K] | undefined) =>
    setFilters((prev) => {
      const next = { ...prev };
      const empty = value === undefined || (value as unknown) === "" || (typeof value === "number" && !value) ||
        (Array.isArray(value) && value.length === 0);
      if (empty) delete next[key];
      else next[key] = value as Filters[K];
      return next;
    });
  const setYears = (a?: number, b?: number) =>
    setFilters((prev) => {
      const next = { ...prev };
      if (a) next.min_year = a;
      else delete next.min_year;
      if (b) next.max_year = b;
      else delete next.max_year;
      return next;
    });

  /** Turns an error into a chat message that says WHY nothing was found. */
  const explain = (e: unknown, active: Filters): { text: string; chips?: Chip[] } => {
    const d = e instanceof ApiError && e.detail && typeof e.detail === "object"
      ? (e.detail as { code?: string; web?: string; relaxed?: boolean; dropped?: string[] })
      : null;
    if (d?.code === "NO_MATCH") {
      const w = d.web ?? "";
      const dropped = Array.isArray(d.dropped) ? d.dropped : [];
      const droppedNames = dropped
        .map((key) => (DROP_LABEL[key] ? tr(DROP_LABEL[key][0], DROP_LABEL[key][1]) : key))
        .join(", ");
      const effectiveFilters = { ...active };
      dropped.forEach((key) => { delete effectiveFilters[key as keyof Filters]; });
      const relaxedMessage = d.relaxed && droppedNames
        ? tr(
          `I loosened ${droppedNames}, but still couldn't find a match.`,
          `Yeterli sonuç bulamadığım için şu filtreleri gevşettim: ${droppedNames}. Yine de uygun film bulamadım.`,
        )
        : "";
      const why =
        w === "off" ? tr("Internet search is switched off (checkbox in the filters).", "İnternet araması kapalı (filtrelerdeki kutu).")
        : w === "no_key" ? tr("Internet search is on, but the backend has no TMDB key. Put your key in keys.bat and start the backend with run_backend.bat.", "İnternet araması açık ama backend'de TMDB anahtarı yok. Anahtarını keys.bat dosyasına yaz ve backend'i run_backend.bat ile başlat.")
        : w === "offline" ? tr("Internet search failed: no connection.", "İnternet araması başarısız: bağlantı yok.")
        : w.startsWith("error") ? tr(`Internet search failed (${w}).`, `İnternet araması başarısız oldu (${w}).`)
        : w === "ok" ? tr("I searched the internet too and found nothing.", "İnternette de aradım, bir şey bulamadım.")
        : "";
      const fl = describeFilters(effectiveFilters, langRef.current === "Turkish");
      return {
        text: [
          tr("No film matches all your filters.", "Filtrelerinin hepsine uyan film bulamadım."),
          fl && tr(`Active filters: ${fl}.`, `Etkin filtreler: ${fl}.`),
          relaxedMessage,
          why,
        ].filter(Boolean).join("\n"),
        chips: [
          { id: "ui:clear", label: tr("Clear filters and retry", "Filtreleri temizle ve tekrar dene") },
          { id: "ui:new", label: tr("New chat", "Yeni sohbet") },
        ],
      };
    }
    const msg = errText(e);
    if (msg === "NO_WATCHED") {
      return { text: tr("Add some watched films first (My films → Watched).", "Önce izlediğin filmleri ekle (My films → Watched).") };
    }
    return { text: `🎞️ ${tr("The projector jammed", "Projektör takıldı")}: ${msg}` };
  };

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
    lastRun.current = { base, soft, said, locked };
    lastTaste.current = base.text || lastTaste.current;
    setPhase("popcorn");
    audio.loop("popcorn", true); // plays for as long as the search takes
    const started = Date.now();
    let data: RecommendResponse | null = null;
    let failure: unknown = null;
    try {
      data = await recommend({
        ...base, said, filters: soft, locked, exclude_ids: [...shown.current], count,
        lang: langRef.current, model: model || undefined, web, archetype: archetype.current,
      });
      const left = 1200 - (Date.now() - started);
      if (left > 0) await sleep(left);
    } catch (e) {
      failure = e;
    }
    audio.loop("popcorn", false);
    if (!data) {
      setPhase(null);
      setStage("refine"); // what the viewer types next adjusts this search
      const x = explain(failure, { ...soft, ...locked });
      note(x.text, x.chips);
      return;
    }

    setPhase("emblem");
    audio.play("drumroll");
    await sleep(2400);
    data.picks.forEach((p) => shown.current.add(p.id));
    lastTaste.current = data.query;
    setStage("refine");
    setPhase(null);
    audio.play("coo", 2000); // one coo, two seconds at most
    window.setTimeout(() => audio.play("ticketTear"), 450);

    if (data.dropped.length > 0) {
      const names = data.dropped.map((k) => (DROP_LABEL[k] ? tr(DROP_LABEL[k][0], DROP_LABEL[k][1]) : k)).join(", ");
      note(tr(`Too few matches, so I loosened: ${names}.`, `Yeterli film çıkmadı, şunları gevşettim: ${names}.`));
    } else if (data.picks.length < count) {
      note(tr(`Only ${data.picks.length} film(s) match your filters.`, `Filtrelerine uyan sadece ${data.picks.length} film var.`));
    }
    if (data.used_web) note(tr("I also searched the internet (TMDB) for this.", "Bunun için internette de (TMDB) aradım."));
    push({ kind: "results", data });
  };

  const quickPick = () => {
    if (busy) return;
    archetype.current = "";
    push({ kind: "user", text: "🎬 Recommend me a film" });
    void run({ mode: "mood", text: lastTaste.current || DEFAULT_TASTE }, {}, "");
  };

  const retryClear = async () => {
    const lr = lastRun.current;
    setFilters({});
    if (!lr || busy) return;
    await run(lr.base, lr.soft, lr.said, {});
  };

  // ---- chat (instant: fixed questions, no LLM) ----
  const chatCall = async (action: "start" | "answer" | "refine" | "pick", text = "", chipId = "") => {
    setThinking(true);
    try {
      const res = await sendChat({
        action, text, chip_id: chipId, state: chatState.current, flow: flowRef.current,
        lang: langRef.current, ui_filters: filters,
      });
      chatState.current = res.state;
      archetype.current = res.archetype;
      lastTaste.current = res.taste;
      res.exclude_ids.forEach((id) => shown.current.add(id));
      if (res.reply) push({ kind: "bot", text: res.reply, chips: res.ready ? undefined : res.chips });
      setThinking(false);
      if (res.ready) await run({ mode: "mood", text: res.taste }, res.filters, res.said);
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
    userSay(t);
    if (stageRef.current === "refine") void chatCall("refine", t, chip?.id ?? "");
    else if (stageRef.current === "interview") void chatCall("answer", t, chip?.id ?? "");
    else {
      flowRef.current = "normal";
      chatState.current = {};
      setStage("interview");
      void chatCall("start", t);
    }
  };

  const onChip = (c: Chip) => {
    if (c.id === "ui:clear") return void retryClear();
    if (c.id === "ui:new") return void startMode("new");
    sendText(c.label, c);
  };

  const resetAll = () => {
    setItems([]);
    shown.current = new Set();
    chatState.current = {};
    lastRun.current = null;
    archetype.current = "";
    lastTaste.current = "";
    setTurns(0);
    setStage("idle");
    setInput("");
  };

  function startMode(k: ModeKind) {
    if (busy) return;
    if (k === "films") return setFilmsOpen(true);
    if (k === "new") {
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
    chatState.current = {};
    flowRef.current = k === "undecided" ? "undecided" : "normal";
    setStage("interview");
    setTurns(0);
    if (k === "undecided") userSay("🤷 I don't know what to watch");
    void chatCall("start");
  }

  // ---- cards ----
  const replacePick = async (resultId: number, t: Title, action: "swap" | "watched") => {
    const lr = lastRun.current;
    if (!lr || busyId) return;
    setBusyId(t.id);
    try {
      await sendFeedback({ title_id: t.id, title: t.title, action, card: t });
      shown.current.add(t.id);
      const data = await recommend({
        ...lr.base, said: lr.said, filters: lr.soft, locked: lr.locked, exclude_ids: [...shown.current],
        count: 1, lang: langRef.current, model: model || undefined, web, archetype: archetype.current,
      });
      const fresh = data.picks[0];
      shown.current.add(fresh.id);
      setItems((xs) =>
        xs.map((it) =>
          it.kind === "results" && it.id === resultId
            ? { ...it, data: { ...it.data, picks: it.data.picks.map((p) => (p.id === t.id ? { ...fresh, poster_slot: p.poster_slot } : p)) } }
            : it,
        ),
      );
    } catch (e) {
      const x = explain(e, { ...lr.soft, ...lr.locked });
      note(x.text, x.chips);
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
      {curtainDone && <ControlBar dim={dim} onToggleDim={() => setDim((d) => !d)} onWatchlist={() => setFilmsOpen(true)} />}

      <main className="relative mx-auto max-w-[1500px] px-3 pb-6 pt-16">
        <h1 className="mb-4 text-center font-display text-2xl font-extrabold tracking-[0.2em] text-gold drop-shadow-[0_0_12px_rgba(212,175,55,0.5)] sm:text-3xl">
          PIGEON BROTHERS STUDIO
        </h1>

        <div className="grid gap-4 lg:grid-cols-[210px_minmax(0,1fr)_340px]">
          <ModePanel onPick={startMode} disabled={busy} />

          <section className="relative self-start overflow-hidden rounded-md border-[6px] border-double border-gold bg-gradient-to-b from-[#1b1214] to-cinema shadow-[0_0_60px_rgba(212,175,55,0.2)]">
            <div className="flex items-center gap-3 border-b border-gold/30 bg-black/40 px-4 py-2">
              <SafeImage srcs={[ASSETS.images.projectionist]} alt="The Chief Projectionist" hint="512x512" className="h-12 w-12 rounded-full border-2 border-gold object-cover" />
              <span className="flex-1 font-display text-sm tracking-[0.25em] text-gold">THE CHIEF PROJECTIONIST</span>
              <button onClick={() => setAiOpen(true)} className="rounded-sm border border-gold/50 px-2 py-1 font-mono text-xs text-gold hover:bg-gold/10">
                {health?.model ? `🟢 AI: ${model || health.model}` : "🔴 AI offline"}
              </button>
            </div>
            {backendNote && <div className="bg-amber px-4 py-1.5 text-center font-mono text-xs text-black">⚠ {backendNote}</div>}

            <div ref={boxRef} className="relative h-[62vh] space-y-4 overflow-y-auto px-4 py-4">
              {items.map((it, idx) => (
                <div key={it.id} ref={idx === lastIdx ? lastRef : undefined}>
                  {it.kind === "bot" && (
                    <div className="space-y-2">
                      <Bubble who="bot">{it.text}</Bubble>
                      {it.chips && it.chips.length > 0 && idx === lastIdx && !busy && (
                        <div className="flex flex-wrap gap-2 pl-1">
                          {it.chips.map((c) => (
                            <button key={c.id} onClick={() => onChip(c)} className="rounded-full border border-gold/60 bg-gold/10 px-3 py-1.5 font-mono text-sm text-gold transition hover:bg-gold hover:text-black">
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

                  {it.kind === "results" && (
                    <div className="space-y-4">
                      {it.data.intro && <Bubble who="bot">{it.data.intro}</Bubble>}
                      <Ticket ticket={it.data.ticket} archetype={it.data.archetype} />
                      <div className="grid gap-4 [grid-template-columns:repeat(auto-fill,minmax(250px,1fr))]">
                        {it.data.picks.map((p) => (
                          <PosterCard
                            key={p.id}
                            title={p}
                            saved={saved.has(p.id)}
                            busy={busyId === p.id}
                            lang={lang}
                            model={model}
                            onWatch={() => toggleWatch(p)}
                            onSwap={() => replacePick(it.id, p, "swap")}
                            onSeen={() => replacePick(it.id, p, "watched")}
                          />
                        ))}
                      </div>
                      <p className="text-center font-mono text-sm text-cream/50">
                        Not quite right? Tell me what to change: "darker", "shorter", "a Turkish film"… or start a New chat.
                      </p>
                    </div>
                  )}
                </div>
              ))}
            </div>

            {stage === "interview" && turns > 0 && !busy && (
              <div className="border-t border-gold/20 bg-black/30 px-4 py-2 text-center">
                <button onClick={() => void chatCall("pick")} className="rounded-full border border-amber px-4 py-1 font-mono text-sm text-amber transition hover:bg-amber hover:text-black">
                  🎬 Just pick for me
                </button>
              </div>
            )}

            <div className="flex gap-2 border-t border-gold/30 bg-black/50 p-3">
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
            setYears={setYears}
            clear={() => setFilters({})}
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
      <AIPanel open={aiOpen} onClose={() => setAiOpen(false)} models={models} model={model} setModel={setModel} activeModel={health?.model ?? null} />
    </div>
  );
}
