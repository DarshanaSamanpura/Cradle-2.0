import { useHippoStore } from '@/stores/hippoStore'

export function EdgeInspector() {
  const selectedEdgeId = useHippoStore(s => s.selectedEdgeId)
  const edges = useHippoStore(s => s.edges)
  const nodes = useHippoStore(s => s.nodes)

  const edge = edges.find(e => e.id === selectedEdgeId)
  if (!edge) return null

  const sourceNode = nodes.find(n => n.id === edge.source)
  const targetNode = nodes.find(n => n.id === edge.target)
  const data = edge.data

  return (
    <div className="space-y-3">
      <div>
        <h3 className="text-sm font-semibold text-zinc-200">Edge</h3>
        <div className="text-xs text-zinc-400 mt-1">
          <span className="text-zinc-300">{sourceNode?.data.label || '?'}</span>
          <span className="text-zinc-600 mx-1.5">-&gt;</span>
          <span className="text-zinc-300">{targetNode?.data.label || '?'}</span>
        </div>
        {(data?.edgeType || data?.edgeStatus) && (
          <div className="flex flex-wrap gap-1 mt-2">
            {data?.edgeType && (
              <span className="text-[10px] px-1.5 py-0.5 rounded bg-violet-900/30 text-violet-300 font-mono">
                {data.edgeType}
              </span>
            )}
            {data?.edgeStatus && (
              <span className="text-[10px] px-1.5 py-0.5 rounded bg-zinc-800 text-zinc-400 font-mono">
                {data.edgeStatus}
              </span>
            )}
          </div>
        )}
      </div>

      {data && (
        <div className="grid grid-cols-2 gap-2">
          <div className="bg-zinc-800/50 rounded p-2">
            <div className="text-[10px] text-zinc-500">Weight</div>
            <div className="text-sm text-zinc-200 font-mono">{data.weight?.toFixed(4)}</div>
          </div>
          <div className="bg-zinc-800/50 rounded p-2">
            <div className="text-[10px] text-zinc-500">Effective</div>
            <div className="text-sm text-zinc-200 font-mono">{data.effectiveWeight?.toFixed(4)}</div>
          </div>
          <div className="bg-zinc-800/50 rounded p-2">
            <div className="text-[10px] text-zinc-500">RL Bias</div>
            <div className="text-sm text-zinc-200 font-mono">{data.rlBias?.toFixed(4)}</div>
          </div>
          <div className="bg-zinc-800/50 rounded p-2">
            <div className="text-[10px] text-zinc-500">Recency</div>
            <div className="text-sm text-zinc-200 font-mono">{data.recency?.toFixed(4)}</div>
          </div>
          <div className="bg-zinc-800/50 rounded p-2">
            <div className="text-[10px] text-zinc-500">Traversals</div>
            <div className="text-sm text-zinc-200 font-mono">{data.traversalCount}</div>
          </div>
        </div>
      )}

      {data?.description && (
        <div>
          <label className="text-[10px] text-zinc-500 uppercase tracking-wider">Description</label>
          <p className="text-xs text-zinc-300 mt-0.5">{data.description}</p>
        </div>
      )}
    </div>
  )
}
