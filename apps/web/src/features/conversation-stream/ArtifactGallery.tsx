"use client";

import { Download, Image as ImageIcon, X } from "lucide-react";
import { useEffect, useState } from "react";
import { getApiToken, isLocalDirectMode, resolveApiUrl } from "@/shared/api/client";

export interface ArtifactItem {
  filename: string;
  kind: string;
  tool?: string;
}

export function ArtifactGallery({
  conversationId,
  artifacts,
}: {
  conversationId: string | null | undefined;
  artifacts: ArtifactItem[];
}) {
  const [zoomed, setZoomed] = useState<ArtifactItem | null>(null);

  useEffect(() => {
    if (!zoomed) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setZoomed(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [zoomed]);

  if (!conversationId || artifacts.length === 0) return null;

  const urlFor = (filename: string) => {
    const base = resolveApiUrl(
      `/api/conversations/${encodeURIComponent(conversationId)}/artifacts/${encodeURIComponent(filename)}`
    );
    const tok = getApiToken();
    return isLocalDirectMode() && tok ? `${base}?token=${encodeURIComponent(tok)}` : base;
  };

  return (
    <div className="mt-2 pt-2 border-t border-zinc-800/70 space-y-1.5">
      <div className="text-[10px] font-mono text-zinc-400 flex items-center gap-1">
        <ImageIcon className="w-3 h-3 text-emerald-400" />
        <span>Rendered Previews &amp; Device Captures ({artifacts.length})</span>
      </div>
      <div className="flex flex-wrap gap-2">
        {artifacts.map((a) =>
          a.filename.toLowerCase().endsWith(".apk") ? (
            <a
              key={a.filename}
              href={urlFor(a.filename)}
              download={a.filename}
              className="rounded-lg border border-emerald-800/70 bg-emerald-950/30 hover:border-emerald-500 px-3 py-2 text-[11px] font-mono text-emerald-300 inline-flex items-center gap-1.5"
            >
              <Download className="w-3.5 h-3.5" />
              <span>Install APK · {a.filename}</span>
            </a>
          ) : (
            <button
              key={a.filename}
              type="button"
              onClick={() => setZoomed(a)}
              className="group rounded-lg overflow-hidden border border-zinc-800 bg-black hover:border-emerald-600/70 text-left cursor-pointer transition"
            >
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src={urlFor(a.filename)}
                alt={a.filename}
                className="h-28 w-auto max-w-[180px] object-contain bg-zinc-950"
              />
              <div className="px-2 py-1 text-[10px] font-mono text-zinc-400 group-hover:text-zinc-200 truncate max-w-[180px]">
                {a.kind === "compose_preview" ? "Compose Preview" : "Device Screen"} · {a.filename}
              </div>
            </button>
          )
        )}
      </div>

      {zoomed && (
        <div
          onClick={() => setZoomed(null)}
          className="fixed inset-0 z-50 bg-black/85 backdrop-blur-sm flex items-center justify-center p-6"
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="relative max-w-4xl max-h-[90vh] rounded-xl border border-zinc-700 bg-zinc-950 p-3 flex flex-col gap-2"
          >
            <div className="flex items-center justify-between text-xs font-mono text-zinc-300">
              <span>{zoomed.filename}</span>
              <button
                type="button"
                aria-label="Close preview"
                onClick={() => setZoomed(null)}
                className="p-1 rounded hover:bg-zinc-800 text-zinc-400 hover:text-white cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={urlFor(zoomed.filename)}
              alt={zoomed.filename}
              className="max-h-[80vh] w-auto object-contain rounded"
            />
          </div>
        </div>
      )}
    </div>
  );
}
