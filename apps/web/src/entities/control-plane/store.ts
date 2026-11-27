import { create } from "zustand";
import type { MissionEvent } from "@/shared/api/types";

export type ControlTab = "stream" | "diff" | "approvals" | "context" | "fleet";
export type CodeViewMode = "editor" | "diff";
export type WsStatus = "connecting" | "connected" | "reconnecting";

const EMPTY_EVENTS: MissionEvent[] = [];

interface ControlPlaneState {
  activeWorkspaceId: string;
  activeConversationId: string | null;
  selectedMissionId: string | null;
  activeFilePath: string | null;
  codeViewMode: CodeViewMode;
  activeTab: ControlTab;
  wsStatus: WsStatus;
  authModalOpen: boolean;
  liveEvents: MissionEvent[];
  liveEventsByMission: Record<string, MissionEvent[]>;
  liveTextByMission: Record<string, string>;
  setWorkspace: (id: string) => void;
  setConversation: (wsId: string, convId: string | null) => void;
  setMission: (id: string | null) => void;
  openFileInEditor: (filePath: string) => void;
  setCodeViewMode: (mode: CodeViewMode) => void;
  setTab: (tab: ControlTab) => void;
  setWsStatus: (status: WsStatus) => void;
  setAuthModalOpen: (open: boolean) => void;
  pushEvent: (ev: MissionEvent) => void;
  setMissionEvents: (events: MissionEvent[]) => void;
}

export const useControlStore = create<ControlPlaneState>((set) => ({
  activeWorkspaceId: "",
  activeConversationId: null,
  selectedMissionId: null,
  activeFilePath: null,
  codeViewMode: "diff",
  activeTab: "stream",
  wsStatus: "connecting",
  authModalOpen: false,
  liveEvents: EMPTY_EVENTS,
  liveEventsByMission: {},
  liveTextByMission: {},
  setWorkspace: (id) => set({ activeWorkspaceId: id }),
  setConversation: (wsId, convId) =>
    set({ activeWorkspaceId: wsId, activeConversationId: convId, activeTab: "stream" }),
  setMission: (id) => set({ selectedMissionId: id }),
  openFileInEditor: (filePath) =>
    set({ activeFilePath: filePath, codeViewMode: "editor", activeTab: "diff" }),
  setCodeViewMode: (mode) => set({ codeViewMode: mode }),
  setTab: (tab) => set({ activeTab: tab }),
  setWsStatus: (wsStatus) => set({ wsStatus }),
  setAuthModalOpen: (authModalOpen) => set({ authModalOpen }),
  pushEvent: (ev) =>
    set((st) => {
      if (ev.kind === "message_delta") {
        const prevTxt = st.liveTextByMission[ev.mission_id] ?? "";
        const delta = typeof ev.payload?.text === "string" ? ev.payload.text : "";
        return {
          liveTextByMission: { ...st.liveTextByMission, [ev.mission_id]: prevTxt + delta },
        };
      }
      const prevMission = st.liveEventsByMission[ev.mission_id] ?? EMPTY_EVENTS;
      return {
        liveEvents: [...st.liveEvents.slice(-199), ev],
        liveEventsByMission: {
          ...st.liveEventsByMission,
          [ev.mission_id]: [...prevMission.slice(-249), ev],
        },
      };
    }),
  setMissionEvents: (events) => set({ liveEvents: events }),
}));
