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
