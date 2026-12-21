import { create } from 'zustand'
import type { Node, Edge, OnNodesChange, OnEdgesChange } from '@xyflow/react'
import { applyNodeChanges, applyEdgeChanges } from '@xyflow/react'
import { hippoClient, HIPPO_BASE_URL } from '@/api/hippo-client'
import { computeLayout } from '@/lib/graph-layout'
import type { ConceptNodeData, FabricEdgeData } from '@/lib/graph-layout'
import { NodeSpatialIndex } from '@/lib/spatial-index'
import type {
  FabricStats,
  IngestConceptEntry,
  ThinkRequest,
  ThinkResponse,
  InspectResponse,
} from '@/types/hippo'

interface HippoState {
  // Connection
  fabricName: string
  availableFabrics: string[]
  isConnected: boolean
  stats: FabricStats | null

  // Full graph (not rendered directly — used by spatial index and minimap)
  allNodes: Node<ConceptNodeData>[]
  allEdges: Edge<FabricEdgeData>[]

  // Visible subset (what ReactFlow actually renders)
  nodes: Node<ConceptNodeData>[]
  edges: Edge<FabricEdgeData>[]

  // Spatial index for viewport culling
  spatialIndex: NodeSpatialIndex

  // Selection
  selectedNodeId: string | null
  selectedEdgeId: string | null
  inspectorData: InspectResponse | null

  // Think
  thinkResult: ThinkResponse | null
  activatedNodeIds: Set<string>
  activatedEdgeIds: Set<string>

  // Layer filter
  layerFilter: 'all' | 'long_term' | 'short_term'

  // Error
  error: string | null

  // Actions
  setLayerFilter: (filter: 'all' | 'long_term' | 'short_term') => void
  setFabricName: (name: string) => Promise<void>
  initialize: () => Promise<void>
  refreshGraph: () => Promise<void>
  refreshStats: () => Promise<void>
  ingest: (concepts: IngestConceptEntry[]) => Promise<void>
  think: (data: ThinkRequest) => Promise<void>
  query: (question: string) => Promise<any>
  selectNode: (id: string | null) => void
  selectEdge: (id: string | null) => void
  clearThinkHighlight: () => void
  relayout: () => void
  updateVisibleSet: (visibleNodeIds: Set<string>) => void

  // XYFlow
  onNodesChange: OnNodesChange
  onEdgesChange: OnEdgesChange
}

// Keep raw graph data for relayout and layer filtering
let rawConcepts: any[] = []
let rawEdges: any[] = []

// Adjacency map for fast edge filtering: nodeId -> edges touching that node
let edgesByNode = new Map<string, Edge<FabricEdgeData>[]>()

function buildEdgeIndex(edges: Edge<FabricEdgeData>[]) {
  edgesByNode = new Map()
  for (const edge of edges) {
    if (!edgesByNode.has(edge.source)) edgesByNode.set(edge.source, [])
    if (!edgesByNode.has(edge.target)) edgesByNode.set(edge.target, [])
    edgesByNode.get(edge.source)!.push(edge)
    edgesByNode.get(edge.target)!.push(edge)
  }
}

function applyLayout(
  concepts: any[],
  edges: any[],
  spatialIndex: NodeSpatialIndex,
): { allNodes: Node<ConceptNodeData>[]; allEdges: Edge<FabricEdgeData>[] } {
  const { nodes: allNodes, edges: allEdges } = computeLayout(concepts, edges)
  spatialIndex.build(allNodes)
  buildEdgeIndex(allEdges)
  return { allNodes, allEdges }
}

