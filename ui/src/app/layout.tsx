import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Ethiroli (எதிரொலி) — Sovereign Local Voice Studio",
  description:
    "100% local voice-cloning, speech-synthesis, audiobook narration, and video dubbing studio.",
  icons: {
    icon: "/brand/favicon.svg",
  },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className="dark">
      <body className="ethiroli-aurora min-h-screen text-slate-100 antialiased selection:bg-rose-500/30 selection:text-white">
        {children}
      </body>
    </html>
  );
}
