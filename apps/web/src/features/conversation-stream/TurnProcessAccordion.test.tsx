import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useControlStore } from "@/entities/control-plane/store";
import { TurnProcessAccordion } from "./TurnProcessAccordion";

describe("TurnProcessAccordion Phase 2 swarm & review display", () => {
  afterEach(() => {
    cleanup();
    useControlStore.setState({ liveEventsByMission: {} });
    vi.restoreAllMocks();
  });

  it("renders specialist role pills, Auto-Fix retry badge, and review notes", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => [] }));
    const msn = "msn-p2-ui";
    const push = useControlStore.getState().pushEvent;
    push({ mission_id: msn, kind: "thought_delta", agent_role: "researcher", payload: { text: "Mapped files\n" }, timestamp: "t1" });
    push({ mission_id: msn, kind: "thought_delta", agent_role: "security_reviewer", payload: { text: "Checked auth\n" }, timestamp: "t2" });
    push({ mission_id: msn, kind: "tool_invoked", agent_role: "implementer", payload: { call_id: "c1", tool: "find_symbol" }, timestamp: "t3" });
    push({ mission_id: msn, kind: "tool_observed", agent_role: "implementer", payload: { call_id: "c1", status: "completed" }, timestamp: "t4" });
    push({ mission_id: msn, kind: "quality_retry", agent_role: "code_reviewer", payload: { reason: "review_needs_fix", attempt: 1 }, timestamp: "t5" });
    push({ mission_id: msn, kind: "review_completed", agent_role: "code_reviewer", payload: { notes: "REVIEW_STATUS: PASS" }, timestamp: "t6" });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <TurnProcessAccordion missionId={msn} isRunning={false} />
      </QueryClientProvider>
    );

    expect(screen.getByText("Auto-Fix x1")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Thought & Tools/i }));

    expect(await screen.findByText("researcher")).toBeTruthy();
    expect(screen.getByText("security_reviewer")).toBeTruthy();
    expect(screen.getByText("code_reviewer")).toBeTruthy();
    expect(screen.getByText("REVIEW_STATUS: PASS")).toBeTruthy();
  });
});
