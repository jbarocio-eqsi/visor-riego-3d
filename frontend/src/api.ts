import type { SprinklerSetting, SprinklerScope } from "./sprinklers";
import type { FeatureCollection } from "geojson";

export type Bounds = [number, number, number, number];

interface DesignVersion {
  version: number;
  filename: string;
  created_at: string;
  warnings: string[];
}

export interface Project {
  id: number;
  name: string;
  source: string | null;
  state: string;
  progress: number;
  error: string | null;
  epsg: number | null;
  bounds_wgs84: Bounds | null;
  assets: { ortho?: boolean; dsm?: boolean; dtm?: boolean };
  designs: DesignVersion[];
}

interface WebOdmProject {
  id: number;
  name: string;
  tasks: { id: string; name: string | null; status: number | null; images_count: number }[];
}

interface DesignImport {
  version: number;
  summary: Record<string, unknown>;
  warnings: string[];
}

async function request<T>(path: string, signal: AbortSignal, options?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, { ...options, signal });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const detail = body?.detail;
    throw new Error(typeof detail === "string" ? detail : `Error de la API (${response.status})`);
  }
  if (response.status === 204) return undefined as T;
  return response.json();
}

function jsonPost(body: object): RequestInit {
  return {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
}

export const api = {
  sprinklerTypes: (id: number, signal: AbortSignal) => request<SprinklerSetting[]>(`/projects/${id}/sprinkler-types`, signal),
  putSprinklerType: (id: number, setting: SprinklerSetting, signal: AbortSignal) =>
    request<SprinklerSetting>(`/projects/${id}/sprinkler-types`, signal, { ...jsonPost(setting), method: "PUT" }),
  deleteSprinklerType: (id: number, scope: SprinklerScope, key: string, signal: AbortSignal) =>
    request<void>(`/projects/${id}/sprinkler-types?${new URLSearchParams({ scope, key })}`, signal, { method: "DELETE" }),
  listProjects: (signal: AbortSignal) => request<Project[]>("/projects", signal),
  createProject: (name: string, signal: AbortSignal) =>
    request<Project>("/projects", signal, jsonPost({ name })),
  getProject: (id: number, signal: AbortSignal) => request<Project>(`/projects/${id}`, signal),
  uploadOrtho: (id: number, body: FormData, signal: AbortSignal) =>
    request<Project>(`/projects/${id}/ortho`, signal, { method: "POST", body }),
  uploadFlight: (id: number, body: FormData, signal: AbortSignal) =>
    request<Project>(`/projects/${id}/flight`, signal, { method: "POST", body }),
  webOdmProjects: (signal: AbortSignal) => request<WebOdmProject[]>("/webodm/projects", signal),
  linkTask: (id: number, webodm_project_id: number, webodm_task_id: string, signal: AbortSignal) =>
    request<Project>(`/projects/${id}/link`, signal, jsonPost({ webodm_project_id, webodm_task_id })),
  sync: (id: number, signal: AbortSignal) =>
    request<Project>(`/projects/${id}/sync`, signal, { method: "POST" }),
  importDesign: (id: number, body: FormData, signal: AbortSignal) =>
    request<DesignImport>(`/projects/${id}/designs`, signal, { method: "POST", body }),
  latestDesign: (id: number, signal: AbortSignal) =>
    request<FeatureCollection>(`/projects/${id}/designs/latest.geojson`, signal, { cache: "no-store" }),
};
