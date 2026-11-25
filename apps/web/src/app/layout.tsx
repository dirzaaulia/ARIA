import type { Metadata } from "next";
import type { ReactNode } from "react";
import "./globals.css";
import { Providers } from "@/shared/ui/providers";

export const metadata: Metadata = {
  title: "A.R.I.A. — Multi-Agent Control Plane",
  description: "Local-first AI engineering control plane ($0 Clean Architecture)",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" className="dark">
      <body className="min-h-screen antialiased selection:bg-zinc-700 selection:text-white">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
