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
    description: "Read-only: inspect codebase & propose plan before editing",
    action: "prefix",
    insertText: "/plan ",
  },
  {
    command: "/grill-me",
    description: "Read-only: clarify design decisions one question at a time",
    action: "prefix",
    insertText: "/grill-me ",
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

export function getMatchingSlashCommands(query: string): SlashCommandItem[] {
  const normalized = query.trimStart().toLowerCase();
  if (!normalized.startsWith("/") || /\s/.test(normalized)) return [];
  return SLASH_COMMANDS.filter((c) => c.command.startsWith(normalized));
}

export function isBareSlashCommand(query: string): boolean {
  const trimmed = query.trim().toLowerCase();
  return ["/plan", "/grill-me", "/review", "/verify"].includes(trimmed);
}

interface SlashCommandMenuProps {
  query: string;
  selectedIndex?: number;
  onSelect: (item: SlashCommandItem) => void;
  onModeMission?: (mode: ExecutionMode) => void;
}

export function SlashCommandMenu({ query, selectedIndex = 0, onSelect }: SlashCommandMenuProps) {
  const matches = getMatchingSlashCommands(query);
  if (matches.length === 0) return null;

  return (
    <div
      role="listbox"
      aria-label="Slash commands"
      className="mb-1.5 rounded-lg border border-zinc-800 bg-zinc-950/95 p-1 shadow-xl space-y-0.5"
    >
      {matches.map((item, idx) => (
        <button
          key={item.command}
          type="button"
          onClick={() => onSelect(item)}
          className={`w-full text-left px-2.5 py-1.5 rounded-md flex items-center justify-between gap-3 cursor-pointer ${
            idx === selectedIndex ? "bg-teal-950/70 border border-teal-800/60" : "hover:bg-zinc-800/80"
          }`}
        >
          <span className="text-[11px] font-mono text-emerald-400">{item.command}</span>
          <span className="text-[11px] text-zinc-400 truncate">{item.description}</span>
        </button>
      ))}
    </div>
  );
}
