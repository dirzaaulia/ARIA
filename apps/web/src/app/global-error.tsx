"use client";

export default function GlobalError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <html lang="en" className="dark">
      <body className="bg-[#050505] text-zinc-100 h-screen flex items-center justify-center p-6">
        <div className="max-w-md w-full p-5 rounded-lg border border-rose-900/60 bg-zinc-950 space-y-3">
          <h2 className="text-sm font-semibold text-rose-400">Critical Application Error</h2>
          <p className="text-xs font-mono text-zinc-400 break-words">{error.message}</p>
          <button
            onClick={reset}
            className="px-3 py-1.5 rounded bg-zinc-800 hover:bg-zinc-700 text-xs font-medium cursor-pointer"
          >
            Reload Application
          </button>
        </div>
      </body>
    </html>
  );
}
