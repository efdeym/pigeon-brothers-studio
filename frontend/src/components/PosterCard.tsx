import { useEffect, useState } from "react";
import { motion } from "framer-motion";
import { API, getBuzz, getImdb } from "../api";
import { ASSETS } from "../config/assets";
import type { Title } from "../types";
import SafeImage from "./SafeImage";

interface Props {
  title: Title;
  saved: boolean;
  disliked: boolean;
  busy: boolean;
  lang: string;
  model: string;
  onWatch: () => void;
  onSwap: () => void;
  onSeen: () => void;
  onDislike: () => void;
  nowShowing?: boolean;
}


interface Buzz {
  loading?: boolean;
  error?: string;
  summary?: string;
  sources?: { title: string; href: string }[];
}

  export default function PosterCard({
    title: t,
    saved,
    disliked,
    busy,
    lang,
    model,
    onWatch,
    onSwap,
    onSeen,
    onDislike,
    nowShowing = false,
  }: Props) {
  const [imdb, setImdb] = useState<number | null>(t.imdb_rating);
  const [buzz, setBuzz] = useState<Buzz | null>(null);

  useEffect(() => {
    if (t.imdb_id && t.imdb_rating == null) {
      getImdb(t.imdb_id).then((r) => setImdb(r.rating)).catch(() => {});
    }
  }, [t.imdb_id, t.imdb_rating]);

  const loadBuzz = async () => {
    setBuzz({ loading: true });
    try {
      const r = await getBuzz({
        title: t.title,
        year: t.year,
        tmdb_id: t.tmdb_id,
        lang,
        model: model || undefined,
        people: [...t.director.split(", "), ...t.cast].filter(Boolean),
      });
      setBuzz({
        summary: r.summary || (lang === "Turkish" ? "Yorum bulunamadı." : "No opinions found."),
        sources: r.sources?.filter((source) => {
          try {
            const url = new URL(source.href);
            return ["http:", "https:"].includes(url.protocol)
              && !["localhost", "127.0.0.1", "::1"].includes(url.hostname);
          } catch {
            return false;
          }
        }),
      });
    } catch (e) {
      console.error("Review summary request failed", e);
      setBuzz({
        error: lang === "Turkish"
          ? "Yorumlar şu anda yüklenemedi."
          : "Reviews could not be loaded right now.",
      });
    }
  };

  const posterSrc = t.poster ? (t.poster.startsWith("/api/") ? API + t.poster : t.poster) : null;
  const srcs = [posterSrc, ASSETS.images.posters[(t.poster_slot - 1) % 3]].filter((s): s is string => Boolean(s));
  const hours = Math.floor(t.runtime / 60);
  const runtime = t.runtime > 0
    ? lang === "Turkish"
      ? (hours ? `${hours} sa ${t.runtime % 60} dk` : `${t.runtime} dk`)
      : (hours ? `${hours}h ${t.runtime % 60}m` : `${t.runtime}m`)
    : null;
  const pill = "rounded-full border border-gold/50 px-2 py-0.5 font-mono text-[11px] text-gold";
  const link = "rounded-sm border border-gold/40 px-2 py-1 font-mono text-[11px] text-gold hover:bg-gold/10";
  const query = encodeURIComponent(`${t.title} ${t.year} film`);
  const imdbUrl = t.imdb_id
    ? `https://www.imdb.com/title/${t.imdb_id}/`
    : `https://www.imdb.com/find/?q=${encodeURIComponent(`${t.title} ${t.year}`)}`;
  const lbUrl = t.tmdb_id ? `https://letterboxd.com/tmdb/${t.tmdb_id}/` : `https://letterboxd.com/search/${encodeURIComponent(t.title)}/`;

  return (
    <motion.article
      initial={{ opacity: 0, y: 24 }}
      animate={{ opacity: busy ? 0.5 : 1, y: 0 }}
      className="flex flex-col rounded-md border-4 border-gold bg-black/60 p-3 shadow-[0_0_24px_rgba(255,183,3,0.25)]"
    >
      <div className="mb-2 flex justify-between px-1">
        {Array.from({ length: 10 }).map((_, i) => (
          <span key={i} className="h-1.5 w-1.5 rounded-full bg-amber shadow-[0_0_6px_#FFB703]" />
        ))}
      </div>
      <div className="aspect-[2/3] w-full overflow-hidden rounded-sm bg-black/50">
        <SafeImage srcs={srcs} alt={`${t.title} poster`} hint="600x900 (2:3)" className="h-full w-full object-cover" />
      </div>
      <h3 className="mt-3 font-display text-lg font-extrabold leading-tight text-gold">
        {t.title} <span className="font-mono text-sm font-normal text-cream/70">({t.year})</span>
      </h3>
      <div className="mt-2 flex flex-wrap gap-1.5">
        {t.rating > 0 && <span className={pill}>★ {t.rating.toFixed(1)} TMDB</span>}
        {imdb && <span className={pill}>★ {imdb.toFixed(1)} IMDb</span>}
        {runtime && <span className={pill}>{runtime}</span>}
        {t.cert && <span className={pill}>{t.cert}</span>}
        {t.source === "web" && <span className={pill}>🌐 {lang === "Turkish" ? "çevrimiçi" : "web"}</span>}
      </div>
      <p className="mt-1 font-mono text-xs text-cream/60">
        {[t.genres.slice(0, 3).join(" · "), t.countries.slice(0, 2).join(", ")].filter(Boolean).join(" | ")}
      </p>
      {(t.director || t.cast.length > 0) && (
        <p className="font-mono text-xs text-cream/50">
            {t.director && `${lang === "Turkish" ? "Yön." : "Dir."} ${t.director}`}
          {t.director && t.cast.length > 0 && " · "}
          {t.cast.slice(0, 3).join(", ")}
        </p>
      )}
      <div className="mt-3 rounded-sm border-l-4 border-amber bg-amber/10 p-2 text-sm">
        <span className="font-display text-xs tracking-wider text-amber">
          {nowShowing
            ? lang === "Turkish" ? "VİZYONDA: " : "NOW SHOWING: "
            : lang === "Turkish" ? "SENİN İÇİN NEDEN UYGUN: " : "WHY IT FITS YOU: "}
        </span>
        {t.why}
      </div>
      <p className="mt-2 text-xs text-cream/75">{t.synopsis}</p>

      <div className="mt-3 flex flex-wrap gap-1.5">
        <a className={link} href={`https://www.google.com/search?q=${query}`} target="_blank" rel="noreferrer">🔎 Google</a>
        <a className={link} href={imdbUrl} target="_blank" rel="noreferrer">IMDb</a>
        <a className={link} href={lbUrl} target="_blank" rel="noreferrer">Letterboxd</a>
        <button className={link} onClick={loadBuzz} disabled={buzz?.loading}>
          💬 {buzz?.loading
            ? lang === "Turkish" ? "Yorumlar aranıyor…" : "Searching…"
            : lang === "Turkish" ? "İzleyiciler ne diyor?" : "What do people say?"}
        </button>
      </div>
      {t.providers && t.providers.length > 0 && (
        <div className="mt-2 flex flex-wrap items-center gap-1.5">
          <span className="text-[10px] text-cream/55">
            {lang === "Turkish" ? "Platformlar:" : "Platforms:"}
          </span>
          {t.providers.map((provider) => (
            <span key={provider} className="rounded-full border border-gold/50 bg-gold/10 px-2 py-0.5 text-[10px] text-gold">
              {provider}
            </span>
          ))}
        </div>
      )}
      {buzz && !buzz.loading && (
        <div className="mt-2 rounded-sm border border-gold/30 bg-white/5 p-2 text-xs">
          {buzz.error ? (
            <p className="text-amber">{buzz.error}</p>
          ) : (
            <>
              <p>{buzz.summary}</p>
              <ul className="mt-1 space-y-0.5 text-[10px] text-cream/50">
                {buzz.sources?.map((s) => (
                  <li key={s.href}>
                    <a className="underline" href={s.href} target="_blank" rel="noreferrer">{s.title.slice(0, 50)}</a>
                  </li>
                ))}
              </ul>
            </>
          )}
        </div>
      )}

            {!nowShowing && <div className="mt-3 grid grid-cols-2 gap-2">
        <button
          onClick={onWatch}
          disabled={busy}
          className={`rounded-sm border px-2 py-2 font-mono text-sm transition ${
            saved
              ? "border-amber bg-amber text-black"
              : "border-gold/60 text-gold hover:bg-gold/10"
          }`}
        >
          🍿 {saved
            ? lang === "Turkish" ? "Kaydedildi" : "Saved"
            : lang === "Turkish" ? "İzleme listesi" : "Watchlist"}
        </button>

       <button
  onClick={onSwap}
  disabled={busy}
  className="rounded-sm border border-gold/60 px-2 py-2 font-mono text-sm text-gold transition hover:bg-gold/10 disabled:cursor-wait disabled:opacity-60"
>
  {busy ? (
    <span className="flex items-center justify-center gap-2">
      <span className="h-3 w-3 animate-spin rounded-full border-2 border-gold border-t-transparent" />
      {lang === "Turkish" ? "İşleniyor…" : "Processing..."}
    </span>
  ) : (
    lang === "Turkish" ? "🔄 Filmi değiştir" : "🔄 Swap Title"
  )}
</button>
        <button
          onClick={onDislike}
          disabled={busy || disliked}
          aria-pressed={disliked}
          className={`col-span-2 rounded-sm border px-2 py-2 font-mono text-sm transition ${
            disliked
              ? "border-red-500 bg-red-500/20 text-red-300"
              : "border-gold/60 text-gold hover:border-red-400 hover:bg-red-500/10"
          }`}
        >
          👎 {disliked
            ? lang === "Turkish" ? "Beğenilmedi" : "Disliked"
            : lang === "Turkish" ? "Beğenmedim" : "Dislike"}
        </button>
      </div>}

      {nowShowing && (
        <button
          onClick={onWatch}
          disabled={busy}
          className={`mt-3 rounded-sm border px-2 py-2 font-mono text-sm transition ${
            saved ? "border-amber bg-amber text-black" : "border-gold/60 text-gold hover:bg-gold/10"
          }`}
        >
          🍿 {saved
            ? lang === "Turkish" ? "Kaydedildi" : "Saved"
            : lang === "Turkish" ? "İzleme listesi" : "Watchlist"}
        </button>
      )}

      {!nowShowing && <button
        onClick={onSeen}
        disabled={busy}
        className="mt-2 font-mono text-sm text-cream/50 underline hover:text-cream"
      >
        {lang === "Turkish" ? "Bunu zaten izledim" : "I've already seen this"}
      </button>}
    </motion.article>
  );
}