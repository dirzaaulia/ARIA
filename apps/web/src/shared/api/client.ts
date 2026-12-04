import { getApiToken, isLocalDirectMode, req, resolveApiUrl } from "./http";
import { ariaOpsApi } from "./opsClient";
import {
  type AuthStatusResponse,
  type PasskeyItem,
  performPasskeyLogin,
  performPasskeyRegister,
} from "./webauthn";
import type {
  AcpProfileItem,
  AgentFleetResponse,
  ApprovalItem,
  Conversation,
  ConversationMessage,
  DiffResponse,
  EnginePreference,
  ExecutionMode,
  FileTreeNode,
  HostBrowseResponse,
  MemoryHit,
  Mission,
  MissionEvent,
  ModelDiscoveryResult,
  ModelQualificationResult,
  OtelSpan,
  RegisteredModelItem,
  SystemDiagnosis,
  Workspace,
} from "./types";

export {
  getApiBaseUrl,
  getApiToken,
  isAllowedLocalBase,
  isLocalDirectMode,
  registerAuthHandler,
  resolveApiUrl,
  setApiBaseUrl,
  setApiToken,
} from "./http";
export { createEventSocket, resolveWsUrl } from "./ws";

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
    const tok = getApiToken();
    const res = await fetch(resolveApiUrl("/api/voice/synthesize"), {
      method: "POST",
      credentials: isLocalDirectMode() ? "omit" : "include",
      headers: {
        "Content-Type": "application/json",
        ...(tok ? { Authorization: `Bearer ${tok}` } : {}),
      },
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
  sendTurn: (conversationId: string, prompt: string, mode: ExecutionMode, engine: EnginePreference = "auto") =>
    req<{ mission_id: string; conversation_id: string; conversation_title: string }>(
      `/api/conversations/${conversationId}/turns`,
      { method: "POST", body: JSON.stringify({ prompt, mode, engine }) }
    ),
  compactConversation: (conversationId: string) =>
    req<{ compacted: boolean; source_messages: number; summary: string }>(
      `/api/conversations/${conversationId}/compact`,
      { method: "POST" }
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
  diagnoseSystem: () => req<SystemDiagnosis>("/api/system/diagnose"),
  getLiveFreeModels: () => req<Record<string, string[]>>("/api/agents/fleet/models"),
  listModelRegistry: (opts?: { status?: string; gateway?: string }) => {
    const params = new URLSearchParams();
    if (opts?.status) params.set("status", opts.status);
    if (opts?.gateway) params.set("gateway", opts.gateway);
    const qs = params.toString();
    return req<RegisteredModelItem[]>(`/api/agents/fleet/registry${qs ? `?${qs}` : ""}`);
  },
  discoverModels: () => req<ModelDiscoveryResult>("/api/agents/fleet/discover", { method: "POST" }),
  qualifyModel: (registryId: string) =>
    req<ModelQualificationResult>("/api/agents/fleet/qualify", {
      method: "POST",
      body: JSON.stringify({ registry_id: registryId }),
    }),
  listAcpProfiles: () => req<AcpProfileItem[]>("/api/agents/fleet/acp-profiles"),
  upsertAcpProfile: (payload: {
    id: string;
    label: string;
    tier: "pro" | "plus" | "standard";
    app_data_dir: string;
  }) =>
    req<AcpProfileItem>("/api/agents/fleet/acp-profiles", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  patchAcpProfile: (profileId: string, payload: { enabled?: boolean; tier?: "pro" | "plus" | "standard" }) =>
    req<AcpProfileItem>(`/api/agents/fleet/acp-profiles/${encodeURIComponent(profileId)}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  activateAcpProfile: (profileId: string) =>
    req<AcpProfileItem>(`/api/agents/fleet/acp-profiles/${encodeURIComponent(profileId)}/activate`, {
      method: "POST",
    }),
  resetAcpProfile: (profileId: string) =>
    req<AcpProfileItem>(`/api/agents/fleet/acp-profiles/${encodeURIComponent(profileId)}/reset`, {
      method: "POST",
    }),
  deleteAcpProfile: (profileId: string) =>
    req<{ deleted: boolean; id: string }>(`/api/agents/fleet/acp-profiles/${encodeURIComponent(profileId)}`, {
      method: "DELETE",
    }),
  loginWithSession: (opts: { token?: string; magic_code?: string }) =>
    req<{ authenticated: boolean }>("/api/auth/session", {
      method: "POST",
      body: JSON.stringify(opts),
    }),
  authStatus: () => req<AuthStatusResponse>("/api/auth/status"),
  listPasskeys: () => req<PasskeyItem[]>("/api/auth/passkeys"),
  loginWithPasskey: () => performPasskeyLogin(),
  registerPasskey: (label: string) => performPasskeyRegister(label),
  deletePasskey: (credId: string) =>
    req<{ deleted: boolean }>(`/api/auth/passkeys/${encodeURIComponent(credId)}`, { method: "DELETE" }),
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
  ...ariaOpsApi,
};
