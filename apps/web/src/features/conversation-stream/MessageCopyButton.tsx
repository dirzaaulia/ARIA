"use client";

import { Check, Copy } from "lucide-react";
import { useState } from "react";
import { cn } from "@/shared/lib/utils";

interface MessageCopyButtonProps {
  text: string;
  label?: string;
  className?: string;
}

export function MessageCopyButton({ text, label = "Copy", className }: MessageCopyButtonProps) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      const ta = document.createElement("textarea");
      ta.value = text;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      document.body.removeChild(ta);
    }
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };

  return (
    <button
      type="button"
      onClick={() => void handleCopy()}
      title={copied ? "Copied!" : `Copy ${label.toLowerCase()}`}
      className={cn(
        "inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[10px] font-mono transition cursor-pointer",
        copied
          ? "text-emerald-300 bg-emerald-950/60 border border-emerald-800/70"
          : "text-zinc-500 hover:text-zinc-200 hover:bg-zinc-800/80 border border-transparent",
        className
      )}
    >
      {copied ? <Check className="w-3 h-3" /> : <Copy className="w-3 h-3" />}
      <span>{copied ? "Copied" : label}</span>
    </button>
  );
}
