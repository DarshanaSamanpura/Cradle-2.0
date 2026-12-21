import { memo } from 'react'
import { Handle, Position, type NodeProps } from '@xyflow/react'
import type { ConceptNodeData } from '@/lib/graph-layout'
import { useHippoStore } from '@/stores/hippoStore'
import { nodeSize, DEFAULT_TYPE_COLOR } from '@/lib/utils'

function ConceptNodeComponent({ id, data, selected }: NodeProps) {
  const nodeData = data as unknown as ConceptNodeData
  const activatedNodeIds = useHippoStore(s => s.activatedNodeIds)
  const isActivated = activatedNodeIds.has(id)
  const isCrystallized = nodeData.origin === 'CRYSTALLIZED'
  const isPromoted = nodeData.origin === 'PROMOTED'
  const size = nodeSize(nodeData.activationCount)

  const typeColor = isCrystallized ? '#d97706' : isPromoted ? '#22c55e' : DEFAULT_TYPE_COLOR
  const aliases = nodeData.aliases ?? []
  const tooltip = aliases.length > 0
    ? `${nodeData.label}\nAliases: ${aliases.join(', ')}`
    : nodeData.label

  return (
    <div
      title={tooltip}
      className={`
        flex items-center justify-center rounded-full border-2 cursor-pointer
        transition-all duration-200 relative
        ${selected ? 'ring-2 ring-blue-400/30' : ''}
        ${isActivated ? 'ring-2 ring-emerald-400/40' : ''}
      `}
      style={{
        width: size,
        height: size,
        borderColor: isActivated ? '#34d399' : selected ? '#60a5fa' : typeColor,
        backgroundColor: isActivated ? 'rgba(6, 78, 59, 0.3)' : `${typeColor}15`,
      }}
    >
      <Handle type="target" position={Position.Top} className="!bg-zinc-500 !w-1.5 !h-1.5 !border-0" />
      <Handle type="source" position={Position.Bottom} className="!bg-zinc-500 !w-1.5 !h-1.5 !border-0" />

      <div className="text-center px-1 overflow-hidden">
        {nodeData.type && (
          <div
            className="text-[7px] uppercase tracking-wider font-semibold leading-tight"
            style={{ color: typeColor }}
          >
            {nodeData.type}
          </div>
        )}
        <div className="text-[10px] font-medium text-zinc-200 truncate leading-tight" style={{ maxWidth: size - 10 }}>
          {nodeData.label}
        </div>
        {nodeData.activationCount > 0 && (
          <div className="text-[8px] text-zinc-500 mt-0.5">
            {nodeData.activationCount}
          </div>
        )}
      </div>

      {isCrystallized && (
        <div className="absolute -top-1 -right-1 w-3 h-3 bg-amber-500 rounded-full flex items-center justify-center">
          <span className="text-[7px] text-black font-bold">C</span>
        </div>
      )}

      {nodeData.tags.length > 0 && (
        <div className="absolute -bottom-1 left-1/2 -translate-x-1/2 flex gap-0.5">
          {nodeData.tags.slice(0, 3).map(tag => (
            <div key={tag} className="bg-zinc-700/80 text-[6px] text-zinc-400 px-1 rounded-sm leading-tight">
              {tag}
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

export const ConceptNode = memo(ConceptNodeComponent)
