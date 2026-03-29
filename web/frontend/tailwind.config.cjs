/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ["./index.html", "./src/**/*.{svelte,js,ts}"],
  theme: {
    extend: {
      colors: {
        bg:       "#0a0a12",
        surface:  "#12121e",
        border:   "#1e1e30",
        accent:   "#7c3aed",
        accent2:  "#06b6d4",
        dim:      "#94a3b8",
      },
      fontFamily: {
        mono: ["'JetBrains Mono'", "Consolas", "monospace"],
      },
    },
  },
  plugins: [],
};
