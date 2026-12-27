/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["Inter", "'Noto Sans Bengali'", "system-ui", "sans-serif"],
        display: ["'Space Grotesk'", "'Noto Sans Bengali'", "Inter", "sans-serif"],
      },
      colors: {
        obsidian: "#040812",
        cyanGlow: "#22d3ee",
        emeraldPulse: "#10b981",
      },
    },
  },
  plugins: [],
};