export const useHippoStore = create<HippoState>((set, get) => {
  const spatialIndex = new NodeSpatialIndex()

  return {
    fabricName: 'default',
    availableFabrics: [],
    isConnected: false,
    stats: null,
    allNodes: [],
    allEdges: [],
    nodes: [],
    edges: [],
    spatialIndex,
    selectedNodeId: null,
    selectedEdgeId: null,
    inspectorData: null,
    thinkResult: null,
    activatedNodeIds: new Set(),
    activatedEdgeIds: new Set(),
    layerFilter: 'all',
    error: null,

    updateVisibleSet: (visibleNodeIds: Set<string>) => {
      const { allNodes } = get()
      const visibleNodes = allNodes.filter(n => visibleNodeIds.has(n.id))

      // Use adjacency map for O(k * degree) edge filtering instead of O(E)
      const visibleEdges: Edge<FabricEdgeData>[] = []
      const seenEdges = new Set<string>()
      for (const nodeId of visibleNodeIds) {
        for (const edge of edgesByNode.get(nodeId) ?? []) {
          if (!seenEdges.has(edge.id) && visibleNodeIds.has(edge.source) && visibleNodeIds.has(edge.target)) {
            seenEdges.add(edge.id)
            visibleEdges.push(edge)
          }
        }
      }

      set({ nodes: visibleNodes, edges: visibleEdges })
    },

    setLayerFilter: (filter) => {
      set({ layerFilter: filter })
      if (rawConcepts.length > 0) {
        const filteredConcepts = filter === 'all'
          ? rawConcepts
          : rawConcepts.filter((c: any) => {
              const layer = c.properties?._layer
              if (filter === 'long_term') return layer === 'long_term' || !layer
              return layer === 'short_term'
            })
        const filteredConceptIds = new Set(filteredConcepts.map((c: any) => c.id))
        const filteredEdges = rawEdges.filter((e: any) =>
          filteredConceptIds.has(e.fromId) && filteredConceptIds.has(e.toId)
        )
        const { allNodes, allEdges } = applyLayout(filteredConcepts, filteredEdges, spatialIndex)
        // Show all initially, viewport hook will cull on next frame
        set({ allNodes, allEdges, nodes: allNodes, edges: allEdges, error: null })
      }
    },

    setFabricName: async (name: string) => {
      set({
        fabricName: name,
        selectedNodeId: null,
        selectedEdgeId: null,
        inspectorData: null,
        thinkResult: null,
        activatedNodeIds: new Set(),
        activatedEdgeIds: new Set(),
      })
      await get().refreshGraph()
      await get().refreshStats()

      // The engine's own /fabrics listing can under-report what actually
      // exists (confirmed against a live fabric that loaded fine directly
      // but was missing from GET /fabrics). So: any name that resolves
      // without error — whether picked from the list or typed directly —
      // gets remembered here for the rest of the session, regardless of
      // whether the engine's list ever mentions it.
      const { error, availableFabrics } = get()
      if (!error && !availableFabrics.includes(name)) {
        set({ availableFabrics: [...availableFabrics, name].sort() })
      }
    },

    initialize: async () => {
      try {
        await hippoClient.health()
        set({ isConnected: true, error: null })

        const { fabrics } = await hippoClient.listFabrics()
        const fabricNames = fabrics.map(f => f.name)
        set({ availableFabrics: fabricNames })

        const currentFabric = get().fabricName
        if (!fabricNames.includes(currentFabric) && fabricNames.length > 0) {
          set({ fabricName: fabricNames[0] })
        } else if (!fabricNames.includes(currentFabric)) {
          await hippoClient.createFabric(currentFabric)
          set({ availableFabrics: [...fabricNames, currentFabric] })
        }

        await get().refreshGraph()
        await get().refreshStats()
      } catch {
        set({ isConnected: false, error: `Cannot connect to HippoDb at ${HIPPO_BASE_URL}` })
      }
    },

    refreshGraph: async () => {
      try {
        const { fabricName } = get()
        const data = await hippoClient.graph(fabricName)
        rawConcepts = data.concepts
        rawEdges = data.edges
        const { allNodes, allEdges } = applyLayout(data.concepts, data.edges, spatialIndex)
        // Initially show all — viewport hook will cull on next frame
        set({ allNodes, allEdges, nodes: allNodes, edges: allEdges, error: null })
      } catch (e: any) {
        set({ error: e.message })
      }
    },

    refreshStats: async () => {
      try {
        const stats = await hippoClient.stats(get().fabricName)
        set({ stats })
      } catch {}
    },

    ingest: async (concepts) => {
      const { fabricName } = get()
      await hippoClient.ingest(fabricName, { concepts })
      await get().refreshGraph()
      await get().refreshStats()
    },

    think: async (data) => {
      const { fabricName, allNodes, allEdges } = get()
      const result = await hippoClient.think(fabricName, data)

      // Use allNodes for label mapping (not just visible subset)
      const labelToId = new Map<string, string>()
      for (const node of allNodes) {
        labelToId.set(node.data.label.toLowerCase(), node.id)
      }

      const activatedNodeIds = new Set<string>()
      for (const path of result.paths) {
        for (const concept of path.concepts) {
          const id = labelToId.get(concept.toLowerCase())
          if (id) activatedNodeIds.add(id)
        }
      }

      const activatedEdgeIds = new Set<string>()
      for (const path of result.paths) {
        for (let i = 0; i < path.concepts.length - 1; i++) {
          const fromId = labelToId.get(path.concepts[i].toLowerCase())
          const toId = labelToId.get(path.concepts[i + 1].toLowerCase())
          if (fromId && toId) {
            const matchingEdge = allEdges.find(e => e.source === fromId && e.target === toId)
            if (matchingEdge) activatedEdgeIds.add(matchingEdge.id)
          }
        }
      }

      set({ thinkResult: result, activatedNodeIds, activatedEdgeIds })
      await get().refreshGraph()
      await get().refreshStats()
    },

    query: async (question) => {
      const { fabricName } = get()
      return await hippoClient.query(fabricName, question)
    },

    selectNode: (id) => {
      set({ selectedNodeId: id, selectedEdgeId: null, inspectorData: null })
      if (id) {
        // Search allNodes (node might not be in visible subset)
        const node = get().allNodes.find(n => n.id === id)
        if (node) {
          hippoClient.inspect(get().fabricName, node.data.label)
            .then(data => set({ inspectorData: data }))
            .catch(() => {})
        }
      }
    },

    selectEdge: (id) => {
      set({ selectedEdgeId: id, selectedNodeId: null, inspectorData: null })
    },

    clearThinkHighlight: () => {
      set({ thinkResult: null, activatedNodeIds: new Set(), activatedEdgeIds: new Set() })
    },

    relayout: () => {
      if (rawConcepts.length > 0) {
        const { allNodes, allEdges } = applyLayout(rawConcepts, rawEdges, spatialIndex)
        set({ allNodes, allEdges, nodes: allNodes, edges: allEdges })
      }
    },

    onNodesChange: (changes) => {
      const updated = applyNodeChanges(changes, get().nodes) as Node<ConceptNodeData>[]
      set({ nodes: updated })

      // Also update allNodes and spatial index for dragged nodes
      for (const change of changes) {
        if (change.type === 'position' && change.position && change.id) {
          const { allNodes: currentAll } = get()
          const idx = currentAll.findIndex(n => n.id === change.id)
          if (idx >= 0) {
            const node = currentAll[idx]
            const updatedNode = { ...node, position: change.position }
            const newAll = [...currentAll]
            newAll[idx] = updatedNode
            set({ allNodes: newAll })
            const w = (node.style?.width as number) ?? 40
            const h = (node.style?.height as number) ?? 40
            spatialIndex.updateNode(change.id, change.position.x, change.position.y, w, h)
          }
        }
      }
    },

    onEdgesChange: (changes) => {
      set({ edges: applyEdgeChanges(changes, get().edges) as Edge<FabricEdgeData>[] })
    },
  }
})
