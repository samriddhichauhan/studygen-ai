/** @type {import('tailwindcss').Config} */
const token = (name) => `rgb(var(--c-${name}) / <alpha-value>)`;

export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  darkMode: "class",
  theme: {
    extend: {
      colors: {
        bg: token("bg"),
        surface: token("surface"),
        sunken: token("sunken"),
        line: token("line"),
        ink: token("ink"),
        muted: token("muted"),
        subtle: token("subtle"),
        accent: token("accent"),
        "accent-ink": token("accent-ink"),
        "accent-soft": token("accent-soft"),
        sky: token("sky"),
        success: token("success"),
        danger: token("danger"),
        warn: token("warn"),
      },
      fontFamily: {
        sans: [
          "Inter",
          "Segoe UI Variable Text",
          "Segoe UI",
          "ui-sans-serif",
          "system-ui",
          "-apple-system",
          "sans-serif",
        ],
        display: [
          "Inter Display",
          "Inter",
          "Segoe UI Variable Display",
          "Segoe UI",
          "ui-sans-serif",
          "system-ui",
          "sans-serif",
        ],
        mono: ["ui-monospace", "Cascadia Code", "SFMono-Regular", "Menlo", "monospace"],
      },
      borderRadius: {
        xl: "0.875rem",
        "2xl": "1.125rem",
      },
      boxShadow: {
        soft: "0 1px 2px rgb(var(--c-shadow) / 0.06), 0 4px 16px -4px rgb(var(--c-shadow) / 0.08)",
        lift: "0 2px 4px rgb(var(--c-shadow) / 0.06), 0 16px 40px -12px rgb(var(--c-shadow) / 0.18)",
        glow: "0 8px 24px -8px rgb(var(--c-accent) / 0.55)",
      },
      keyframes: {
        "fade-up": {
          from: { opacity: "0", transform: "translateY(6px)" },
          to: { opacity: "1", transform: "none" },
        },
        "fade-in": { from: { opacity: "0" }, to: { opacity: "1" } },
        shimmer: { from: { backgroundPosition: "200% 0" }, to: { backgroundPosition: "-200% 0" } },
        "dot-bounce": {
          "0%, 80%, 100%": { transform: "translateY(0)", opacity: "0.4" },
          "40%": { transform: "translateY(-4px)", opacity: "1" },
        },
        "slide-in-left": { from: { transform: "translateX(-100%)" }, to: { transform: "none" } },
        "toast-in": {
          from: { opacity: "0", transform: "translateY(8px) scale(0.98)" },
          to: { opacity: "1", transform: "none" },
        },
        progress: { from: { transform: "translateX(-100%)" }, to: { transform: "translateX(250%)" } },
      },
      animation: {
        "fade-up": "fade-up 280ms cubic-bezier(0.2, 0.8, 0.2, 1) both",
        "fade-in": "fade-in 200ms ease-out both",
        shimmer: "shimmer 1.6s linear infinite",
        "dot-bounce": "dot-bounce 1.2s ease-in-out infinite",
        "slide-in-left": "slide-in-left 220ms cubic-bezier(0.2, 0.8, 0.2, 1) both",
        "toast-in": "toast-in 220ms cubic-bezier(0.2, 0.8, 0.2, 1) both",
        progress: "progress 1.4s ease-in-out infinite",
      },
    },
  },
  plugins: [],
};
