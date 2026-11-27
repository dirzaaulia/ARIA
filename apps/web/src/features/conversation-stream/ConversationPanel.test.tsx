import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useControlStore } from "@/entities/control-plane/store";
import { ariaApi } from "@/shared/api/client";
import { ConversationPanel } from "./ConversationPanel";

vi.mock("./TurnProcessAccordion", () => ({
  TurnProcessAccordion: () => <div data-testid="turn-accordion" />,
}));
vi.mock("./VoiceLiveModal", () => ({
  VoiceLiveModal: () => null,
}));

function renderPanel() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <ConversationPanel />
    </QueryClientProvider>
  );
}

describe("ConversationPanel", () => {
  beforeEach(() => {
    window.HTMLElement.prototype.scrollIntoView = vi.fn();
    useControlStore.getState().setConversation("ws-1", "conv-1");
    vi.spyOn(ariaApi, "listConversations").mockResolvedValue([
      {
        id: "conv-1",
        workspace_id: "ws-1",
        title: "Test Thread",
        worktree_path: null,
        worktree_branch: null,
        created_at: "2026-11-28T00:00:00Z",
        updated_at: "2026-11-28T00:00:00Z",
      },
    ]);
    vi.spyOn(ariaApi, "listMessages").mockResolvedValue([]);
    vi.spyOn(ariaApi, "listMissions").mockResolvedValue([
      {
        id: "msn-run-1",
        workspace_id: "ws-1",
        conversation_id: "conv-1",
        objective: "Run task",
        mode: "mission",
        status: "running",
        plan_steps: [],
        active_roles: [],
        worktree_path: null,
        worktree_branch: null,
        final_output: "",
        error: null,
        created_at: "2026-11-28T00:00:00Z",
        updated_at: "2026-11-28T00:00:00Z",
      },
    ]);
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("cancels a running mission when Stop is clicked", async () => {
    const cancelSpy = vi.spyOn(ariaApi, "cancelMission").mockResolvedValue({
      id: "msn-run-1",
      status: "cancelled",
    });

    renderPanel();
    const stopBtn = await screen.findByRole("button", { name: /Stop/i });
    fireEvent.click(stopBtn);

    await waitFor(() => {
      expect(cancelSpy).toHaveBeenCalledWith("msn-run-1");
    });
  });

  it("displays an error banner when sendTurn fails", async () => {
    vi.spyOn(ariaApi, "sendTurn").mockRejectedValue(new Error("Rate limit exceeded"));

    renderPanel();
    const input = await screen.findByPlaceholderText(/Ask A\.R\.I\.A\./i);
    fireEvent.change(input, { target: { value: "Hello ARIA" } });
    fireEvent.keyDown(input, { key: "Enter", code: "Enter" });

    expect(await screen.findByText("Rate limit exceeded")).toBeTruthy();
  });
});
