import {
  forceSimulation,
  forceLink,
  forceManyBody,
  forceCenter,
  forceCollide,
  type SimulationNodeDatum,
  type SimulationLinkDatum,
} from 'd3-force'
import type { Node, Edge } from '@xyflow/react'
import type { ConceptData, EdgeData } from '@/types/hippo'
import { nodeSize } from './utils'

interface SimNode extends SimulationNodeDatum {
  id: string
}

interface SimLink extends SimulationLinkDatum<SimNode> {
  id: string
}

export interface ConceptNodeData {
  [key: string]: unknown
  label: string
  aliases: string[]
  type: string | null
  description: string | null
  tags: string[]
  properties: Record<string, any>
  origin: 'MANUAL' | 'CRYSTALLIZED' | 'PROMOTED'
  activationCount: number
  activationThreshold: number
  temporalAnchor: { start: number; end: number; precision: string } | null
  memberships: string[]
}

export interface FabricEdgeData {
  [key: string]: unknown
  weight: number
  rlBias: number
  recency: number
  effectiveWeight: number
  traversalCount: number
  description: string | null
  edgeType?: string | null
  edgeStatus?: string | null
}

export function computeLayout(
  concepts: ConceptData[],
  edges: EdgeData[]
): { nodes: Node<ConceptNodeData>[]; edges: Edge<FabricEdgeData>[] } {
  if (concepts.length === 0) {
    return { nodes: [], edges: [] }
  }

  const conceptIds = new Set(concepts.map(c => c.id))

  // Build simulation nodes
  const simNodes: SimNode[] = concepts.map(c => ({ id: c.id }))

  // Build simulation links (only for edges where both endpoints exist)
  const simLinks: SimLink[] = edges
    .filter(e => conceptIds.has(e.fromId) && conceptIds.has(e.toId))
    .map(e => ({
      id: e.id,
      source: e.fromId,
      target: e.toId,
    }))

  // Run force simulation
  const simulation = forceSimulation<SimNode>(simNodes)
    .force('link', forceLink<SimNode, SimLink>(simLinks).id(d => d.id).distance(150))
    .force('charge', forceManyBody().strength(-300))
    .force('center', forceCenter(0, 0))
    .force('collide', forceCollide().radius(60))
    .stop()

  // Run 300 ticks synchronously
  for (let i = 0; i < 300; i++) {
    simulation.tick()
  }

  // Build concept lookup
  const conceptMap = new Map(concepts.map(c => [c.id, c]))

  // Convert to XYFlow nodes
  const flowNodes: Node<ConceptNodeData>[] = simNodes.map(sn => {
    const c = conceptMap.get(sn.id)!
    const size = nodeSize(c.activationCount)
    return {
      id: c.id,
      type: 'concept',
      position: { x: sn.x ?? 0, y: sn.y ?? 0 },
      data: {
        label: c.label,
        aliases: c.aliases,
        type: c.type,
        description: c.description,
        tags: c.tags,
        properties: c.properties || {},
        origin: c.origin,
        activationCount: c.activationCount,
        activationThreshold: c.activationThreshold,
        temporalAnchor: c.temporalAnchor || null,
        memberships: c.memberships,
      },
      style: { width: size, height: size },
    }
  })

  // Convert to XYFlow edges
  const flowEdges: Edge<FabricEdgeData>[] = edges
    .filter(e => conceptIds.has(e.fromId) && conceptIds.has(e.toId))
    .map(e => ({
      id: e.id,
      source: e.fromId,
      target: e.toId,
      type: 'fabric',
      data: {
        weight: e.weight,
        rlBias: e.rlBias,
        recency: e.recency,
        effectiveWeight: e.effectiveWeight,
        traversalCount: e.traversalCount,
        description: e.description,
        edgeType: e.edgeType ?? null,
        edgeStatus: e.edgeStatus ?? null,
      },
    }))

  return { nodes: flowNodes, edges: flowEdges }
}
