import { useState } from "react";
import { X } from "lucide-react";
import { aiCheck } from "../api";
import type { AiCheck } from "../types";

interface Props {
  open: boolean;
  onClose: () => void;
  models: string[];
  model: string; // "" = automatic
  setModel: (m: string) => void;
  activeModel: string | null;
}

const ICON = { ok: "✅", bad: "❌", info: "ℹ️" } as const;

export default function AIPanel({ open, onClose, models, model, setModel, activeModel }: Props) {
  const [result, setResult] = useState<AiCheck | null>(null);
  const [testing, setTesting] = useState(false);
  const [err, setErr] = useState("");

  const test = async () => {
    setTesting(true);
    setErr("");
    setResult(null);
    try {
      setResult(await aiCheck(model || undefined));
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setTesting(false);
    }
  };

  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4" onClick={onClose}>
      <div onClick={(e) => e.stopPropagation()} className="max-h-[90vh] w-full max-w-lg space-y-3 overflow-y-auto rounded-sm border-2 border-gold bg-cinema p-4 text-base">
        <div className="flex items-center justify-between">
          <h2 className="font-display text-xl text-gold">🤖 AI and system check</h2>
          <button onClick={onClose} aria-label="Close"><X size={18} className="text-gold" /></button>
        </div>
        <label className="block text-sm text-cream/70">
          Model (runs locally through Ollama)
          <select value={model} onChange={(e) => setModel(e.target.value)} className="mt-1 w-full rounded-sm border border-gold/40 bg-black px-2 py-2 text-gold">
            <option value="">Automatic{activeModel ? ` (${activeModel})` : ""}</option>
            {models.map((m) => <option key={m} value={m}>{m}</option>)}
          </select>
        </label>
        <button onClick={test} disabled={testing} className="rounded-sm bg-gold px-4 py-2 font-display text-sm font-bold tracking-wider text-black hover:bg-amber disabled:opacity-50">
          {testing ? "CHECKING…" : "RUN SYSTEM CHECK"}
        </button>
        {err && <p className="text-amber">{err}</p>}
        {result && (
          <ul className="space-y-1.5 text-sm">
            {result.checks.map((c, i) => (
              <li key={i} className={c.status === "bad" ? "text-amber" : c.status === "ok" ? "text-green-400" : "text-cream/70"}>
                {ICON[c.status]} {c.text}
              </li>
            ))}
          </ul>
        )}
        <p className="text-xs text-cream/50">
          Bigger models write better Turkish but answer slower. Install more with `ollama pull &lt;name&gt;`.
        </p>
      </div>
    </div>
  );
}