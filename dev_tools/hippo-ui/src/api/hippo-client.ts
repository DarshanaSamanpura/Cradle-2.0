import type {
  GraphResponse,
  FabricStats,
  IngestRequest,
  IngestResult,
  QueryRequest,
  QueryResult,
  ThinkRequest,
  ThinkResponse,
  InspectResponse,
} from '@/types/hippo'

/** Configured HippoDb endpoint. Change it in hippo.config.ts at the project root. */
export const HIPPO_BASE_URL = import.meta.env.VITE_HIPPO_BASE_URL || 'http://localhost:7700'

const BASE_URL = HIPPO_BASE_URL

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE_URL}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ error: res.statusText }))
    throw new Error(err.error || `Request failed: ${res.status}`)
  }
  return res.json()
}

export const hippoClient = {
  // ── Health ─────────────────────────────────────────────
  health: () => request<{ status: string; engine: string }>('/health'),

  // ── Fabric management ──────────────────────────────────
  createFabric: (name: string) =>
    request<{ created: string }>('/fabrics', {
      method: 'POST',
      body: JSON.stringify({ name }),
    }),

  listFabrics: () =>
    request<{ fabrics: FabricStats[] }>('/fabrics'),

  stats: (name: string) =>
    request<FabricStats>(`/fabrics/${name}/stats`),

  // ── Primary write: three-system ingestion ──────────────
  ingest: (name: string, data: IngestRequest) =>
    request<IngestResult>(`/fabrics/${name}/ingest`, {
      method: 'POST',
      body: JSON.stringify(data),
    }),

  // ── Primary read: combined query router ────────────────
  query: (name: string, question: string) =>
    request<QueryResult>(`/fabrics/${name}/query`, {
      method: 'POST',
      body: JSON.stringify({ question }),
    }),

  // ── Core graph operations ──────────────────────────────
  think: (name: string, data: ThinkRequest) =>
    request<ThinkResponse>(`/fabrics/${name}/think`, {
      method: 'POST',
      body: JSON.stringify(data),
    }),

  graph: (name: string) =>
    request<GraphResponse>(`/fabrics/${name}/graph`),

  inspect: (name: string, concept: string) =>
    request<InspectResponse>(`/fabrics/${name}/inspect/${encodeURIComponent(concept)}`),

  // ── Three-system store queries ─────────────────────────
  timeline: (name: string, query?: string, limit = 50) => {
    const params = new URLSearchParams({ limit: String(limit) })
    if (query) params.set('q', query)
    return request<{ events: any[]; count: number }>(`/fabrics/${name}/timeline?${params}`)
  },

  facts: (name: string, query?: string) => {
    const params = query ? `?q=${encodeURIComponent(query)}` : ''
    return request<{ facts: any[]; count: number }>(`/fabrics/${name}/facts${params}`)
  },

  semanticSearch: (name: string, query: string, topK = 10) =>
    request<{ results: any[]; count: number }>(`/fabrics/${name}/semantic-search`, {
      method: 'POST',
      body: JSON.stringify({ query, topK }),
    }),

  buildSemanticIndex: (name: string) =>
    request<{ conceptsIndexed: number; elapsedMs: number }>(`/fabrics/${name}/semantic-index`, {
      method: 'POST',
    }),

  // ── Consolidation ──────────────────────────────────────
  consolidate: (name: string) =>
    request<any>(`/fabrics/${name}/consolidate`, { method: 'POST' }),

  promote: (name: string, label: string) =>
    request<any>(`/fabrics/${name}/promote`, {
      method: 'POST',
      body: JSON.stringify({ label }),
    }),

  // ── Debug / monitoring ─────────────────────────────────
  traces: (name: string, limit = 20) =>
    request<any>(`/fabrics/${name}/traces?limit=${limit}`),

  schemas: (name: string) =>
    request<any>(`/fabrics/${name}/schemas`),

  versions: (name: string, concept: string) =>
    request<any>(`/fabrics/${name}/versions/${encodeURIComponent(concept)}`),
}
