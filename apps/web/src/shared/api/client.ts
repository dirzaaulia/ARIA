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

let authHandler: (() => void) | null = null;

export function registerAuthHandler(fn: () => void): void {
  authHandler = fn;
}

export function getApiToken(): string {
  if (typeof window !== "undefined") {
    const stored = window.localStorage.getItem("aria_api_token");
    if (stored) return stored;
  }
  return process.env.NEXT_PUBLIC_ARIA_TOKEN ?? "";
}

export function setApiToken(token: string): void {
  if (typeof window === "undefined") return;
  const trimmed = token.trim();
  if (trimmed) {
    window.localStorage.setItem("aria_api_token", trimmed);
  } else {
    window.localStorage.removeItem("aria_api_token");
  }
}

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const token = getApiToken();
  const authHeaders: Record<string, string> = token ? { Authorization: `Bearer ${token}` } : {};
  const res = await fetch(path, {
    credentials: "include",
    ...init,
    headers: { "Content-Type": "application/json", ...authHeaders, ...(init?.headers ?? {}) },
  });
  if (!res.ok) {
    if (res.status === 401 && authHandler) {
      authHandler();
    }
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
  getWorkspaceTree: (
    workspaceId: string,
    opts?: { q?: string; subpath?: string; conversationId?: string | null }
  ) => {
    const params = new URLSearchParams();
    if (opts?.q) params.set("q", opts.q);
    if (opts?.subpath) params.set("subpath", opts.subpath);
    if (opts?.conversationId) params.set("conversation_id", opts.conversationId);
    const qs = params.toString();
    return req<FileTreeNode[]>(`/api/workspaces/${workspaceId}/tree${qs ? `?${qs}` : ""}`);
  },
  createFsEntry: (workspaceId: string, path: string, isDir: boolean, convId?: string | null) =>
    req<FileTreeNode>(
      `/api/workspaces/${workspaceId}/fs/create${convId ? `?conversation_id=${convId}` : ""}`,
      { method: "POST", body: JSON.stringify({ path, is_dir: isDir }) }
    ),
  renameFsEntry: (workspaceId: string, oldPath: string, newPath: string, convId?: string | null) =>
    req<FileTreeNode>(
      `/api/workspaces/${workspaceId}/fs/rename${convId ? `?conversation_id=${convId}` : ""}`,
      { method: "POST", body: JSON.stringify({ old_path: oldPath, new_path: newPath }) }
    ),
  synthesizeVoice: async (
    text: string,
    voice = "en-US-AvaMultilingualNeural",
    rate = "+0%"
  ): Promise<Blob> => {
    const res = await fetch("/api/voice/synthesize", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text, voice, rate }),
    });
    if (!res.ok) throw new Error((await res.text()) || `Voice HTTP ${res.status}`);
    return res.blob();
  },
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
  cancelMission: (missionId: string) =>
    req<{ id: string; status: string }>(`/api/missions/${missionId}/cancel`, { method: "POST" }),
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
  getLiveFreeModels: () => req<Record<string, string[]>>("/api/agents/fleet/models"),
  loginWithSession: (opts: { token?: string; magic_code?: string }) =>
    req<{ authenticated: boolean }>("/api/auth/session", {
      method: "POST",
      body: JSON.stringify(opts),
    }),
  logoutSession: () =>
    req<{ authenticated: boolean }>("/api/auth/session", { method: "DELETE" }),
  issueWsTicket: () => req<{ ticket: string; expires_in: number }>("/api/auth/ws-ticket", { method: "POST" }),
  getMcpServerTools: (serverName: string) =>
    req<Array<{ name: string; description: string }>>(
      `/api/agents/mcp/${encodeURIComponent(serverName)}/tools`
    ),
  getSpans: (missionId?: string) =>
    req<OtelSpan[]>(`/api/observability/spans${missionId ? `?mission_id=${missionId}` : ""}`),
  searchMemory: (workspaceId: string, q: string) =>
    req<MemoryHit[]>(`/api/workspaces/${workspaceId}/memory?q=${encodeURIComponent(q)}`),
};

export function resolveWsUrl(): string {
  const explicit = process.env.NEXT_PUBLIC_WS_URL;
  if (explicit) return explicit;
  if (typeof window === "undefined") return "";
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  if (window.location.port === "3000") {
    return `${proto}//${window.location.hostname}:8765/api/ws/events`;
  }
  return `${proto}//${window.location.host}/api/ws/events`;
}

export function createEventSocket(
  onEvent: (ev: MissionEvent) => void,
  onStatus?: (status: "connecting" | "connected" | "reconnecting") => void
): () => void {
  if (typeof window === "undefined") return () => {};
  const baseUrl = resolveWsUrl();
  let closed = false;
  let attempt = 0;
  let ws: WebSocket | null = null;
  let timer: ReturnType<typeof setTimeout> | null = null;

  const connect = async () => {
    if (closed) return;
    onStatus?.(attempt === 0 ? "connecting" : "reconnecting");
    let wsUrl = baseUrl;
    if (getApiToken()) {
      try {
        const { ticket } = await ariaApi.issueWsTicket();
        wsUrl = `${baseUrl}?ticket=${encodeURIComponent(ticket)}`;
      } catch {
        onStatus?.("reconnecting");
        const delay = Math.min(1000 * 2 ** attempt, 15000);
        attempt += 1;
        timer = setTimeout(() => void connect(), delay);
        return;
      }
    }
    if (closed) return;
    ws = new WebSocket(wsUrl);
    ws.onopen = () => {
      attempt = 0;
      onStatus?.("connected");
    };
    ws.onmessage = (msg) => {
      try {
        onEvent(JSON.parse(String(msg.data)) as MissionEvent);
      } catch {}
    };
    ws.onclose = () => {
      if (closed) return;
      onStatus?.("reconnecting");
      const delay = Math.min(1000 * 2 ** attempt, 15000);
      attempt += 1;
      timer = setTimeout(() => void connect(), delay);
    };
  };
  void connect();
  return () => {
    closed = true;
    if (timer) clearTimeout(timer);
    ws?.close();
  };
}
