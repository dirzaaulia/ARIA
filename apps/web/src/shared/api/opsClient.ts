import { req } from "./http";
import type {
  AndroidDeviceItem,
  GitHubReposResponse,
  HfRadarItem,
  NativePickResponse,
  ScheduledMissionItem,
} from "./opsTypes";
import type { RegisteredModelItem, RoutingPolicy } from "./types";

export const ariaOpsApi = {
  toggleModel: (registryId: string, enabled: boolean) =>
    req<RegisteredModelItem>("/api/agents/fleet/registry/toggle", {
      method: "POST",
      body: JSON.stringify({ registry_id: registryId, enabled }),
    }),
  listSchedules: () => req<ScheduledMissionItem[]>("/api/schedules"),
  createSchedule: (payload: {
    name: string;
    workspace_id: string;
    prompt: string;
    cron_expr: string;
  }) =>
    req<ScheduledMissionItem>("/api/schedules", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  toggleSchedule: (id: string) =>
    req<ScheduledMissionItem>(`/api/schedules/${encodeURIComponent(id)}/toggle`, { method: "POST" }),
  runScheduleNow: (id: string) =>
    req<{ triggered: boolean; mission_id: string }>(
      `/api/schedules/${encodeURIComponent(id)}/run-now`,
      { method: "POST" }
    ),
  deleteSchedule: (id: string) =>
    req<{ deleted: boolean }>(`/api/schedules/${encodeURIComponent(id)}`, { method: "DELETE" }),
  listAndroidDevices: () =>
    req<{ adb_available: boolean; devices: AndroidDeviceItem[] }>("/api/android/devices"),
  pairWirelessDevice: (host_port: string, pairing_code: string) =>
    req<{ paired: boolean; output: string }>("/api/android/wireless/pair", {
      method: "POST",
      body: JSON.stringify({ host_port, pairing_code }),
    }),
  connectWirelessDevice: (host_port: string) =>
    req<{ connected: boolean; output: string }>("/api/android/wireless/connect", {
      method: "POST",
      body: JSON.stringify({ host_port }),
    }),
  createGitHubPR: (conversationId: string, title: string, body = "") =>
    req<{ created: boolean; branch: string; pr_url: string }>(
      `/api/conversations/${encodeURIComponent(conversationId)}/pr`,
      { method: "POST", body: JSON.stringify({ title, body }) }
    ),
  pickNativeFolder: () => req<NativePickResponse>("/api/workspaces/pick-folder", { method: "POST" }),
  listGitHubRepos: () => req<GitHubReposResponse>("/api/github/repos"),
  saveGitHubToken: (token: string) =>
    req<{ connected: boolean; username: string }>("/api/github/token", {
      method: "POST",
      body: JSON.stringify({ token }),
    }),
  getHfRadar: () => req<HfRadarItem[]>("/api/agents/fleet/hf-radar"),
  qualifyBatch: () =>
    req<{ discovered: number; probed: number; promoted_active: number }>("/api/agents/fleet/qualify-batch", {
      method: "POST",
    }),
  setRoutingPolicy: (policy: RoutingPolicy) =>
    req<{ routing_policy: RoutingPolicy }>("/api/agents/fleet/routing-policy", {
      method: "POST",
      body: JSON.stringify({ policy }),
    }),
};
