import { memo } from 'react'
import { BaseEdge, getStraightPath, type EdgeProps } from '@xyflow/react'
import type { FabricEdgeData } from '@/lib/graph-layout'
import { useHippoStore } from '@/stores/hippoStore'
import { edgeColor, edgeTypeColor } from '@/lib/utils'

function FabricEdgeComponent({
  id,
  sourceX,
  sourceY,
  targetX,
  targetY,
  data,
  selected,
}: EdgeProps) {
  const edgeData = data as unknown as FabricEdgeData
  const activatedEdgeIds = useHippoStore(s => s.activatedEdgeIds)
  const isActivated = activatedEdgeIds.has(id)

  const [path, labelX, labelY] = getStraightPath({
    sourceX,
    sourceY,
    targetX,
    targetY,
  })

  const typeColor = edgeTypeColor(edgeData.edgeType)
  const color = isActivated
    ? '#34d399'
    : (typeColor ?? edgeColor(edgeData.effectiveWeight))
  const strokeWidth = Math.max(1, Math.min(4, Math.abs(edgeData.effectiveWeight) * 3))
  const opacity = isActivated ? 1 : (edgeData.edgeStatus === 'ARCHIVED' ? 0.25 : 0.6)

  return (
    <>
      <BaseEdge
        id={id}
        path={path}
        style={{
          stroke: color,
          strokeWidth: isActivated ? strokeWidth + 1 : strokeWidth,
          opacity,
          filter: isActivated ? 'drop-shadow(0 0 4px rgba(52, 211, 153, 0.5))' : undefined,
        }}
        markerEnd="url(#arrowhead)"
      />
      {selected && (
        <foreignObject
          x={labelX - 30}
          y={labelY - 10}
          width={60}
          height={20}
          className="pointer-events-none"
        >
          <div className="text-[9px] text-zinc-300 bg-zinc-800/90 rounded px-1 py-0.5 text-center border border-zinc-700">
            w: {edgeData.effectiveWeight.toFixed(3)}
          </div>
        </foreignObject>
      )}
    </>
  )
}

export const FabricEdge = memo(FabricEdgeComponent)
