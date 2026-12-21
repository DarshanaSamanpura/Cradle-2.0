import { useHippoStore } from '@/stores/hippoStore'

export function NodeInspector() {
  const selectedNodeId = useHippoStore(s => s.selectedNodeId)
  const nodes = useHippoStore(s => s.nodes)
  const inspectorData = useHippoStore(s => s.inspectorData)

  const node = nodes.find(n => n.id === selectedNodeId)
  if (!node) return null

  const data = node.data

  return (
    <div className="space-y-3">
      {/* Header */}
      <div>
        <h3 className="text-sm font-semibold text-zinc-200">{data.label}</h3>
        {data.type && (
          <span className="text-[10px] px-1.5 py-0.5 rounded bg-zinc-800 text-zinc-400 mt-1 inline-block">
            {data.type}
          </span>
        )}
      </div>

      {/* Description */}
      {data.description && (
        <div>
          <label className="text-[10px] text-zinc-500 uppercase tracking-wider">Description</label>
          <p className="text-xs text-zinc-300 mt-0.5">{data.description}</p>
        </div>
      )}

      {/* Aliases */}
      {data.aliases && data.aliases.length > 0 && (
        <div>
          <label className="text-[10px] text-zinc-500 uppercase tracking-wider">Aliases</label>
          <div className="flex flex-wrap gap-1 mt-1">
            {data.aliases.map(alias => (
              <span key={alias} className="text-[10px] bg-sky-900/30 text-sky-300/80 px-1.5 py-0.5 rounded">
                {alias}
              </span>
            ))}
          </div>
        </div>
      )}

      {/* Properties */}
      {data.properties && Object.keys(data.properties).length > 0 && (
        <div>
          <label className="text-[10px] text-zinc-500 uppercase tracking-wider">Properties</label>
          <div className="mt-1 space-y-0.5">
            {Object.entries(data.properties)
              .filter(([k]) => !k.startsWith('_'))
              .map(([key, value]) => (
                <div key={key} className="text-xs flex gap-2">
                  <span className="text-zinc-500">{key}:</span>
                  <span className="text-zinc-300">{String(value)}</span>
                </div>
              ))}
          </div>
        </div>
      )}

      {/* Tags */}
      {data.tags && data.tags.length > 0 && (
        <div>
          <label className="text-[10px] text-zinc-500 uppercase tracking-wider">Tags</label>
          <div className="flex flex-wrap gap-1 mt-1">
            {data.tags.map(tag => (
              <span key={tag} className="text-[10px] bg-emerald-900/30 text-emerald-400/70 px-1.5 py-0.5 rounded">
                {tag}
              </span>
            ))}
          </div>
        </div>
      )}

      {/* Stats */}
      <div className="grid grid-cols-2 gap-2">
        <div className="bg-zinc-800/50 rounded p-2">
          <div className="text-[10px] text-zinc-500">Activations</div>
          <div className="text-sm text-zinc-200 font-mono">{data.activationCount}</div>
        </div>
        <div className="bg-zinc-800/50 rounded p-2">
          <div className="text-[10px] text-zinc-500">Origin</div>
          <div className="text-sm text-zinc-200">{data.origin}</div>
        </div>
      </div>

      {/* Facts */}
      {inspectorData && inspectorData.facts && inspectorData.facts.length > 0 && (
        <div>
          <label className="text-[10px] text-zinc-500 uppercase tracking-wider">
            Facts ({inspectorData.facts.length})
          </label>
          <div className="mt-1 space-y-0.5 max-h-[160px] overflow-y-auto">
            {inspectorData.facts.map((f, i) => (
              <div key={i} className="text-xs flex gap-2">
                <span className="text-zinc-500 shrink-0">{f.attribute}:</span>
                <span className="text-zinc-300 break-words">{f.value}</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Timeline */}
      {inspectorData && inspectorData.timeline && inspectorData.timeline.length > 0 && (
        <div>
          <label className="text-[10px] text-zinc-500 uppercase tracking-wider">
            Timeline ({inspectorData.timeline.length})
          </label>
          <div className="mt-1 space-y-0.5 max-h-[160px] overflow-y-auto">
            {inspectorData.timeline.map((e, i) => (
              <div key={i} className="text-xs">
                <span className="text-zinc-500 font-mono mr-2">{e.date}</span>
                <span className="text-zinc-300">{e.event}</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Linked concepts */}
      {inspectorData && inspectorData.linked && inspectorData.linked.length > 0 && (
        <div>
          <label className="text-[10px] text-zinc-500 uppercase tracking-wider">
            Connections ({inspectorData.linked.length})
          </label>
          <div className="mt-1 space-y-1 max-h-[200px] overflow-y-auto">
            {inspectorData.linked.map((edge, i) => (
              <div key={i} className="bg-zinc-800/50 rounded p-1.5 text-xs flex items-center justify-between">
                <span className="text-zinc-300 truncate">{edge.label}</span>
                <span className="text-zinc-500 font-mono text-[10px] ml-2">
                  {edge.weight.toFixed(3)}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
