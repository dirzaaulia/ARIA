"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle, ShieldAlert, XCircle } from "lucide-react";
import { ariaApi } from "@/shared/api/client";

export function ApprovalPanel() {
  const qc = useQueryClient();
  const { data: approvals = [] } = useQuery({
    queryKey: ["approvals"],
    queryFn: ariaApi.listApprovals,
    refetchInterval: 3000,
  });

  const resolveMut = useMutation({
    mutationFn: ({ id, approved }: { id: string; approved: boolean }) => ariaApi.resolveApproval(id, approved),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["approvals"] });
      qc.invalidateQueries({ queryKey: ["missions"] });
    },
  });

  if (!approvals.length) {
    return (
      <div className="h-full flex flex-col items-center justify-center text-zinc-500 text-xs gap-2">
        <CheckCircle className="w-6 h-6 text-emerald-500/70" />
        <span>No pending approvals. High-risk commands and Mission plans pause here.</span>
      </div>
    );
  }

  return (
    <div className="h-full overflow-y-auto p-4 space-y-3">
      {approvals.map((a) => (
        <div key={a.id} className="p-4 rounded-lg bg-zinc-950 border border-amber-800/60 space-y-3">
          <div className="flex items-start justify-between gap-4">
            <div>
              <div className="flex items-center gap-2 text-xs font-semibold text-amber-300">
                <ShieldAlert className="w-4 h-4" />
                <span>{a.title}</span>
              </div>
              <div className="text-[11px] font-mono text-zinc-500 mt-1">
                {a.id} · mission {a.mission_id} · risk={a.risk_level}
              </div>
            </div>
            <div className="flex items-center gap-2">
              <button
                onClick={() => resolveMut.mutate({ id: a.id, approved: false })}
                disabled={resolveMut.isPending}
                className="px-3 py-1.5 rounded bg-zinc-900 border border-rose-800 text-rose-300 text-xs font-semibold hover:bg-rose-950/60 flex items-center gap-1 cursor-pointer"
              >
                <XCircle className="w-3.5 h-3.5" /> Reject
              </button>
              <button
                onClick={() => resolveMut.mutate({ id: a.id, approved: true })}
                disabled={resolveMut.isPending}
                className="px-3 py-1.5 rounded bg-white text-black text-xs font-semibold hover:bg-zinc-200 flex items-center gap-1 cursor-pointer"
              >
                <CheckCircle className="w-3.5 h-3.5" /> Approve
              </button>
            </div>
          </div>
          <pre className="p-2.5 rounded bg-black border border-zinc-800 text-[11px] font-mono text-zinc-300 overflow-x-auto">
            {JSON.stringify(a.details, null, 2)}
          </pre>
        </div>
      ))}
    </div>
  );
}
