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

export default function ChatHistory({ chats, activeId, disabled, loading, error, lang, onOpen, onRename, onDelete, onRefresh }: Props) {
  const [expanded, setExpanded] = useState(true);
  const [search, setSearch] = useState("");
  const tr = (en: string, tur: string) => lang === "Turkish" ? tur : en;
  const locale = lang === "Turkish" ? "tr-TR" : "en-US";
  const visible = [...chats].sort((a, b) => b.updated_at - a.updated_at).filter(c => c.title.toLocaleLowerCase(locale).includes(search.trim().toLocaleLowerCase(locale)));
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
              <span className="block break-words text-sm font-medium">{c.title}</span>
              <span className="block text-sm text-cream/60">{new Date(c.updated_at * 1000).toLocaleString(locale, { dateStyle: "short", timeStyle: "short" })}</span>
            </button>
            <div className="mt-1 flex justify-end gap-1">
              <button type="button" disabled={locked} aria-label={tr("Rename chat", "Sohbeti yeniden adlandır")} className="rounded p-2 text-gold hover:bg-gold/10 disabled:opacity-40" onClick={() => {
                const title = window.prompt(tr("Chat title", "Sohbet başlığı"), c.title)?.trim();
                if (title && title !== c.title) onRename(c.id, title);
              }}><Pencil size={16}/></button>
              <button type="button" disabled={locked} aria-label={tr("Delete chat", "Sohbeti sil")} className="rounded p-2 text-red-300 hover:bg-red-900/30 disabled:opacity-40" onClick={() => {
                if (window.confirm(tr(`Delete “${c.title}”?`, `“${c.title}” silinsin mi?`))) onDelete(c.id);
              }}><Trash2 size={16}/></button>
            </div>
          </div>)}
        </div>
      </div>}
    </section>
  );
}
