import { motion } from "framer-motion";
import { ASSETS } from "../config/assets";

interface Props {
  open: boolean;
  onEnter: () => void;
  onOpened: () => void;
}

const fabric = {
  backgroundColor: "#6B0F1A",
  backgroundImage: `repeating-linear-gradient(90deg, rgba(0,0,0,.4) 0px, rgba(0,0,0,.05) 26px, rgba(255,255,255,.08) 50px, rgba(0,0,0,.4) 76px), url(${ASSETS.images.curtain}), linear-gradient(180deg, #9B111E, #6B0F1A)`,
  backgroundSize: "auto, 380px, auto",
};

const ease: [number, number, number, number] = [0.65, 0, 0.35, 1];

function Tassel({ side }: { side: "left" | "right" }) {
  const pos = side === "left" ? "right-3" : "left-3";
  return (
    <>
      <div className={`absolute ${pos} top-0 h-[55%] w-1 bg-gold/80`} />
      <div className={`absolute ${side === "left" ? "right-1" : "left-1"} top-[55%] h-16 w-5 rounded-b-full bg-gradient-to-b from-gold to-amber`} />
    </>
  );
}

export default function Curtains({ open, onEnter, onOpened }: Props) {
  return (
    <div className={`fixed inset-0 z-40 overflow-hidden ${open ? "pointer-events-none" : ""}`}>
      <motion.div
        className="absolute inset-y-0 left-0 w-1/2"
        style={fabric}
        animate={{ x: open ? "-101%" : "0%" }}
        transition={{ duration: 1.5, ease }}
      >
        <Tassel side="left" />
      </motion.div>
      <motion.div
        className="absolute inset-y-0 right-0 w-1/2"
        style={fabric}
        animate={{ x: open ? "101%" : "0%" }}
        transition={{ duration: 1.5, ease }}
        onAnimationComplete={() => {
          if (open) onOpened();
        }}
      >
        <Tassel side="right" />
      </motion.div>
      <div className="pointer-events-none absolute inset-x-0 top-0 h-12 bg-gradient-to-b from-black/70 to-transparent" />

      <motion.div
        className="absolute inset-0 z-10 flex flex-col items-center justify-center gap-6 px-4 text-center"
        animate={{ opacity: open ? 0 : 1 }}
        transition={{ duration: 0.5 }}
      >
        <p className="font-display text-xs tracking-[0.5em] text-amber">★ PRESENTING ★</p>
        <h1 className="font-display text-4xl font-extrabold text-gold drop-shadow-[0_0_18px_rgba(212,175,55,0.7)] sm:text-6xl">
          PIGEON BROTHERS
          <br />
          STUDIO
        </h1>
        <button
          onClick={onEnter}
          className="animate-pulse border-2 border-gold bg-black/70 px-8 py-4 font-display text-base tracking-[0.25em] text-gold shadow-[0_0_30px_rgba(212,175,55,0.6)] outline outline-1 outline-offset-4 outline-gold/70 transition hover:bg-gold hover:text-black sm:text-lg"
        >
          OPEN CURTAIN / ENTER THEATER
        </button>
      </motion.div>
    </div>
  );
}