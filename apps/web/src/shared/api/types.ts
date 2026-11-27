export type ExecutionMode = "auto" | "direct" | "team" | "mission";

export interface Workspace {
  id: string;
  name: string;
  path: string;
  default_branch: string;
  stack: string;
  exists?: boolean;
}

export interface Conversation {
  id: string;
  workspace_id: string;
  title: string;
  worktree_path: string | null;
  worktree_branch: string | null;
  created_at: string;
  updated_at: string;
}

export interface ConversationMessage {
  seq: number;
  conversation_id: string;
  mission_id: string | null;
  role: "user" | "assistant" | string;
  content: string;
  metadata: Record<string, unknown>;
  created_at: string;
}

export interface HostBrowseResponse {
  current: string;
  parent: string;
  home: string;
  entries: Array<{ name: string; path: string; is_git_repo: boolean }>;
}

export interface FileTreeNode {
  path: string;
  name: string;
  is_dir: boolean;
  has_children?: boolean;
}

export interface Mission {
  id: string;
  workspace_id: string;
  conversation_id?: string | null;
  objective: string;
  mode: string;
  status: string;
  plan_steps: string[];
  active_roles: string[];
  worktree_path: string | null;
  worktree_branch: string | null;
  final_output: string;
  error: string | null;
  created_at: string;
  updated_at: string;
}

export interface MissionEvent {
  mission_id: string;
  kind: string;
  agent_role: string | null;
  payload: Record<string, unknown>;
  timestamp: string;
}

export interface ApprovalItem {
  id: string;
  mission_id: string;
  action_type: string;
  title: string;
  details: Record<string, unknown>;
  risk_level: string;
  status: string;
  created_at: string;
}

export interface ChangedFile {
  path: string;
  status: string;
}

export interface DiffResponse {
  files: ChangedFile[];
  active_diff: {
    file_path: string;
    original: string;
    modified: string;
  } | null;
}

export interface AgentFleetResponse {
  acp_agents: Array<{
    agent_id: string;
    display_name: string;
    protocol: string;
    roles: string[];
    available: boolean;
    notes: string;
  }>;
  llm_providers: Array<{
    id: string;
    name: string;
    model: string;
    configured: boolean;
    cost: string;
    circuit_state?: string;
    failures?: number;
    last_error: string | null;
  }>;
  mcp_servers?: Array<{
    name: string;
    command: string;
    args: string[];
    enabled: boolean;
  }>;
  toolchains: {
    android_cli: {
      available: boolean;
      binary?: string;
      output?: string;
      details?: string;
    };
  };
}

export interface OtelSpan {
  id: string;
  mission_id: string;
  name: string;
  status: string;
  duration_ms: number;
  attributes: Record<string, unknown>;
  created_at: string;
}

export interface MemoryHit {
  id: string;
  title: string;
  content: string;
  tags: string[];
  score: number;
}
