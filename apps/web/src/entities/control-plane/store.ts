import { create } from "zustand";
import type { MissionEvent } from "@/shared/api/types";

export type ControlTab = "stream" | "diff" | "approvals" | "context" | "fleet";
export type CodeViewMode = "editor" | "diff";

interface ControlPlaneState {
  activeWorkspaceId: string;
  activeConversationId: string | null;
  selectedMissionId: string | null;
  activeFilePath: string | null;
  codeViewMode: CodeViewMode;
  activeTab: ControlTab;
  liveEvents: MissionEvent[];
  setWorkspace: (id: string) => void;
  setConversation: (wsId: string, convId: string | null) => void;
  setMission: (id: string | null) => void;
  openFileInEditor: (filePath: string) => void;
  setCodeViewMode: (mode: CodeViewMode) => void;
  setTab: (tab: ControlTab) => void;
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
  liveEvents: [],
  setWorkspace: (id) => set({ activeWorkspaceId: id }),
  setConversation: (wsId, convId) =>
    set({ activeWorkspaceId: wsId, activeConversationId: convId, activeTab: "stream" }),
  setMission: (id) => set({ selectedMissionId: id }),
  openFileInEditor: (filePath) =>
    set({ activeFilePath: filePath, codeViewMode: "editor", activeTab: "diff" }),
  setCodeViewMode: (mode) => set({ codeViewMode: mode }),
  setTab: (tab) => set({ activeTab: tab }),
  pushEvent: (ev) => set((st) => ({ liveEvents: [...st.liveEvents.slice(-199), ev] })),
  setMissionEvents: (events) => set({ liveEvents: events }),
}));
