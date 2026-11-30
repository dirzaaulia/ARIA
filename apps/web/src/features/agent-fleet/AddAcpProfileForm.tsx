"use client";

import { useState } from "react";

interface AddAcpProfileFormProps {
  isPending: boolean;
  onSave: (payload: {
    id: string;
    label: string;
    tier: "pro" | "plus" | "standard";
    app_data_dir: string;
  }) => void;
}

export function AddAcpProfileForm({ isPending, onSave }: AddAcpProfileFormProps) {
  const [id, setId] = useState("");
  const [label, setLabel] = useState("");
  const [tier, setTier] = useState<"pro" | "plus" | "standard">("pro");
  const [appDir, setAppDir] = useState("");

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        onSave({ id, label: label || id, tier, app_data_dir: appDir });
        setId("");
        setLabel("");
        setAppDir("");
      }}
      className="p-3 rounded bg-black border border-zinc-800 grid grid-cols-1 md:grid-cols-4 gap-2 text-xs font-mono"
    >
      <input
        value={id}
        onChange={(e) => setId(e.target.value)}
        placeholder="id (e.g. pro-2)"
        required
        className="px-2 py-1.5 rounded bg-zinc-950 border border-zinc-800 text-zinc-100"
      />
      <input
        value={label}
        onChange={(e) => setLabel(e.target.value)}
        placeholder="label (e.g. Pro Account 2)"
        className="px-2 py-1.5 rounded bg-zinc-950 border border-zinc-800 text-zinc-100"
      />
      <select
        value={tier}
        onChange={(e) => setTier(e.target.value as "pro" | "plus" | "standard")}
        className="px-2 py-1.5 rounded bg-zinc-950 border border-zinc-800 text-zinc-100"
      >
        <option value="pro">tier: PRO</option>
        <option value="plus">tier: PLUS</option>
        <option value="standard">tier: STANDARD</option>
      </select>
      <div className="flex gap-1.5">
        <input
          value={appDir}
          onChange={(e) => setAppDir(e.target.value)}
          placeholder="app-data-dir (antigravity-pro-2)"
          required
          className="flex-1 min-w-0 px-2 py-1.5 rounded bg-zinc-950 border border-zinc-800 text-zinc-100"
        />
        <button
          type="submit"
          disabled={isPending}
          className="px-3 py-1.5 rounded bg-emerald-600 hover:bg-emerald-500 text-black font-semibold cursor-pointer"
        >
          Save
        </button>
      </div>
    </form>
  );
}
