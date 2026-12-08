/**
 * Every image and sound the app uses. Files live in /public/assets/.
 * Missing images show a labelled wireframe box; missing sounds are skipped silently.
 */
export const ASSETS = {
  images: {
    curtain: "/assets/images/curtain-texture.jpg", // seamless velvet tile
    emblem: "/assets/images/pigeon-emblem.jpg", // 1024x1024
    projectionist: "/assets/images/projectionist-avatar.jpg", // 512x512
    posters: [
      "/assets/images/poster-placeholder-1.jpg", // 600x900 fallbacks
      "/assets/images/poster-placeholder-2.jpg",
      "/assets/images/poster-placeholder-3.jpg",
    ],
  },
  audio: {
    curtainOpen: "/assets/audio/curtain-open.mp3",
    projectorHum: "/assets/audio/projector-hum.mp3", // must loop cleanly
    drumroll: "/assets/audio/drumroll.mp3",
    popcorn: "/assets/audio/popcorn-pop.mp3",
    ticketTear: "/assets/audio/ticket-tear.mp3",
    coo: "/assets/audio/pigeon.mp3",
  },
} as const;

export type AudioName = keyof typeof ASSETS.audio;

/** "screen" hides a dark JPEG background on the dark stage. Use "normal" for a transparent PNG. */
export const EMBLEM_BLEND: "screen" | "normal" = "screen";