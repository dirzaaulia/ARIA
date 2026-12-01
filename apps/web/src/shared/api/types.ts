export type ExecutionMode = "auto" | "direct" | "team" | "mission";
export type EnginePreference = "auto" | "acp" | "native";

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
    tier?: string;
    model: string;
    configured: boolean;
    cost: string;
    circuit_state?: string;
    failures?: number;
    last_error: string | null;
    privacy_blocked?: boolean;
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
    android_studio?: {
      available: boolean;
      details?: string;
    };
  };
  privacy?: {
    work_privacy_mode: boolean;
    strict_local_only?: boolean;
    allowed_providers: string[];
    allowed_models: string[];
    protected_branches: string[];
    local_db_enforced: boolean;
  };
}

export interface AcpProfileItem {
  id: string;
  label: string;
  tier: "pro" | "plus" | "standard";
  app_data_dir: string;
  priority: number;
  enabled: boolean;
  status: "active" | "cooldown" | "auth_required" | "disabled";
  requests_count: number;
  consecutive_failures: number;
  cooldown_until: string | null;
  last_used_at: string | null;
  last_error: string | null;
  login_command: string;
  quota_health?: "healthy" | "low" | "exhausted" | "auth_required";
  soft_quota_limit?: number;
  usage_ratio?: number;
  quota_warning?: string | null;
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

export interface RegisteredModelItem {
  id: string;
  provider: string;
  gateway: string;
  model_id: string;
  display_name: string;
  upstream_model: string | null;
  access_type: string;
  authentication: string;
  trust_tier: "trusted" | "untrusted_stealth";
  capabilities: string[];
  context_window: number | null;
  max_output_tokens: number | null;
  quota: Record<string, unknown>;
  pricing: Record<string, number>;
  status: "discovered" | "unverified" | "tested" | "qualified" | "active" | "degraded" | "disabled" | "recheck";
  health_score: number;
  benchmark_score: number;
  category_scores: Record<string, number>;
  priority: number;
  discovery_source: string;
  last_verified: string | null;
  consecutive_failures: number;
  avg_latency_ms: number;
  cooldown_until: string | null;
}

export interface ModelDiscoveryResult {
  discovered_total: number;
  by_gateway: Record<string, number>;
}

export interface ModelQualificationResult {
  id: string;
  status: string;
  benchmark_score: number;
  category_scores?: Record<string, number>;
  avg_latency_ms?: number;
  error?: string;
}

export interface SystemDiagCheck {
  id: string;
  label: string;
  status: "ok" | "warn" | "opt" | "fail";
  detail: string;
  fix_cmd: string | null;
}

export interface SystemDiagnosis {
  os: string;
  hostname: string;
  python: string;
  work_privacy_mode: boolean;
  service_installed: boolean;
  database: { backend: string; ok: boolean; local_only: boolean };
  checks: SystemDiagCheck[];
  ready_score: number;
  summary: string;
}
