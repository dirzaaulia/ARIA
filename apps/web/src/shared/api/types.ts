import type { components } from "./generated/schema";

// Response shapes are generated from the backend OpenAPI document (npm run gen:api).
type Schemas = components["schemas"];
export type Workspace = Schemas["WorkspaceOut"];
export type Conversation = Schemas["ConversationOut"];
export type ConversationMessage = Schemas["ConversationMessageOut"];
export type FileTreeNode = Schemas["FileTreeNodeOut"];
export type Mission = Schemas["MissionOut"];
export type MissionEvent = Schemas["MissionEventOut"];
export type ChangedFile = Schemas["ChangedFileOut"];
export type DiffResponse = Schemas["DiffOut"];
export type MemoryHit = Schemas["MemoryHitOut"];
export type TurnResult = Schemas["TurnOut"];

export type ExecutionMode = "auto" | "direct" | "team" | "mission" | "orchestrator";
export type EnginePreference = "auto" | "acp" | "native";

export interface HostBrowseResponse {
  current: string;
  parent: string;
  home: string;
  entries: Array<{ name: string; path: string; is_git_repo: boolean }>;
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
    block_reason?: string;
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
  routing_policy?: RoutingPolicy;
}

export type RoutingPolicy = "hybrid_adaptive" | "smart_rank" | "round_robin" | "lowest_latency";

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
