"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, ShieldAlert, X } from "lucide-react";
import { ariaApi } from "@/shared/api/client";

export function InlineApprovalStrip({ missionId }: { missionId?: string | null }) {
  const qc = useQueryClient();
  const { data: approvals = [] } = useQuery({
    queryKey: ["approvals"],
    queryFn: ariaApi.listApprovals,
    refetchInterval: 4000,
  });

  const resolveMut = useMutation({
    mutationFn: ({ id, approved }: { id: string; approved: boolean }) => ariaApi.resolveApproval(id, approved),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["approvals"] });
      void qc.invalidateQueries({ queryKey: ["missions"] });
    },
  });

  const pending = approvals.filter(
    (a) => a.status === "pending" && (!missionId || a.mission_id === missionId)
  );
  if (!pending.length) return null;

  return (
    <div className="mx-4 mb-2 space-y-1.5">
      {pending.map((a) => (
        <div
          key={a.id}
          className="max-w-3xl mx-auto px-3 py-2 rounded-lg border border-amber-700/60 bg-amber-950/30 flex items-center justify-between gap-3 text-xs"
        >
          <div className="min-w-0 flex items-center gap-2">
            <ShieldAlert className="w-4 h-4 text-amber-400 flex-shrink-0" />
            <div className="min-w-0">
              <div className="font-mono text-[10px] uppercase text-amber-300">
                Approval · {a.action_type} ({a.risk_level})
              </div>
              <div className="text-zinc-100 truncate">{a.title}</div>
            </div>
          </div>
          <div className="flex items-center gap-1.5 flex-shrink-0">
            <button
              type="button"
              disabled={resolveMut.isPending}
              onClick={() => resolveMut.mutate({ id: a.id, approved: true })}
              className="px-2.5 py-1 rounded bg-emerald-600 hover:bg-emerald-500 text-black font-semibold flex items-center gap-1 cursor-pointer disabled:opacity-50"
            >
              <Check className="w-3 h-3" /> Approve
            </button>
            <button
              type="button"
              disabled={resolveMut.isPending}
              onClick={() => resolveMut.mutate({ id: a.id, approved: false })}
              className="px-2.5 py-1 rounded bg-zinc-900 hover:bg-rose-950 text-rose-300 border border-rose-800/60 flex items-center gap-1 cursor-pointer disabled:opacity-50"
            >
              <X className="w-3 h-3" /> Reject
            </button>
          </div>
        </div>
      ))}
    </div>
  );
}
