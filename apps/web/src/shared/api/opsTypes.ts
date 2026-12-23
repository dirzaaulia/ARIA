export interface ScheduledMissionItem {
  id: string;
  name: string;
  workspace_id: string;
  prompt: string;
  cron_expr: string;
  mode: string;
  engine: string;
  enabled: boolean;
  last_status: string;
  last_run_at: string | null;
  next_run_at: string | null;
}

export interface AndroidDeviceItem {
  id: string;
  state: string;
  transport: "wireless" | "usb_or_emulator";
  detail: string;
}

export interface GitHubRepoItem {
  id: number;
  full_name: string;
  name: string;
  clone_url: string;
  private: boolean;
  default_branch: string;
  updated_at: string;
}

export interface GitHubReposResponse {
  connected: boolean;
  username: string;
  repos: GitHubRepoItem[];
}

export interface NativePickResponse {
  supported: boolean;
  cancelled: boolean;
  path: string | null;
  detail?: string;
}

export interface HfRadarItem {
  id: string;
  likes: number;
  downloads: number;
  family: string;
  zero_cost_routes: string[];
  available_zero_cost: boolean;
}
