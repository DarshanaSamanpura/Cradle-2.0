import RBush from 'rbush'
import type { Node } from '@xyflow/react'

interface SpatialItem {
  minX: number
  minY: number
  maxX: number
  maxY: number
  nodeId: string
}

/**
 * R-tree spatial index over graph node positions.
 * Enables O(log n + k) viewport queries instead of O(n) full scan.
 */
export class NodeSpatialIndex {
  private tree = new RBush<SpatialItem>()
  private itemMap = new Map<string, SpatialItem>()

  /** Bulk-load all nodes. Call once after layout computation. */
  build(nodes: Node[]): void {
    const items: SpatialItem[] = nodes.map(n => {
      const w = (n.style?.width as number) ?? 40
      const h = (n.style?.height as number) ?? 40
      const item: SpatialItem = {
        minX: n.position.x,
        minY: n.position.y,
        maxX: n.position.x + w,
        maxY: n.position.y + h,
        nodeId: n.id,
      }
      return item
    })
    this.tree.clear()
    this.tree.load(items) // O(n) bulk insert
    this.itemMap.clear()
    for (const item of items) {
      this.itemMap.set(item.nodeId, item)
    }
  }

  /** Update a single node's position (e.g., after drag). */
  updateNode(nodeId: string, x: number, y: number, w = 40, h = 40): void {
    const old = this.itemMap.get(nodeId)
    if (old) this.tree.remove(old)
    const item: SpatialItem = {
      minX: x, minY: y,
      maxX: x + w, maxY: y + h,
      nodeId,
    }
    this.tree.insert(item)
    this.itemMap.set(nodeId, item)
  }

  /** Return node IDs whose bounding boxes intersect the given rect. */
  queryRect(minX: number, minY: number, maxX: number, maxY: number): Set<string> {
    const hits = this.tree.search({ minX, minY, maxX, maxY })
    return new Set(hits.map(h => h.nodeId))
  }

  get size(): number {
    return this.itemMap.size
  }
}
