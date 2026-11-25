import type {
  AgentFleetResponse,
  ApprovalItem,
  Conversation,
  ConversationMessage,
  DiffResponse,
  ExecutionMode,
  FileTreeNode,
  HostBrowseResponse,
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
  browseHost: (path = "") =>
    req<HostBrowseResponse>(`/api/workspaces/browse${path ? `?path=${encodeURIComponent(path)}` : ""}`),
  registerWorkspace: (name: string, path: string) =>
    req<Workspace>("/api/workspaces", { method: "POST", body: JSON.stringify({ name, path }) }),
  cloneWorkspace: (repoUrl: string, targetParent: string, folderName = "", username = "", token = "") =>
    req<Workspace>("/api/workspaces/clone", {
      method: "POST",
      body: JSON.stringify({ repo_url: repoUrl, target_parent: targetParent, folder_name: folderName, username, token }),
    }),
  deleteWorkspace: (workspaceId: string) =>
    req<{ deleted: boolean }>(`/api/workspaces/${workspaceId}`, { method: "DELETE" }),
  getWorkspaceTree: (workspaceId: string, q = "") =>
    req<FileTreeNode[]>(`/api/workspaces/${workspaceId}/tree${q ? `?q=${encodeURIComponent(q)}` : ""}`),
  readFile: (workspaceId: string, filePath: string, convId?: string | null) =>
    req<{ file_path: string; content: string }>(
      `/api/workspaces/${workspaceId}/file?file_path=${encodeURIComponent(filePath)}${convId ? `&conversation_id=${convId}` : ""}`
    ),
  writeFile: (workspaceId: string, filePath: string, content: string, convId?: string | null) =>
    req<{ saved: boolean }>(
      `/api/workspaces/${workspaceId}/file${convId ? `?conversation_id=${convId}` : ""}`,
      { method: "POST", body: JSON.stringify({ file_path: filePath, content }) }
    ),

  listConversations: (workspaceId: string) =>
    req<Conversation[]>(`/api/workspaces/${workspaceId}/conversations`),
  createConversation: (workspaceId: string, title = "New Thread") =>
    req<Conversation>(`/api/workspaces/${workspaceId}/conversations`, {
      method: "POST",
      body: JSON.stringify({ title }),
    }),
  renameConversation: (conversationId: string, title: string) =>
    req<Conversation>(`/api/conversations/${conversationId}`, {
      method: "PATCH",
      body: JSON.stringify({ title }),
    }),
  deleteConversation: (conversationId: string) =>
    req<{ deleted: boolean }>(`/api/conversations/${conversationId}`, { method: "DELETE" }),
  listMessages: (conversationId: string) =>
    req<ConversationMessage[]>(`/api/conversations/${conversationId}/messages`),
  sendTurn: (conversationId: string, prompt: string, mode: ExecutionMode) =>
    req<{ mission_id: string; conversation_id: string; conversation_title: string }>(
      `/api/conversations/${conversationId}/turns`,
      { method: "POST", body: JSON.stringify({ prompt, mode }) }
    ),
  getConversationDiffs: (conversationId: string, filePath?: string) =>
    req<DiffResponse>(
      `/api/conversations/${conversationId}/diffs${filePath ? `?file_path=${encodeURIComponent(filePath)}` : ""}`
    ),
  mergeConversation: (conversationId: string, commitMessage: string) =>
    req<{ merged: boolean; error?: string; note?: string }>(`/api/conversations/${conversationId}/merge`, {
      method: "POST",
      body: JSON.stringify({ commit_message: commitMessage }),
    }),
  discardConversation: (conversationId: string) =>
    req<{ discarded: boolean }>(`/api/conversations/${conversationId}/discard`, { method: "POST" }),

  listMissions: () => req<Mission[]>("/api/missions"),
  getMissionEvents: (missionId: string) => req<MissionEvent[]>(`/api/missions/${missionId}/events`),
  getWorkspaceDiffs: (workspaceId: string, filePath?: string) =>
    req<DiffResponse>(
      `/api/workspaces/${workspaceId}/diffs${filePath ? `?file_path=${encodeURIComponent(filePath)}` : ""}`
    ),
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
      } catch {}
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
