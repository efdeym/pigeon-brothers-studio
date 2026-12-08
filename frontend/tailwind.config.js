/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        cinema: "#0D090A",
        velvet: "#6B0F1A",
        velvet2: "#9B111E",
        cream: "#F5EFE6",
        gold: "#D4AF37",
        amber: "#FFB703",
      },
      fontFamily: {
        display: ["Cinzel", "serif"],
        mono: ['"Courier Prime"', "monospace"],
        sans: ['"Plus Jakarta Sans"', "sans-serif"],
      },
    },
  },
  plugins: [],
};