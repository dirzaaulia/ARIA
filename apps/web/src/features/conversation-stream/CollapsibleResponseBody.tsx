"use client";

import { ChevronDown, ChevronUp } from "lucide-react";
import { useState } from "react";
import { MarkdownMessage } from "./MarkdownMessage";

interface CollapsibleResponseBodyProps {
  content: string;
  isStreaming?: boolean;
}

export function CollapsibleResponseBody({ content, isStreaming = false }: CollapsibleResponseBodyProps) {
  const lineCount = content.split("\n").length;
  const isLong = !isStreaming && (lineCount > 18 || content.length > 900);
  const [expanded, setExpanded] = useState(false);

  const isCollapsed = isLong && !expanded;

  return (
    <div>
      {isLong && (
        <div className="flex justify-end mb-1">
          <button
            type="button"
            onClick={() => setExpanded((v) => !v)}
            className="inline-flex items-center gap-1 px-2 py-0.5 rounded border border-zinc-800 bg-zinc-900/80 text-[10px] font-mono text-zinc-400 hover:text-white cursor-pointer"
          >
            {isCollapsed ? <ChevronDown className="w-3 h-3" /> : <ChevronUp className="w-3 h-3" />}
            <span>{isCollapsed ? `Expand (${lineCount} lines)` : "Collapse"}</span>
          </button>
        </div>
      )}

      <div className={isCollapsed ? "relative max-h-72 overflow-hidden" : ""}>
        <MarkdownMessage content={content} />
        {isCollapsed && (
          <div className="pointer-events-none absolute inset-x-0 bottom-0 h-16 bg-gradient-to-t from-[#08080b] to-transparent" />
        )}
      </div>

      {isCollapsed && (
        <button
          type="button"
          onClick={() => setExpanded(true)}
          className="mt-2 w-full py-1.5 rounded-lg border border-zinc-800 bg-zinc-900/60 hover:bg-zinc-900 text-[11px] font-mono text-zinc-300 hover:text-white flex items-center justify-center gap-1.5 cursor-pointer transition"
        >
          <ChevronDown className="w-3.5 h-3.5" />
          <span>Show full response ({lineCount} lines)</span>
        </button>
      )}
    </div>
  );
}
