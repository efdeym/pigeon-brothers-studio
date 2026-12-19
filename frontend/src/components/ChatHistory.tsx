import { useState } from "react";
import { History, ChevronDown, ChevronUp, Search, Pencil, Trash2, RefreshCw } from "lucide-react";
import type { ChatSummary } from "../types";

interface Props {
  chats: ChatSummary[];
  activeId?: string;
  disabled: boolean;
  loading: boolean;
  error: string;
  lang: "English" | "Turkish";
  onOpen: (id: string) => void;
  onRename: (id: string, title: string) => void;
  onDelete: (id: string) => void;
  onRefresh: () => void;
}

function turkishTitle(title: string): string {
  const clean = title.trim().replace(/^[🎬🤷🔮🎲]\s*/u, "");
  if (clean === "New chat") return "Yeni sohbet";
  if (/^vibe test complete\b/i.test(clean)) return "Vibe testi";
  const starring = clean.match(/^(?:recommend|suggest|find)\s+(?:me\s+)?a\s+(?:movie|film)\s+starring\s+(.+?)(?:,|$)/i);
  if (starring) return `${starring[1].trim()} filmleri`;
  if (/^(?:recommend|suggest|find|show me|i want|looking for|what movie|what film|tell me|chat with me)\b/i.test(clean)) {
    return "Film önerisi";
  }
  if (/^i don't know what to watch/i.test(clean)) return "Film seçimi";
  return clean.length > 55 ? `${clean.slice(0, 52).trimEnd()}…` : clean;
}

export default function ChatHistory({ chats, activeId, disabled, loading, error, lang, onOpen, onRename, onDelete, onRefresh }: Props) {
  const [expanded, setExpanded] = useState(true);
  const [search, setSearch] = useState("");
  const [dialog, setDialog] = useState<{ kind: "delete" | "rename"; id: string; title: string } | null>(null);
  const [renameTitle, setRenameTitle] = useState("");
  const tr = (en: string, tur: string) => lang === "Turkish" ? tur : en;
  const locale = lang === "Turkish" ? "tr-TR" : "en-US";
  const visible = [...chats]
    .sort((a, b) => b.updated_at - a.updated_at)
    .filter((c) => turkishTitle(c.title).toLocaleLowerCase(locale).includes(search.trim().toLocaleLowerCase(locale)));
  const locked = disabled || loading;
  return (
    <section className="min-w-0 rounded-md border border-gold/50 bg-[#1b1214] p-3 text-cream">
      <button type="button" aria-expanded={expanded} onClick={() => setExpanded(v => !v)} className="flex w-full items-center gap-2 text-left font-display text-sm font-bold text-gold">
        <History size={18} /><span className="flex-1">{tr("CHAT HISTORY", "SOHBET GEÇMİŞİ")}</span>{expanded ? <ChevronUp size={16}/> : <ChevronDown size={16}/>}
      </button>
      {expanded && <div className="mt-3 space-y-3">
        <div className="flex items-center gap-2 rounded border border-gold/40 bg-black/30 px-2 py-2">
          <Search size={16} className="shrink-0 text-gold"/>
          <input aria-label={tr("Search chats", "Sohbet ara")} value={search} onChange={e => setSearch(e.target.value)} placeholder={tr("Search chats...", "Sohbet ara...")} className="min-w-0 flex-1 bg-transparent text-sm outline-none placeholder:text-cream/50"/>
        </div>
        {error && <p role="alert" className="break-words text-sm text-red-300">{error}</p>}
        <div className="flex items-center justify-between gap-2 text-sm text-cream/70">
          <span>{loading ? tr("Loading...", "Yükleniyor...") : `${visible.length} ${tr("chats", "sohbet")}`}</span>
          <button type="button" disabled={loading} onClick={onRefresh} aria-label={tr("Refresh history", "Geçmişi yenile")} className="rounded p-2 text-gold hover:bg-gold/10 disabled:opacity-40"><RefreshCw size={16}/></button>
        </div>
        {!loading && !visible.length && <p className="text-sm text-cream/70">{search.trim() ? tr("No matching chats.", "Eşleşen sohbet yok.") : tr("No saved chats yet.", "Henüz kayıtlı sohbet yok.")}</p>}
        <div className="max-h-80 space-y-2 overflow-y-auto">
          {visible.map(c => <div key={c.id} className={`rounded border p-2 ${activeId === c.id ? "border-gold bg-gold/15" : "border-gold/20 bg-black/20"}`}>
            <button type="button" disabled={locked} aria-current={activeId === c.id ? "true" : undefined} onClick={() => onOpen(c.id)} className="block w-full text-left disabled:opacity-50">
              <span className="block break-words text-sm font-medium">{turkishTitle(c.title)}</span>
              <span className="block text-sm text-cream/60">{new Date(c.updated_at * 1000).toLocaleString(locale, { dateStyle: "short", timeStyle: "short" })}</span>
            </button>
            <div className="mt-1 flex justify-end gap-1">
              <button type="button" disabled={locked} aria-label={tr("Rename chat", "Sohbeti yeniden adlandır")} className="rounded p-2 text-gold hover:bg-gold/10 disabled:opacity-40" onClick={() => {
                setRenameTitle(turkishTitle(c.title));
                setDialog({ kind: "rename", id: c.id, title: turkishTitle(c.title) });
              }}><Pencil size={16}/></button>
              <button type="button" disabled={locked} aria-label={tr("Delete chat", "Sohbeti sil")} className="rounded p-2 text-red-300 hover:bg-red-900/30 disabled:opacity-40" onClick={() => {
                setDialog({ kind: "delete", id: c.id, title: turkishTitle(c.title) });
              }}><Trash2 size={16}/></button>
            </div>
          </div>)}
        </div>
      </div>}
      {dialog && (
        <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/75 p-4" onClick={() => setDialog(null)}>
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="chat-dialog-title"
            onClick={(event) => event.stopPropagation()}
            className="w-full max-w-md rounded-sm border-2 border-gold bg-cinema p-5 text-cream shadow-[0_0_40px_rgba(212,175,55,0.2)]"
          >
            <h2 id="chat-dialog-title" className="font-display text-lg text-gold">
              {dialog.kind === "delete"
                ? tr("Delete this chat?", "Bu sohbet silinsin mi?")
                : tr("Rename chat", "Sohbet başlığını düzenle")}
            </h2>
            {dialog.kind === "delete" ? (
              <p className="mt-2 break-words text-sm text-cream/75">{dialog.title}</p>
            ) : (
              <input
                autoFocus
                value={renameTitle}
                onChange={(event) => setRenameTitle(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter") {
                    if (renameTitle.trim() && renameTitle.trim() !== dialog.title) onRename(dialog.id, renameTitle.trim());
                    setDialog(null);
                  }
                  if (event.key === "Escape") setDialog(null);
                }}
                className="mt-3 w-full rounded-sm border border-gold/60 bg-[#292929] px-3 py-2 text-cream focus:border-amber focus:outline-none"
              />
            )}
            <div className="mt-5 flex justify-end gap-2">
              <button onClick={() => setDialog(null)} className="rounded-sm border border-gold/60 px-4 py-2 text-sm text-gold hover:bg-gold/10">
                {tr("Cancel", "Vazgeç")}
              </button>
              <button
                onClick={() => {
                  if (dialog.kind === "delete") onDelete(dialog.id);
                  else if (renameTitle.trim() && renameTitle.trim() !== dialog.title) onRename(dialog.id, renameTitle.trim());
                  setDialog(null);
                }}
                className={`rounded-sm px-4 py-2 text-sm font-bold ${dialog.kind === "delete" ? "bg-red-700 text-white hover:bg-red-600" : "bg-gold text-black hover:bg-amber"}`}
              >
                {dialog.kind === "delete"
                  ? tr("Delete", "Sil")
                  : tr("Save", "Kaydet")}
              </button>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
