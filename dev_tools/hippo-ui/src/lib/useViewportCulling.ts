import { useEffect, useRef, useCallback } from 'react'
import { useReactFlow, useOnViewportChange } from '@xyflow/react'
import { useHippoStore } from '@/stores/hippoStore'

/** Render buffer: 50% of viewport on each side to prevent pop-in. */
const BUFFER_FACTOR = 0.5

/**
 * Viewport culling hook — renders only nodes visible in the current viewport.
 * Must be called inside <ReactFlowProvider>.
 */
export function useViewportCulling() {
  const { getViewport } = useReactFlow()
  const updateVisibleSet = useHippoStore(s => s.updateVisibleSet)
  const allNodes = useHippoStore(s => s.allNodes)

  const containerRef = useRef({ width: 1200, height: 800 })
  const rafRef = useRef<number | null>(null)
  const lastVisibleRef = useRef<Set<string>>(new Set())

  const recalculate = useCallback(() => {
    const spatialIndex = useHippoStore.getState().spatialIndex
    if (spatialIndex.size === 0) return

    const vp = getViewport()
    const { width, height } = containerRef.current
    const zoom = vp.zoom || 1

    // Convert screen rect to flow coordinates
    const flowLeft = (-vp.x) / zoom
    const flowTop = (-vp.y) / zoom
    const flowRight = flowLeft + width / zoom
    const flowBottom = flowTop + height / zoom

    // Expand by buffer to avoid pop-in during panning
    const bufX = (flowRight - flowLeft) * BUFFER_FACTOR
    const bufY = (flowBottom - flowTop) * BUFFER_FACTOR

    const visibleIds = spatialIndex.queryRect(
      flowLeft - bufX,
      flowTop - bufY,
      flowRight + bufX,
      flowBottom + bufY,
    )

    // Also include activated nodes (think highlighting) so paths are always fully visible
    const activated = useHippoStore.getState().activatedNodeIds
    for (const id of activated) {
      visibleIds.add(id)
    }

    // Also include selected node
    const selectedId = useHippoStore.getState().selectedNodeId
    if (selectedId) visibleIds.add(selectedId)

    // Only update if set actually changed
    const prev = lastVisibleRef.current
    if (visibleIds.size !== prev.size || ![...visibleIds].every(id => prev.has(id))) {
      lastVisibleRef.current = visibleIds
      updateVisibleSet(visibleIds)
    }
  }, [getViewport, updateVisibleSet])

  // Throttle via requestAnimationFrame
  const scheduleRecalc = useCallback(() => {
    if (rafRef.current !== null) return
    rafRef.current = requestAnimationFrame(() => {
      rafRef.current = null
      recalculate()
    })
  }, [recalculate])

  // Subscribe to viewport changes (pan, zoom, any direction)
  useOnViewportChange({
    onStart: scheduleRecalc,
    onChange: scheduleRecalc,
    onEnd: recalculate,
  })

  // Observe container resize
  useEffect(() => {
    const el = document.querySelector('.react-flow') as HTMLElement | null
    if (!el) return
    const ro = new ResizeObserver(([entry]) => {
      containerRef.current = {
        width: entry.contentRect.width,
        height: entry.contentRect.height,
      }
      scheduleRecalc()
    })
    ro.observe(el)
    return () => ro.disconnect()
  }, [scheduleRecalc])

  // Recalculate when spatial index changes (new data loaded)
  useEffect(() => {
    // Small delay to let fitView settle
    const timer = setTimeout(recalculate, 50)
    return () => clearTimeout(timer)
  }, [allNodes, recalculate])

  // Cleanup RAF on unmount
  useEffect(() => {
    return () => {
      if (rafRef.current !== null) cancelAnimationFrame(rafRef.current)
    }
  }, [])
}
