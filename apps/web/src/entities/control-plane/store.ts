import { create } from "zustand";
import type { MissionEvent } from "@/shared/api/types";

export type ControlTab = "stream" | "diff" | "approvals" | "context" | "fleet";

interface ControlPlaneState {
  activeWorkspaceId: string;
  selectedMissionId: string | null;
  activeTab: ControlTab;
  liveEvents: MissionEvent[];
  setWorkspace: (id: string) => void;
  setMission: (id: string | null) => void;
  setTab: (tab: ControlTab) => void;
  pushEvent: (ev: MissionEvent) => void;
  setMissionEvents: (events: MissionEvent[]) => void;
}

export const useControlStore = create<ControlPlaneState>((set) => ({
  activeWorkspaceId: "",
  selectedMissionId: null,
  activeTab: "stream",
  liveEvents: [],
  setWorkspace: (id) => set({ activeWorkspaceId: id }),
  setMission: (id) => set({ selectedMissionId: id }),
  setTab: (tab) => set({ activeTab: tab }),
  pushEvent: (ev) =>
    set((st) => ({
      liveEvents: [...st.liveEvents.slice(-199), ev],
    })),
  setMissionEvents: (events) => set({ liveEvents: events }),
}));
