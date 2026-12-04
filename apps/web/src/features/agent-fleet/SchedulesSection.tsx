"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Clock, Pause, Play, Plus, Trash2, Zap } from "lucide-react";
import { useState } from "react";
import { useControlStore } from "@/entities/control-plane/store";
import { ariaApi } from "@/shared/api/client";

export function SchedulesSection() {
  const qc = useQueryClient();
  const { activeWorkspaceId } = useControlStore();
  const [name, setName] = useState("");
  const [cron, setCron] = useState("0 8 * * *");
  const [prompt, setPrompt] = useState("");

  const { data: schedules = [] } = useQuery({
    queryKey: ["schedules"],
    queryFn: ariaApi.listSchedules,
  });

  const createMut = useMutation({
    mutationFn: () =>
      ariaApi.createSchedule({
        name: name.trim() || "Daily Audit",
        workspace_id: activeWorkspaceId,
        prompt: prompt.trim(),
        cron_expr: cron.trim(),
      }),
    onSuccess: () => {
      setName("");
      setPrompt("");
      qc.invalidateQueries({ queryKey: ["schedules"] });
    },
  });

  const toggleMut = useMutation({
    mutationFn: (id: string) => ariaApi.toggleSchedule(id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["schedules"] }),
  });

  const runMut = useMutation({
    mutationFn: (id: string) => ariaApi.runScheduleNow(id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["schedules"] }),
  });

  const delMut = useMutation({
    mutationFn: (id: string) => ariaApi.deleteSchedule(id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["schedules"] }),
  });

  return (
    <section className="p-4 rounded-lg bg-zinc-950 border border-zinc-800 space-y-3">
      <div className="flex items-center justify-between">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-400 inline-flex items-center gap-1.5">
          <Clock className="w-3.5 h-3.5 text-sky-400" />
          Scheduled Automations (Cron)
        </h3>
        <span className="text-[11px] font-mono text-zinc-500">{schedules.length} jobs</span>
      </div>

      {activeWorkspaceId && (
        <div className="grid grid-cols-1 sm:grid-cols-4 gap-2 text-xs">
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Job name"
            className="px-2.5 py-1.5 rounded bg-black border border-zinc-800 text-zinc-100"
          />
          <input
            value={cron}
            onChange={(e) => setCron(e.target.value)}
            placeholder="0 8 * * *"
            className="px-2.5 py-1.5 rounded bg-black border border-zinc-800 font-mono text-zinc-100"
          />
          <input
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            placeholder="Mission prompt..."
            className="px-2.5 py-1.5 rounded bg-black border border-zinc-800 text-zinc-100 sm:col-span-2"
          />
          <button
            type="button"
            disabled={!prompt.trim() || createMut.isPending}
            onClick={() => createMut.mutate()}
            className="px-3 py-1.5 rounded bg-sky-600 hover:bg-sky-500 disabled:opacity-40 text-white font-semibold inline-flex items-center justify-center gap-1 cursor-pointer sm:col-span-4"
          >
            <Plus className="w-3.5 h-3.5" /> Add Scheduled Mission
          </button>
        </div>
      )}

      <div className="space-y-1.5">
        {schedules.map((s) => (
          <div key={s.id} className="p-2.5 rounded bg-black border border-zinc-900 flex items-center justify-between gap-2 text-xs">
            <div className="min-w-0">
              <div className="font-semibold text-zinc-200 truncate">{s.name} · <span className="font-mono text-sky-400">{s.cron_expr}</span></div>
              <div className="text-[11px] text-zinc-500 truncate">{s.prompt}</div>
            </div>
            <div className="flex items-center gap-1 flex-shrink-0">
              <button
                type="button"
                title="Run now"
                onClick={() => runMut.mutate(s.id)}
                className="p-1.5 rounded bg-zinc-900 hover:bg-zinc-800 text-emerald-400 cursor-pointer"
              >
                <Zap className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                title={s.enabled ? "Pause" : "Resume"}
                onClick={() => toggleMut.mutate(s.id)}
                className="p-1.5 rounded bg-zinc-900 hover:bg-zinc-800 text-amber-400 cursor-pointer"
              >
                {s.enabled ? <Pause className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5" />}
              </button>
              <button
                type="button"
                title="Delete"
                onClick={() => delMut.mutate(s.id)}
                className="p-1.5 rounded bg-zinc-900 hover:bg-zinc-800 text-rose-400 cursor-pointer"
              >
                <Trash2 className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}
