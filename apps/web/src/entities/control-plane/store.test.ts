import { describe, expect, it } from "vitest";
import { useControlStore } from "./store";

describe("useControlStore", () => {
  it("tracks message_delta and mission events", () => {
    const store = useControlStore.getState();
    store.setConversation("ws-1", "conv-1");
    expect(useControlStore.getState().activeWorkspaceId).toBe("ws-1");
    expect(useControlStore.getState().activeConversationId).toBe("conv-1");

    store.pushEvent({
      mission_id: "msn-1",
      kind: "message_delta",
      agent_role: "implementer",
      payload: { text: "Hello " },
      timestamp: "2026-11-27T00:00:00Z",
    });
    store.pushEvent({
      mission_id: "msn-1",
      kind: "message_delta",
      agent_role: "implementer",
      payload: { text: "ARIA" },
      timestamp: "2026-11-27T00:00:01Z",
    });
    expect(useControlStore.getState().liveTextByMission["msn-1"]).toBe("Hello ARIA");

    store.pushEvent({
      mission_id: "msn-1",
      kind: "quality_checked",
      agent_role: null,
      payload: { passed: true },
      timestamp: "2026-11-27T00:00:02Z",
    });
    expect(useControlStore.getState().liveEventsByMission["msn-1"]).toHaveLength(1);
  });

  it("updates wsStatus", () => {
    useControlStore.getState().setWsStatus("connected");
    expect(useControlStore.getState().wsStatus).toBe("connected");
  });
});
