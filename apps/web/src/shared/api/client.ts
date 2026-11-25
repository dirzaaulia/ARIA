import type {
  AgentFleetResponse,
  ApprovalItem,
  DiffResponse,
  ExecutionMode,
  MemoryHit,
  Mission,
  MissionEvent,
  OtelSpan,
  Workspace,
} from "./types";

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || `HTTP ${res.status}`);
  }
  return res.json() as Promise<T>;
}

export const ariaApi = {
  listWorkspaces: () => req<Workspace[]>("/api/workspaces"),
  registerWorkspace: (name: string, path: string) =>
    req<Workspace>("/api/workspaces", { method: "POST", body: JSON.stringify({ name, path }) }),
  listMissions: () => req<Mission[]>("/api/missions"),
  dispatchMission: (workspaceId: string, objective: string, mode: ExecutionMode) =>
    req<Mission>("/api/missions", {
      method: "POST",
      body: JSON.stringify({ workspace_id: workspaceId, objective, mode }),
    }),
  getMissionEvents: (missionId: string) => req<MissionEvent[]>(`/api/missions/${missionId}/events`),
  getMissionDiffs: (missionId: string, filePath?: string) => {
    const q = filePath ? `?file_path=${encodeURIComponent(filePath)}` : "";
    return req<DiffResponse>(`/api/missions/${missionId}/diffs${q}`);
  },
  getWorkspaceDiffs: (workspaceId: string, filePath?: string) => {
    const q = filePath ? `?file_path=${encodeURIComponent(filePath)}` : "";
    return req<DiffResponse>(`/api/workspaces/${workspaceId}/diffs${q}`);
  },
  mergeMission: (missionId: string, commitMessage: string) =>
    req<{ merged: boolean; error?: string; note?: string }>(`/api/missions/${missionId}/merge`, {
      method: "POST",
      body: JSON.stringify({ commit_message: commitMessage }),
    }),
  discardMission: (missionId: string) =>
    req<{ discarded: boolean }>(`/api/missions/${missionId}/discard`, { method: "POST" }),
  listApprovals: () => req<ApprovalItem[]>("/api/approvals"),
  resolveApproval: (id: string, approved: boolean, note = "") =>
    req<{ id: string; status: string }>(`/api/approvals/${id}/resolve`, {
      method: "POST",
      body: JSON.stringify({ approved, note }),
    }),
  getFleet: () => req<AgentFleetResponse>("/api/agents/fleet"),
  getSpans: (missionId?: string) =>
    req<OtelSpan[]>(`/api/observability/spans${missionId ? `?mission_id=${missionId}` : ""}`),
  searchMemory: (workspaceId: string, q: string) =>
    req<MemoryHit[]>(`/api/workspaces/${workspaceId}/memory?q=${encodeURIComponent(q)}`),
};

export function createEventSocket(onEvent: (ev: MissionEvent) => void): () => void {
  if (typeof window === "undefined") return () => {};
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  const explicit = process.env.NEXT_PUBLIC_WS_URL;
  const wsUrl = explicit || `${proto}//${window.location.host}/api/ws/events`;
  let closed = false;
  let ws: WebSocket | null = null;

  const connect = () => {
    if (closed) return;
    ws = new WebSocket(wsUrl);
    ws.onmessage = (msg) => {
      try {
        onEvent(JSON.parse(String(msg.data)) as MissionEvent);
      } catch {
        // ignore malformed frames
      }
    };
    ws.onclose = () => {
      if (!closed) setTimeout(connect, 2500);
    };
  };
  connect();
  return () => {
    closed = true;
    ws?.close();
  };
}
