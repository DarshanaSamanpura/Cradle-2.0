import { useCallback, useMemo } from 'react'
import {
  ReactFlow,
  Background,
  Controls,
  BackgroundVariant,
  Panel,
  type NodeTypes,
  type EdgeTypes,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import { useHippoStore } from '@/stores/hippoStore'
import { ConceptNode } from './ConceptNode'
import { FabricEdge } from './FabricEdge'
import { GraphMiniMap } from './GraphMiniMap'
import { useViewportCulling } from '@/lib/useViewportCulling'
import { RefreshCw, Maximize2, XCircle, Brain, Clock, Layers } from 'lucide-react'

const nodeTypes: NodeTypes = {
  concept: ConceptNode as any,
}

const edgeTypes: EdgeTypes = {
  fabric: FabricEdge as any,
}

export function GraphCanvas() {
  const nodes = useHippoStore(s => s.nodes)
  const edges = useHippoStore(s => s.edges)
  const allNodes = useHippoStore(s => s.allNodes)
  const onNodesChange = useHippoStore(s => s.onNodesChange)
  const onEdgesChange = useHippoStore(s => s.onEdgesChange)
  const selectNode = useHippoStore(s => s.selectNode)
  const selectEdge = useHippoStore(s => s.selectEdge)
  const refreshGraph = useHippoStore(s => s.refreshGraph)
  const relayout = useHippoStore(s => s.relayout)
  const activatedNodeIds = useHippoStore(s => s.activatedNodeIds)
  const clearThinkHighlight = useHippoStore(s => s.clearThinkHighlight)

  const layerFilter = useHippoStore(s => s.layerFilter)
  const setLayerFilter = useHippoStore(s => s.setLayerFilter)

  // Viewport culling — only renders visible nodes
  useViewportCulling()

  const hasHighlight = activatedNodeIds.size > 0
  const onNodeClick = useCallback((_: any, node: any) => {
    selectNode(node.id)
  }, [selectNode])

  const onEdgeClick = useCallback((_: any, edge: any) => {
    selectEdge(edge.id)
  }, [selectEdge])

  const onPaneClick = useCallback(() => {
    selectNode(null)
    selectEdge(null)
  }, [selectNode, selectEdge])

  const defaultEdgeOptions = useMemo(() => ({
    type: 'fabric',
  }), [])

  return (
    <div className="w-full h-full">
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        edgeTypes={edgeTypes}
        onNodesChange={onNodesChange}
        onEdgesChange={onEdgesChange}
        onNodeClick={onNodeClick}
        onEdgeClick={onEdgeClick}
        onPaneClick={onPaneClick}
        defaultEdgeOptions={defaultEdgeOptions}
        fitView
        fitViewOptions={{ padding: 0.3 }}
        proOptions={{ hideAttribution: true }}
      >
        <Background variant={BackgroundVariant.Dots} gap={20} size={1} color="hsl(240 5% 12%)" />
        <Controls showInteractive={false} />

        {/* Custom SVG minimap showing ALL nodes */}
        <GraphMiniMap />

        {/* Node count indicator */}
        <Panel position="bottom-left">
          <div className="text-[10px] text-zinc-500 bg-zinc-900/80 px-2 py-1 rounded border border-zinc-700/50">
            {nodes.length} / {allNodes.length} nodes visible
          </div>
        </Panel>

        {/* Top-left: Layer filter */}
        <Panel position="top-left">
          <div className="flex bg-zinc-900/90 rounded border border-zinc-700/50 overflow-hidden">
            <button
              onClick={() => setLayerFilter('all')}
              className={`flex items-center gap-1 text-[11px] px-2.5 py-1.5 transition-colors ${
                layerFilter === 'all'
                  ? 'bg-zinc-700 text-zinc-100'
                  : 'text-zinc-400 hover:text-zinc-200 hover:bg-zinc-800'
              }`}
              title="Show all concepts"
            >
              <Layers size={12} />
              All
            </button>
            <button
              onClick={() => setLayerFilter('long_term')}
              className={`flex items-center gap-1 text-[11px] px-2.5 py-1.5 border-l border-zinc-700/50 transition-colors ${
                layerFilter === 'long_term'
                  ? 'bg-emerald-900/80 text-emerald-300'
                  : 'text-zinc-400 hover:text-emerald-300 hover:bg-zinc-800'
              }`}
              title="Long-term memory (facts, actions, curated)"
            >
              <Brain size={12} />
              Long-Term
            </button>
            <button
              onClick={() => setLayerFilter('short_term')}
              className={`flex items-center gap-1 text-[11px] px-2.5 py-1.5 border-l border-zinc-700/50 transition-colors ${
                layerFilter === 'short_term'
                  ? 'bg-amber-900/80 text-amber-300'
                  : 'text-zinc-400 hover:text-amber-300 hover:bg-zinc-800'
              }`}
              title="Short-term memory (conversations, ephemeral)"
            >
              <Clock size={12} />
              Short-Term
            </button>
          </div>
        </Panel>

        {/* Top-right toolbar */}
        <Panel position="top-right">
          <div className="flex gap-1.5">
            {hasHighlight && (
              <button
                onClick={clearThinkHighlight}
                className="flex items-center gap-1.5 bg-emerald-900/80 hover:bg-emerald-800 text-emerald-300 text-[11px] px-2.5 py-1.5 rounded border border-emerald-700/50 transition-colors"
                title="Clear think highlights"
              >
                <XCircle size={13} />
                Clear Highlight
              </button>
            )}
            <button
              onClick={async () => { await refreshGraph() }}
              className="flex items-center gap-1.5 bg-zinc-800/80 hover:bg-zinc-700 text-zinc-300 text-[11px] px-2.5 py-1.5 rounded border border-zinc-700/50 transition-colors"
              title="Refresh graph from server"
            >
              <RefreshCw size={13} />
              Refresh
            </button>
            <button
              onClick={relayout}
              className="flex items-center gap-1.5 bg-zinc-800/80 hover:bg-zinc-700 text-zinc-300 text-[11px] px-2.5 py-1.5 rounded border border-zinc-700/50 transition-colors"
              title="Re-run force layout"
            >
              <Maximize2 size={13} />
              Re-layout
            </button>
          </div>
        </Panel>

        {/* Arrow marker definition */}
        <svg>
          <defs>
            <marker
              id="arrowhead"
              viewBox="0 0 10 10"
              refX="10"
              refY="5"
              markerUnits="strokeWidth"
              markerWidth="5"
              markerHeight="4"
              orient="auto-start-reverse"
            >
              <path d="M 0 0 L 10 5 L 0 10 z" fill="hsl(240 5% 40%)" />
            </marker>
          </defs>
        </svg>
      </ReactFlow>
    </div>
  )
}
