import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource/cinzel/600.css";
import "@fontsource/cinzel/800.css";
import "@fontsource/courier-prime/400.css";
import "@fontsource/courier-prime/700.css";
import "@fontsource/plus-jakarta-sans/400.css";
import "@fontsource/plus-jakarta-sans/500.css";
import "@fontsource/plus-jakarta-sans/700.css";
import "./index.css";
import App from "./App";
import { CinemaAudioProvider } from "./hooks/useCinemaAudio";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <CinemaAudioProvider>
      <App />
    </CinemaAudioProvider>
  </StrictMode>,
);