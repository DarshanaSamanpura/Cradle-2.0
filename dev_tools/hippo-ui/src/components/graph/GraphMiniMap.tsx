import { useMemo } from 'react'
import { Panel, useReactFlow } from '@xyflow/react'
import { useHippoStore } from '@/stores/hippoStore'

const MINIMAP_W = 160
const MINIMAP_H = 110
const PADDING = 8

/**
 * Custom SVG minimap that renders ALL nodes as dots,
 * not just the visible viewport subset.
 */
export function GraphMiniMap() {
  const allNodes = useHippoStore(s => s.allNodes)
  const activatedNodeIds = useHippoStore(s => s.activatedNodeIds)
  const { setCenter, getViewport } = useReactFlow()

  // Compute bounding box and scale
  const { bounds, scale } = useMemo(() => {
    if (allNodes.length === 0) {
      return { bounds: { minX: 0, minY: 0, maxX: 100, maxY: 100 }, scale: 1 }
    }
    let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity
    for (const n of allNodes) {
      if (n.position.x < minX) minX = n.position.x
      if (n.position.y < minY) minY = n.position.y
      if (n.position.x > maxX) maxX = n.position.x
      if (n.position.y > maxY) maxY = n.position.y
    }
    const rangeX = maxX - minX || 100
    const rangeY = maxY - minY || 100
    const s = Math.min(
      (MINIMAP_W - PADDING * 2) / rangeX,
      (MINIMAP_H - PADDING * 2) / rangeY,
    )
    return { bounds: { minX, minY, maxX, maxY }, scale: s }
  }, [allNodes])

  const handleClick = (e: React.MouseEvent<SVGSVGElement>) => {
    const rect = e.currentTarget.getBoundingClientRect()
    const x = (e.clientX - rect.left - PADDING) / scale + bounds.minX
    const y = (e.clientY - rect.top - PADDING) / scale + bounds.minY
    setCenter(x, y, { zoom: getViewport().zoom, duration: 300 })
  }

  if (allNodes.length === 0) return null

  return (
    <Panel position="bottom-right">
      <svg
        width={MINIMAP_W}
        height={MINIMAP_H}
        className="bg-zinc-900/90 border border-zinc-700/50 rounded cursor-crosshair"
        onClick={handleClick}
      >
        {allNodes.map(n => {
          const cx = PADDING + (n.position.x - bounds.minX) * scale
          const cy = PADDING + (n.position.y - bounds.minY) * scale
          const isActive = activatedNodeIds.has(n.id)
          return (
            <circle
              key={n.id}
              cx={cx}
              cy={cy}
              r={isActive ? 2.5 : 1.5}
              fill={
                isActive ? '#34d399'
                : n.data.origin === 'CRYSTALLIZED' ? '#d97706'
                : n.data.origin === 'PROMOTED' ? '#22c55e'
                : '#6b7280'
              }
              opacity={isActive ? 1 : 0.6}
            />
          )
        })}
      </svg>
    </Panel>
  )
}
