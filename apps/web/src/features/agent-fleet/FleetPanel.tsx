"use client";

import { useQuery } from "@tanstack/react-query";
import { Bot, Cpu, ShieldCheck, Smartphone } from "lucide-react";
import { useState } from "react";
import { ariaApi } from "@/shared/api/client";
import { cn } from "@/shared/lib/utils";
import { AcpProfilePoolSection } from "./AcpProfilePoolSection";
import { ModelRegistrySection } from "./ModelRegistrySection";
import { SchedulesSection } from "./SchedulesSection";

export function FleetPanel() {
  const [selectedMcp, setSelectedMcp] = useState<string | null>(null);
  const [showCatalog, setShowCatalog] = useState(false);
  const { data: fleet } = useQuery({
    queryKey: ["fleet"],
    queryFn: ariaApi.getFleet,
    refetchInterval: 15000,
  });
  const { data: liveCatalog, isFetching: catalogLoading } = useQuery({
    queryKey: ["fleet-models"],
    queryFn: ariaApi.getLiveFreeModels,
    enabled: showCatalog,
  });
  const { data: hfRadar = [] } = useQuery({
    queryKey: ["fleet-hf-radar"],
    queryFn: ariaApi.getHfRadar,
    enabled: showCatalog,
  });
  const { data: mcpTools = [], isFetching: toolsLoading } = useQuery({
    queryKey: ["mcp-tools", selectedMcp],
    queryFn: () => ariaApi.getMcpServerTools(selectedMcp!),
    enabled: Boolean(selectedMcp),
  });

  if (!fleet) return <div className="p-6 text-xs text-zinc-400">Probing agent fleet...</div>;

  return (
    <div className="h-full overflow-y-auto p-4 space-y-4">
      <section className="p-4 rounded-lg bg-zinc-950 border border-zinc-800 space-y-3">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-400 flex items-center gap-1.5">
          <Bot className="w-3.5 h-3.5" /> ACP Coding Agents (Protocol-First)
        </h3>
        {fleet.acp_agents.map((ag) => (
          <div key={ag.agent_id} className="p-3 rounded bg-black border border-zinc-900 space-y-1.5">
            <div className="flex items-center justify-between text-xs">
              <span className="font-semibold text-white">{ag.display_name}</span>
              <span
                className={cn(
                  "px-2 py-0.5 rounded font-mono text-[10px]",
                  ag.available ? "bg-emerald-950 text-emerald-300" : "bg-rose-950 text-rose-300"
                )}
              >
                {ag.available ? ag.protocol : "UNAVAILABLE"}
              </span>
            </div>
            <div className="text-[11px] font-mono text-zinc-400">{ag.notes}</div>
            <div className="flex flex-wrap gap-1 pt-1">
              {ag.roles.map((r) => (
                <span key={r} className="px-1.5 py-0.5 rounded bg-zinc-900 text-[10px] font-mono text-zinc-300">
                  {r}
                </span>
              ))}
            </div>
          </div>
        ))}
      </section>

      <section className="p-4 rounded-lg bg-zinc-950 border border-zinc-800 space-y-2.5">
        <div className="flex items-center justify-between gap-2">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-400 flex items-center gap-1.5">
            <Cpu className="w-3.5 h-3.5" /> $0 Tier REST LLM Router (Orchestrator & Review)
          </h3>
          <button
            type="button"
            onClick={() => setShowCatalog((v) => !v)}
            className="px-2 py-1 rounded bg-zinc-900 hover:bg-zinc-800 text-[10px] font-mono text-zinc-300 cursor-pointer"
          >
            {showCatalog ? "Hide Live $0 Catalog" : "Discover Live $0 & Stealth"}
          </button>
        </div>
        {showCatalog && (
          <div className="p-3 rounded bg-black border border-zinc-900 text-[11px] font-mono space-y-2">
            {catalogLoading ? (
              <div className="text-zinc-400">Querying jarvis-gateway &amp; Hugging Face Hub...</div>
            ) : liveCatalog ? (
              <>
                {Object.entries(liveCatalog).map(([prov, models]) => (
                  <div key={prov}>
                    <span className="text-teal-400 uppercase">{prov}:</span>{" "}
                    <span className="text-zinc-400">{models.join(", ") || "none"}</span>
                  </div>
                ))}
                {hfRadar.length > 0 && (
                  <div className="pt-2 border-t border-zinc-900 space-y-1">
                    <div className="text-[10px] text-teal-300 uppercase tracking-wider">
                      Hugging Face Hub Trending ($0 Matched)
                    </div>
                    {hfRadar.slice(0, 6).map((h) => (
                      <div key={h.id} className="flex items-center justify-between gap-2 text-[10px]">
                        <span className="text-zinc-200 truncate">{h.id}</span>
                        <span className={h.available_zero_cost ? "text-teal-400" : "text-zinc-500"}>
                          {h.available_zero_cost ? `$0 via ${h.zero_cost_routes[0]}` : `${h.family} (local/GGUF)`}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </>
            ) : null}
          </div>
        )}
        {fleet.privacy?.work_privacy_mode && (
          <div className="px-2.5 py-2 rounded bg-emerald-950/30 border border-emerald-900/60 text-[11px] font-mono text-emerald-200/90 flex items-center gap-2">
            <ShieldCheck className="w-3.5 h-3.5 text-emerald-400 flex-shrink-0" />
            <span>
              Work Privacy Mode active · Local DB enforced · Allowed:{" "}
              {fleet.privacy.allowed_providers.join(", ")}
            </span>
          </div>
        )}
        <div className="grid grid-cols-1 md:grid-cols-3 gap-2">
          {fleet.llm_providers.map((p) => (
            <div
              key={p.id}
              className={cn(
                "p-3 rounded bg-black border space-y-1 text-xs",
                p.privacy_blocked ? "border-zinc-900/70 opacity-60" : "border-zinc-900"
              )}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-semibold text-zinc-200 truncate">{p.name}</span>
                <span className="font-mono text-[10px] text-emerald-400">{p.cost}</span>
              </div>
              <div className="font-mono text-[11px] text-zinc-400 truncate">{p.model}</div>
              <div className="flex items-center justify-between text-[10px] font-mono gap-1">
                <span className={p.configured ? "text-emerald-400" : "text-zinc-600"}>
                  {p.configured ? "API Key Configured" : "Not Configured"}
                </span>
                {p.privacy_blocked ? (
                  <span className="px-1.5 py-0.5 rounded bg-rose-950/80 text-rose-300 uppercase">
                    BLOCKED (WORK MODE)
                  </span>
                ) : (
                  p.circuit_state && (
                    <span
                      className={cn(
                        "px-1.5 py-0.5 rounded uppercase",
                        p.circuit_state === "closed"
                          ? "bg-emerald-950 text-emerald-300"
                          : "bg-amber-950 text-amber-300"
                      )}
                    >
                      {p.circuit_state}
                    </span>
                  )
                )}
              </div>
            </div>
          ))}
        </div>
      </section>

      <AcpProfilePoolSection />

      <ModelRegistrySection />

      <SchedulesSection />

      <section className="p-4 rounded-lg bg-zinc-950 border border-zinc-800 space-y-2">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-400">
          MCP Tool Servers
        </h3>
        {fleet.mcp_servers && fleet.mcp_servers.length > 0 ? (
          <div className="space-y-1.5">
            {fleet.mcp_servers.map((srv) => (
              <div key={srv.name} className="p-2.5 rounded bg-black border border-zinc-900 space-y-2 text-xs font-mono">
                <div className="flex items-center justify-between">
                  <span className="text-zinc-200">{srv.name}</span>
                  <div className="flex items-center gap-2">
                    <span className={srv.enabled ? "text-emerald-400" : "text-zinc-600"}>
                      {srv.enabled ? srv.command : "disabled"}
                    </span>
                    {srv.enabled && (
                      <button
                        type="button"
                        onClick={() => setSelectedMcp(selectedMcp === srv.name ? null : srv.name)}
                        className="px-2 py-0.5 rounded bg-zinc-900 hover:bg-zinc-800 text-zinc-300 text-[10px] cursor-pointer"
                      >
                        {selectedMcp === srv.name ? "Hide Tools" : "Inspect Tools"}
                      </button>
                    )}
                  </div>
                </div>
                {selectedMcp === srv.name && (
                  <div className="pl-2 border-l border-zinc-800 space-y-1 text-[11px] text-zinc-400">
                    {toolsLoading ? (
                      <div>Loading MCP tools...</div>
                    ) : mcpTools.length > 0 ? (
                      mcpTools.map((t) => (
                        <div key={t.name}>
                          <span className="text-sky-400">{t.name}</span>
                          {t.description && <span className="text-zinc-400"> — {t.description}</span>}
                        </div>
                      ))
                    ) : (
                      <div className="text-zinc-600">No tools reported.</div>
                    )}
                  </div>
                )}
              </div>
            ))}
          </div>
        ) : (
          <div className="p-3 rounded bg-black border border-zinc-900 text-xs font-mono text-zinc-400">
            No MCP servers configured (add mcp_servers.json)
          </div>
        )}
      </section>

      <section className="p-4 rounded-lg bg-zinc-950 border border-zinc-800 space-y-2">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-400 flex items-center gap-1.5">
          <Smartphone className="w-3.5 h-3.5" /> Android Studio Official CLI Toolchain
        </h3>
        <div className="p-3 rounded bg-black border border-zinc-900 text-xs font-mono text-zinc-300 space-y-1">
          <div>
            CLI: {fleet.toolchains.android_cli.available ? "READY" : "NOT INSTALLED"}{" "}
            {fleet.toolchains.android_cli.binary && `(${fleet.toolchains.android_cli.binary})`}
          </div>
          {fleet.toolchains.android_studio && (
            <div className="text-[11px] text-zinc-400">
              Studio Bridge: {fleet.toolchains.android_studio.available ? "CONNECTED" : "OFFLINE"}{" "}
              {fleet.toolchains.android_studio.details ? `— ${fleet.toolchains.android_studio.details}` : ""}
            </div>
          )}
        </div>
      </section>
    </div>
  );
}
