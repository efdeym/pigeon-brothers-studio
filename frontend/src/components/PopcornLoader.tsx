import { useEffect, useState } from "react";
import { motion } from "framer-motion";

const LINES = [
  "Reading your mood…",
  "Rummaging through the film vault…",
  "Consulting the projectionist…",
  "Buttering the popcorn…",
];

export default function PopcornLoader() {
  const [line, setLine] = useState(0);
  const [kernels] = useState(() =>
    Array.from({ length: 16 }, (_, id) => ({
      id,
      x: (Math.random() - 0.5) * 110,
      rise: 50 + Math.random() * 60,
      delay: Math.random() * 1.6,
      size: 10 + Math.random() * 10,
    })),
  );

  useEffect(() => {
    const t = setInterval(() => setLine((l) => (l + 1) % LINES.length), 2200);
    return () => clearInterval(t);
  }, []);

  return (
    <motion.div
      className="absolute inset-0 z-30 flex flex-col items-center justify-center gap-6 bg-black/90"
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
    >
      <div className="relative h-56 w-48">
        <motion.div
          className="absolute bottom-20 left-1/2 w-40 -translate-x-1/2 overflow-hidden rounded-t-[40px]"
          initial={{ height: 0 }}
          animate={{ height: 90 }}
          transition={{ duration: 3, ease: "easeOut" }}
          style={{
            background:
              "radial-gradient(circle at 20% 30%, #fff7d6 0 14px, transparent 15px), radial-gradient(circle at 60% 20%, #fff0b3 0 16px, transparent 17px), radial-gradient(circle at 80% 50%, #fff7d6 0 14px, transparent 15px), radial-gradient(circle at 40% 60%, #ffe9a0 0 15px, transparent 16px), #FFD77A",
          }}
        />
        {kernels.map((k) => (
          <motion.div
            key={k.id}
            className="absolute bottom-28 left-1/2 rounded-full bg-[#FFF3C4]"
            style={{ width: k.size, height: k.size }}
            animate={{ y: [0, -k.rise], x: [0, k.x], opacity: [0, 1, 0], rotate: [0, 180] }}
            transition={{ duration: 1.2, repeat: Infinity, delay: k.delay, ease: "easeOut" }}
          />
        ))}
        <div
          className="absolute bottom-0 left-1/2 h-24 w-36 -translate-x-1/2"
          style={{
            clipPath: "polygon(0 0, 100% 0, 88% 100%, 12% 100%)",
            background: "repeating-linear-gradient(90deg, #9B111E 0 18px, #F5EFE6 18px 36px)",
          }}
        />
      </div>
      <p className="font-display text-sm tracking-[0.3em] text-gold">{LINES[line]}</p>
    </motion.div>
  );
}