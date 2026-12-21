import { useEffect } from 'react'
import { ReactFlowProvider } from '@xyflow/react'
import { useHippoStore } from '@/stores/hippoStore'
import { HIPPO_BASE_URL } from '@/api/hippo-client'
import { LeftSidebar } from '@/components/layout/LeftSidebar'
import { RightSidebar } from '@/components/layout/RightSidebar'
import { GraphCanvas } from '@/components/graph/GraphCanvas'
import { StatusBar } from '@/components/status/StatusBar'

export default function App() {
  const initialize = useHippoStore(s => s.initialize)
  const isConnected = useHippoStore(s => s.isConnected)
  const error = useHippoStore(s => s.error)

  useEffect(() => {
    initialize()

    // Retry connection every 3 seconds if disconnected
    const interval = setInterval(() => {
      if (!useHippoStore.getState().isConnected) {
        initialize()
      }
    }, 3000)

    return () => clearInterval(interval)
  }, [initialize])

  return (
    <ReactFlowProvider>
      <div className="h-screen flex flex-col">
        <div className="flex-1 flex overflow-hidden">
          <LeftSidebar />

          <div className="flex-1 relative">
            {!isConnected && (
              <div className="absolute inset-0 z-50 flex items-center justify-center bg-zinc-950/80 backdrop-blur-sm">
                <div className="text-center">
                  <div className="text-3xl mb-3">🦛</div>
                  <p className="text-sm text-zinc-400">Waiting for HippoDb server...</p>
                  <p className="text-xs text-zinc-600 mt-1">
                    {error || `Connecting to ${HIPPO_BASE_URL}`}
                  </p>
                  <div className="mt-3 w-6 h-6 border-2 border-zinc-600 border-t-zinc-300 rounded-full animate-spin mx-auto" />
                </div>
              </div>
            )}
            <GraphCanvas />
          </div>

          <RightSidebar />
        </div>

        <StatusBar />
      </div>
    </ReactFlowProvider>
  )
}
