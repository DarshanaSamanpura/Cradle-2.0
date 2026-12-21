import { useHippoStore } from '@/stores/hippoStore'
import { RotateCw } from 'lucide-react'
import { HIPPO_BASE_URL } from '@/api/hippo-client'

export function StatusBar() {
  const isConnected = useHippoStore(s => s.isConnected)
  const stats = useHippoStore(s => s.stats)
  const relayout = useHippoStore(s => s.relayout)

  return (
    <div className="h-7 bg-zinc-900 border-t border-zinc-800 flex items-center px-3 text-[11px] text-zinc-500 gap-4">
      <div className="flex items-center gap-1.5">
        <div className={`w-1.5 h-1.5 rounded-full ${isConnected ? 'bg-emerald-500' : 'bg-red-500'}`} />
        <span>{isConnected ? 'Connected' : 'Disconnected'}</span>
      </div>

      <span title="Set in hippo.config.ts at the project root">
        <span className="text-zinc-400">{HIPPO_BASE_URL}</span>
      </span>

      {stats && (
        <>
          <span>Fabric: <span className="text-zinc-400">{stats.name}</span></span>
          <span>Concepts: <span className="text-zinc-400">{stats.concepts}</span></span>
          <span>Edges: <span className="text-zinc-400">{stats.edges}</span></span>
          <span>Traversals: <span className="text-zinc-400">{stats.totalTraversals}</span></span>
          {stats.crystallizedConcepts > 0 && (
            <span>Crystallized: <span className="text-amber-400">{stats.crystallizedConcepts}</span></span>
          )}
          {stats.coActivationPairs > 0 && (
            <span title="Co-activation pairs / events">
              Co-act: <span className="text-zinc-400">{stats.coActivationPairs}/{stats.coActivationEvents}</span>
            </span>
          )}
          {stats.membershipGroups > 0 && (
            <span title="Membership groups / inter-group edges">
              Groups: <span className="text-zinc-400">{stats.membershipGroups}/{stats.interGroupEdges}</span>
            </span>
          )}
          {stats.signalRecords > 0 && (
            <span>Signals: <span className="text-zinc-400">{stats.signalRecords}</span></span>
          )}
        </>
      )}

      <div className="ml-auto">
        <button
          onClick={relayout}
          className="flex items-center gap-1 text-zinc-500 hover:text-zinc-300 transition-colors"
          title="Re-layout graph"
        >
          <RotateCw size={11} />
          <span>Re-layout</span>
        </button>
      </div>
    </div>
  )
}
