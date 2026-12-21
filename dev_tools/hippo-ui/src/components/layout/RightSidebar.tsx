import { useHippoStore } from '@/stores/hippoStore'
import { NodeInspector } from '@/components/inspector/NodeInspector'
import { EdgeInspector } from '@/components/inspector/EdgeInspector'
import { Info } from 'lucide-react'

export function RightSidebar() {
  const selectedNodeId = useHippoStore(s => s.selectedNodeId)
  const selectedEdgeId = useHippoStore(s => s.selectedEdgeId)

  const hasSelection = selectedNodeId || selectedEdgeId

  return (
    <div className="w-[280px] bg-zinc-900/50 border-l border-zinc-800 flex flex-col h-full">
      <div className="px-3 py-2.5 border-b border-zinc-800">
        <h2 className="text-xs font-medium text-zinc-400 uppercase tracking-wider">Inspector</h2>
      </div>

      <div className="flex-1 overflow-y-auto p-3">
        {!hasSelection ? (
          <div className="flex flex-col items-center justify-center h-32 text-zinc-600">
            <Info size={20} />
            <p className="text-xs mt-2">Click a node or edge to inspect</p>
          </div>
        ) : (
          <>
            {selectedNodeId && <NodeInspector />}
            {selectedEdgeId && <EdgeInspector />}
          </>
        )}
      </div>
    </div>
  )
}
