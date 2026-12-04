"use client";

import type { ExecutionMode } from "@/shared/api/types";

export interface SlashCommandItem {
  command: string;
  description: string;
  action: "prefix" | "compact" | "mode_mission";
  insertText?: string;
}

export const SLASH_COMMANDS: SlashCommandItem[] = [
  {
    command: "/plan",
    description: "Create a structured step-by-step plan before editing",
    action: "prefix",
    insertText: "/plan Inspect the codebase and propose a concise step-by-step plan before making edits: ",
  },
  {
    command: "/grill-me",
    description: "Interview & clarify design decisions one question at a time",
    action: "prefix",
    insertText: "/grill-me Ask clarifying questions one at a time before implementing: ",
  },
  {
    command: "/review",
    description: "Switch to Mission mode with full verification & code review",
    action: "mode_mission",
    insertText: "Review changes thoroughly for bugs, rule compliance, and missing tests: ",
  },
  {
    command: "/verify",
    description: "Run all architecture, lint, typecheck, and test gates",
    action: "prefix",
    insertText: "Run all backend & frontend verification gates and report exact results.",
  },
  {
    command: "/compact",
    description: "Compact older conversation turns into a summary",
    action: "compact",
  },
];

interface SlashCommandMenuProps {
  query: string;
  onSelect: (item: SlashCommandItem) => void;
  onModeMission?: (mode: ExecutionMode) => void;
}

export function SlashCommandMenu({ query, onSelect }: SlashCommandMenuProps) {
  const normalized = query.trim().toLowerCase();
  if (!normalized.startsWith("/") || normalized.includes(" ")) {
    return null;
  }
  const matches = SLASH_COMMANDS.filter((c) => c.command.startsWith(normalized));
  if (matches.length === 0) return null;

  return (
    <div
      role="listbox"
      aria-label="Slash commands"
      className="mb-1.5 rounded-lg border border-zinc-800 bg-zinc-950/95 p-1 shadow-xl space-y-0.5"
    >
      {matches.map((item) => (
        <button
          key={item.command}
          type="button"
          onClick={() => onSelect(item)}
          className="w-full text-left px-2.5 py-1.5 rounded-md hover:bg-zinc-800/80 flex items-center justify-between gap-3 cursor-pointer"
        >
          <span className="text-[11px] font-mono text-emerald-400">{item.command}</span>
          <span className="text-[11px] text-zinc-400 truncate">{item.description}</span>
        </button>
      ))}
    </div>
  );
}
