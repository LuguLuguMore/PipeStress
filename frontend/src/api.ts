import type {
  AnalysisResponse,
  ExampleEntry,
  HealthResponse,
  Material,
  PipeSection,
  PipingProject,
} from "./types";

const API_BASE = (
  import.meta.env.VITE_API_URL ??
  (window.location.port === "5173" ? "http://localhost:8000" : "")
).replace(/\/$/, "");

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
  });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const err = (await res.json()) as { detail?: string };
      if (err.detail) detail = err.detail;
    } catch {
      // ignore non-JSON body
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

export function fetchHealth(): Promise<HealthResponse> {
  return requestJson<HealthResponse>("/health");
}

export function fetchExamples(): Promise<ExampleEntry[]> {
  return requestJson<ExampleEntry[]>("/examples");
}

export function fetchSections(): Promise<PipeSection[]> {
  return requestJson<PipeSection[]>("/catalog/sections");
}

export function fetchMaterials(): Promise<Material[]> {
  return requestJson<Material[]>("/catalog/materials");
}

export function analyzeProject(
  project: PipingProject,
  solver: "linear" | "code_aster"
): Promise<AnalysisResponse> {
  return requestJson<AnalysisResponse>("/analyze", {
    method: "POST",
    body: JSON.stringify({
      project,
      solver,
      max_element_length: 0.5,
      bend_subdivisions: 8,
    }),
  });
}
