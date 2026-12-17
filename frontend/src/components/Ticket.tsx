import { useState } from "react";
import { motion } from "framer-motion";
import { Share2 } from "lucide-react";
import type { Ticket as TicketData } from "../types";

type Lang = "English" | "Turkish";

const ARCHETYPE_TR: Record<string, string> = {
  "The Open-Minded Guest": "Açık Fikirli Konuk",
  "The Seasoned Cinephile": "Deneyimli Sinefil",
  "The Hopeless Romantic": "Umutsuz Romantik",
  "The Restless Explorer": "Huzursuz Kaşif",
  "The Gleeful Night Owl": "Neşeli Gece Kuşu",
  "The Tender Heart": "Hassas Kalp",
  "The Edge-of-Seat Sleuth": "Koltuk Kenarı Dedektifi",
  "The Puzzle Hunter": "Bulmaca Avcısı",
  "The Cozy Dreamer": "Huzurlu Hayalperest",
  "The Neon Mastermind": "Neon Dehası",
  "The Melancholic Detective": "Melankolik Dedektif",
  "The Deadpan Night Owl": "Duygusuz Gece Kuşu",
  "The Midnight Wildcard": "Gece Yarısı Sürprizi",
  "The Armchair Sleuth": "Koltuk Dedektifi",
  "The Fireside Elegist": "Şömine Başı Şairi",
  "The Cozy Trickster": "Huzurlu Düzenbaz",
  "The Mischievous Archivist": "Muzip Arşivci",
  "The Window-Seat Strategist": "Cam Kenarı Stratejisti",
  "The Wandering Poet": "Gezgin Şair",
  "The Carefree Passenger": "Tasasız Yolcu",
  "The Runaway Express": "Kaçak Ekspres",
  "The Charming Schemer": "Büyüleyici Entrikacı",
  "The Laughing Heartbreaker": "Gülen Kalp Kırıcı",
  "The Life of the Premiere": "Gecenin Yıldızı",
  "The Glorious Mess": "Muhteşem Kaos",
};

const ZODIAC_TR: Record<string, string> = {
  Aries: "Koç", Taurus: "Boğa", Gemini: "İkizler", Cancer: "Yengeç",
  Leo: "Aslan", Virgo: "Başak", Libra: "Terazi", Scorpio: "Akrep",
  Sagittarius: "Yay", Capricorn: "Oğlak", Aquarius: "Kova", Pisces: "Balık",
};

function displayArchetype(archetype: string, lang: Lang): string {
  if (lang !== "Turkish") return archetype;
  if (ARCHETYPE_TR[archetype]) return ARCHETYPE_TR[archetype];
  const sign = archetype.match(/^The (.+) Stargazer$/)?.[1];
  return sign && ZODIAC_TR[sign]
    ? `${ZODIAC_TR[sign]} Yıldız Gözlemcisi`
    : archetype;
}

async function ticketBlob(t: TicketData, archetype: string, lang: Lang): Promise<Blob | null> {
  const tr = lang === "Turkish";
  const displayName = displayArchetype(archetype, lang);
  await document.fonts.ready;
  const c = document.createElement("canvas");
  c.width = 1000;
  c.height = 380;
  const g = c.getContext("2d");
  if (!g) return null;
  g.fillStyle = "#F5EFE6";
  g.fillRect(0, 0, 1000, 380);
  g.strokeStyle = "#6B0F1A";
  g.lineWidth = 6;
  g.strokeRect(14, 14, 972, 352);
  g.setLineDash([10, 8]);
  g.beginPath();
  g.moveTo(790, 14);
  g.lineTo(790, 366);
  g.stroke();
  g.setLineDash([]);
  g.fillStyle = "#6B0F1A";
  g.font = "800 38px Cinzel, serif";
  g.fillText("PIGEON BROTHERS STUDIO", 44, 80);
  g.fillStyle = "#2b2118";
  g.font = "700 22px 'Courier Prime', monospace";
  g.fillText(tr ? "GALA GECESİ · TEK KİŞİLİK" : "PREMIERE NIGHT · ADMIT ONE", 44, 120);
  g.fillStyle = "#6B0F1A";
  g.font = "800 30px Cinzel, serif";
  g.fillText(displayName.toUpperCase(), 44, 200);
  g.fillStyle = "#2b2118";
  g.font = "400 26px 'Courier Prime', monospace";
  g.fillText(`${tr ? "TARİH" : "DATE"}: ${t.date}`, 44, 270);
  g.fillText(t.seat, 44, 312);
  g.save();
  g.translate(890, 190);
  g.rotate(-Math.PI / 2);
  g.font = "700 28px 'Courier Prime', monospace";
  g.textAlign = "center";
  g.fillText(tr ? "TEK KİŞİLİK" : "ADMIT ONE", 0, 0);
  g.restore();
  return new Promise((res) => c.toBlob(res, "image/png"));
}

