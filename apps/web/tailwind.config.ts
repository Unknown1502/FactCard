import type { Config } from "tailwindcss";

// Palette: cool "archive paper" ground, blue-black ink, one action colour (ultramarine).
// Epistemic labels use colour AND shape (see components/Marker.tsx), never colour alone.
const config: Config = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        paper: "#EBEFF3", surface: "#FFFFFF", ink: "#14202C", slate: "#56626F", rule: "#D3DAE2", wash: "#F5F7F9",
        action: { DEFAULT: "#2338C4", dark: "#182A99", soft: "#E6E9FA" },
        stated: "#0E6B5C", infer: "#9A5B00", conflict: "#B3203F", unknown: "#5E6B79", stale: "#6B4FA0",
      },
      fontFamily: { sans: ['"Schibsted Grotesk Variable"', "ui-sans-serif", "system-ui", "sans-serif"], mono: ["ui-monospace", "SFMono-Regular", "Menlo", "monospace"] },
      boxShadow: { lift: "0 1px 0 rgba(20,32,44,.04), 0 8px 24px -12px rgba(20,32,44,.25)" },
    },
  },
  plugins: [],
};
export default config;
