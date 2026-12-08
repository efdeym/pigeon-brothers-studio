import { motion } from "framer-motion";
import { ASSETS, EMBLEM_BLEND } from "../config/assets";
import SafeImage from "./SafeImage";

export default function EmblemReveal() {
  return (
    <motion.div
      className="absolute inset-0 z-30 flex flex-col items-center justify-center bg-black"
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
    >
      <div
        className="absolute inset-0"
        style={{ background: "radial-gradient(circle at 50% 42%, rgba(255,183,3,0.38), transparent 55%)" }}
      />
      <motion.div
        className="relative"
        initial={{ scale: 0.4, opacity: 0 }}
        animate={{ scale: 1, opacity: 1 }}
        transition={{ duration: 2, ease: "easeOut" }}
      >
        <SafeImage
          srcs={[ASSETS.images.emblem]}
          alt="Pigeon Brothers Studio emblem"
          hint="1024x1024"
          className="h-64 w-64 object-contain"
          style={{ mixBlendMode: EMBLEM_BLEND }}
        />
      </motion.div>
      <svg viewBox="0 0 400 130" className="relative -mt-4 w-[340px] sm:w-[420px]">
        <defs>
          <path id="ribbon-arc" d="M 20 30 Q 200 120 380 30" fill="none" />
        </defs>
        <path
          d="M 10 10 Q 200 100 390 10 L 390 45 Q 200 135 10 45 Z"
          fill="#6B0F1A"
          stroke="#D4AF37"
          strokeWidth="2"
        />
        <text fill="#D4AF37" fontSize="17" letterSpacing="3" textAnchor="middle" fontFamily="Cinzel, serif">
          <textPath href="#ribbon-arc" startOffset="50%">
            ARS GRATIA POPCORNUM
          </textPath>
        </text>
      </svg>
      <motion.p
        className="relative mt-2 font-display text-sm tracking-[0.35em] text-gold"
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        transition={{ delay: 1.2, duration: 0.8 }}
      >
        PIGEON BROTHERS STUDIO
      </motion.p>
    </motion.div>
  );
}