export default function Ticket({ ticket, archetype, lang }: { ticket: TicketData; archetype: string; lang: Lang }) {
  const [busy, setBusy] = useState(false);
  const tr = lang === "Turkish";
  const displayName = displayArchetype(archetype, lang);

  const share = async () => {
    setBusy(true);
    try {
      const blob = await ticketBlob(ticket, archetype, lang);
      if (!blob) return;
      const file = new File([blob], "pigeon-ticket.png", { type: "image/png" });
      if (navigator.canShare?.({ files: [file] })) {
        try {
          await navigator.share({
            files: [file],
            title: tr ? "Pigeon Brothers Studio biletim" : "My Pigeon Brothers Studio ticket",
          });
          return;
        } catch {
          /* cancelled: fall back to download */
        }
      }
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "pigeon-ticket.png";
      a.click();
      URL.revokeObjectURL(url);
    } finally {
      setBusy(false);
    }
  };

  return (
    <motion.div
      initial={{ y: -40, rotate: -4, opacity: 0 }}
      animate={{ y: 0, rotate: -1.5, opacity: 1 }}
      transition={{ type: "spring", stiffness: 120, damping: 12 }}
      className="relative mx-auto flex max-w-xl bg-cream text-[#2b2118] shadow-xl"
    >
      <span className="absolute -left-3 top-1/2 h-6 w-6 -translate-y-1/2 rounded-full bg-[#140d0f]" />
      <span className="absolute -right-3 top-1/2 h-6 w-6 -translate-y-1/2 rounded-full bg-[#140d0f]" />
      <div className="relative flex-1 border-4 border-double border-velvet p-4">
        <p className="font-display text-xs tracking-[0.35em] text-velvet">PIGEON BROTHERS STUDIO</p>
        <p className="mt-1 font-mono text-[11px] text-black/60">
          {tr ? "BU AKŞAMIN SEYİRCİSİ" : "PRESENTS TONIGHT'S VIEWER"}
        </p>
        <h3 className="mt-2 font-display text-xl font-extrabold leading-tight text-velvet">
          {displayName.toUpperCase()}
        </h3>
        <div className="mt-3 flex flex-wrap gap-x-6 font-mono text-xs">
          <span>{tr ? "TARİH" : "DATE"}: {ticket.date}</span>
          <span>{ticket.seat}</span>
        </div>
        <span className="absolute bottom-3 right-3 rotate-[-12deg] border-2 border-velvet2 px-2 py-0.5 font-mono text-[10px] font-bold tracking-widest text-velvet2 opacity-80">
          {tr ? "İLK GÖSTERİM" : "PREMIERE NIGHT"}
        </span>
      </div>
      <div className="flex w-28 flex-col items-center justify-center gap-2 border-l-2 border-dashed border-velvet/60 p-2">
        <span className="font-mono text-[10px] tracking-widest">
          {tr ? "TEK KİŞİLİK" : "ADMIT ONE"}
        </span>
        <button
          onClick={share}
          disabled={busy}
          className="flex items-center gap-1 rounded-sm bg-velvet px-2 py-1 font-mono text-[10px] text-cream transition hover:bg-velvet2 disabled:opacity-50"
        >
          <Share2 size={12} /> {busy ? (tr ? "KAYDEDİLİYOR…" : "SAVING…") : tr ? "PAYLAŞ / KAYDET" : "SHARE / SAVE"}
        </button>
      </div>
    </motion.div>
  );
}