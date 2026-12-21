export interface TemporalAnchor {
  start: number    // epoch millis
  end: number      // epoch millis (same as start for point-in-time)
  precision: 'YEAR' | 'QUARTER' | 'MONTH' | 'DAY' | 'EXACT'
}

export interface ConceptData {
  id: string
  label: string
  aliases: string[]
  type: string | null
  description: string | null
  tags: string[]
  properties: Record<string, any>
  origin: 'MANUAL' | 'CRYSTALLIZED' | 'PROMOTED'
  activationCount: number
  activationThreshold: number
  lastActivated: string | null
  temporalAnchor: TemporalAnchor | null
  memberships: string[]
}

export interface EdgeData {
  id: string
  fromId: string
  toId: string
  weight: number
  rlBias: number
  recency: number
  effectiveWeight: number
  traversalCount: number
  description: string | null
  edgeType?: string | null
  edgeStatus?: string | null
}

export interface GraphResponse {
  concepts: ConceptData[]
  edges: EdgeData[]
}

export interface FabricStats {
  name: string
  concepts: number
  crystallizedConcepts: number
  edges: number
  totalTraversals: number
  signalRecords: number
  coActivationPairs: number
  coActivationEvents: number
  membershipGroups: number
  interGroupEdges: number
}

// ── v3 Ingestion types ────────────────────────────────────

export interface IngestFactEntry {
  attribute: string
  value: string
}

export interface IngestTimelineEntry {
  date: string
  event: string
  detail?: string
  tags?: string[]
}

export interface IngestConceptEntry {
  label: string
  description?: string
  type?: string
  tags?: string[]
  facts?: IngestFactEntry[]
  timeline?: IngestTimelineEntry[]
}

export interface IngestRequest {
  concepts: IngestConceptEntry[]
}

export interface IngestResult {
  concept: string
  timelineEventsAdded: number
  factsSet: number
  factsSuperseded: number
  supersessions: { attribute: string; old: string; new: string }[]
}

// ── Query types ───────────────────────────────────────────

export interface QueryRequest {
  question: string
}

export interface QueryResult {
  question: string
  queryType: string
  formatted: string
  semanticHits: { label: string; score: number }[]
  facts: { attribute: string; value: string }[]
  timeline: { date: string; event: string }[]
  daysBetween?: number
  thinkPaths: number
  hasResults: boolean
}

// ── THINK types ───────────────────────────────────────────

export interface ThinkRequest {
  about: string
  context?: string[]
  types?: string[]
  tags?: string[]
  steps?: number
  maxResults?: number
  minActivation?: number
  temporalDirection?: 'FORWARD' | 'BACKWARD'
}

export interface ThinkPath {
  concepts: string[]
  activation: number
}

export interface ThinkResponse {
  start: string
  context: string[]
  paths: ThinkPath[]
  prompt: string
}

// ── Inspect types ─────────────────────────────────────────
// Shape matches HippoGraph.enrichConcept(): facts/timeline/linked,
// labels (not ids) for linked targets.

export interface InspectFact {
  attribute: string
  value: string
  updatedAt: string
  previousValue?: string
}

export interface InspectTimelineEvent {
  date: string
  event: string
  detail?: string
}

export interface InspectLinked {
  label: string
  type: string | null
  weight: number
  description: string
}

export interface InspectResponse {
  id: string
  label: string
  type: string | null
  description: string | null
  tags: string[]
  properties: Record<string, any>
  activationCount: number
  origin: string
  facts: InspectFact[]
  timeline: InspectTimelineEvent[]
  linked: InspectLinked[]
}
