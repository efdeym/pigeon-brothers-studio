import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import { ASSETS } from "../config/assets";
import type { AudioName } from "../config/assets";

export interface AudioSettings {
  sfxMuted: boolean;
  ambientMuted: boolean;
  sfxVol: number; // 0..1
  ambientVol: number; // 0..1
}

const KEY = "pbs-audio-v1";
const DEFAULTS: AudioSettings = { sfxMuted: false, ambientMuted: false, sfxVol: 0.8, ambientVol: 0.3 };

function load(): AudioSettings {
  try {
    const raw = localStorage.getItem(KEY);
    return raw ? { ...DEFAULTS, ...JSON.parse(raw) } : DEFAULTS;
  } catch {
    return DEFAULTS;
  }
}

interface AudioApi {
  settings: AudioSettings;
  update: (patch: Partial<AudioSettings>) => void;
    play: (name: AudioName, maxMs?: number) => void;
  loop: (name: AudioName, on: boolean) => void;
  setHum: (on: boolean) => void;
}

const Ctx = createContext<AudioApi | null>(null);

export function CinemaAudioProvider({ children }: { children: ReactNode }) {
  const [s, setS] = useState<AudioSettings>(load);
  const sRef = useRef(s);
  const humWanted = useRef(false);
  const loops = useRef<Set<AudioName>>(new Set());
  const cache = useRef<Partial<Record<AudioName, HTMLAudioElement>>>({});
  const stopTimers = useRef<Partial<Record<AudioName, number>>>({});

  const get = useCallback((name: AudioName) => {
    let el = cache.current[name];
    if (!el) {
      el = new Audio(ASSETS.audio[name]);
      cache.current[name] = el;
    }
    return el;
  }, []);

  const apply = useCallback(() => {
    const cur = sRef.current;
    const hum = get("projectorHum");
    hum.loop = true;
    hum.volume = cur.ambientVol;
    if (humWanted.current && !cur.ambientMuted) hum.play().catch(() => {});
    else hum.pause();
    (Object.keys(ASSETS.audio) as AudioName[]).forEach((name) => {
      if (name === "projectorHum") return;
      const el = cache.current[name];
      if (!el) return;
      el.volume = cur.sfxVol;
      if (cur.sfxMuted) el.pause();
      else if (loops.current.has(name)) el.play().catch(() => {});
    });
  }, [get]);

  useEffect(() => {
    sRef.current = s;
    try {
      localStorage.setItem(KEY, JSON.stringify(s));
    } catch {
      /* private mode: ignore */
    }
    apply();
  }, [s, apply]);

    const play = useCallback(
    (name: AudioName, maxMs?: number) => {
      if (sRef.current.sfxMuted) return;
      const el = get(name);
      el.loop = false;
      el.volume = sRef.current.sfxVol;
      el.currentTime = 0;
      el.play().catch(() => {});
      window.clearTimeout(stopTimers.current[name]);
      if (maxMs) {
        stopTimers.current[name] = window.setTimeout(() => {
          el.pause();
          el.currentTime = 0;
        }, maxMs);
      }
    },
    [get],
  );
  
  const loop = useCallback(
    (name: AudioName, on: boolean) => {
      const el = get(name);
      if (on) {
        loops.current.add(name);
        el.loop = true;
        el.volume = sRef.current.sfxVol;
        if (!sRef.current.sfxMuted) {
          el.currentTime = 0;
          el.play().catch(() => {});
        }
      } else {
        loops.current.delete(name);
        el.loop = false;
        el.pause();
        el.currentTime = 0;
      }
    },
    [get],
  );

  const setHum = useCallback(
    (on: boolean) => {
      humWanted.current = on;
      apply();
    },
    [apply],
  );

  const update = useCallback((patch: Partial<AudioSettings>) => setS((p) => ({ ...p, ...patch })), []);

  const api = useMemo<AudioApi>(
    () => ({ settings: s, update, play, loop, setHum }),
    [s, update, play, loop, setHum],
  );
  return <Ctx.Provider value={api}>{children}</Ctx.Provider>;
}

export function useCinemaAudio(): AudioApi {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error("useCinemaAudio must be used inside CinemaAudioProvider");
  return ctx;
}