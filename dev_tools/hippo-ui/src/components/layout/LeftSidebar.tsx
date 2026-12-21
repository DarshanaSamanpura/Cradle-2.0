import { useState } from 'react'
import { Lightbulb, Sparkles, BookOpen, Search, Clock, FileText } from 'lucide-react'
import { useHippoStore } from '@/stores/hippoStore'
import { ThinkForm } from '@/components/forms/ThinkForm'
import { IngestForm } from '@/components/forms/IngestForm'
import { GenerateForm } from '@/components/forms/GenerateForm'
import { FabricPicker } from '@/components/layout/FabricPicker'

const tabs = [
  { id: 'ingest', label: 'Ingest', icon: Sparkles },
  { id: 'think', label: 'Think', icon: Lightbulb },
  { id: 'query', label: 'Query', icon: Search },
  { id: 'generate', label: 'Gen', icon: BookOpen },
] as const

type TabId = typeof tabs[number]['id']

function QueryForm() {
  const [question, setQuestion] = useState('')
  const [result, setResult] = useState<any>(null)
  const [loading, setLoading] = useState(false)
  const query = useHippoStore(s => s.query)

  const handleQuery = async () => {
    if (!question.trim()) return
    setLoading(true)
    try {
      const r = await query(question)
      setResult(r)
    } catch {}
    setLoading(false)
  }

  return (
    <div className="space-y-3">
      <div>
        <label className="text-xs text-zinc-400 mb-1 block">Ask a question</label>
        <textarea
          className="w-full bg-zinc-800 border border-zinc-700 rounded px-2.5 py-2 text-sm text-zinc-200 focus:border-zinc-500 focus:outline-none resize-none"
          rows={3}
          placeholder="What do you remember about..."
          value={question}
          onChange={e => setQuestion(e.target.value)}
          onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); handleQuery() }}}
        />
      </div>
      <button
        onClick={handleQuery}
        disabled={!question.trim() || loading}
        className="w-full bg-blue-800 hover:bg-blue-700 disabled:opacity-40 text-zinc-200 text-sm py-2 rounded transition-colors flex items-center justify-center gap-2"
      >
        <Search size={14} />
        {loading ? 'Querying...' : 'Query All Systems'}
      </button>
      {result && (
        <div className="space-y-2 text-xs">
          <div className="flex items-center gap-2 text-zinc-400">
            <span className="px-1.5 py-0.5 bg-zinc-800 rounded text-[10px]">{result.queryType}</span>
            <span>{result.hasResults ? 'Results found' : 'No results'}</span>
          </div>
          {result.facts?.length > 0 && (
            <div>
              <div className="text-[10px] text-zinc-500 uppercase tracking-wider flex items-center gap-1">
                <FileText size={10} /> Facts ({result.facts.length})
              </div>
              {result.facts.map((f: any, i: number) => (
                <div key={i} className="text-zinc-300 mt-0.5 ml-3">
                  <span className="text-zinc-500">{f.attribute}:</span> {f.value}
                </div>
              ))}
            </div>
          )}
          {result.timeline?.length > 0 && (
            <div>
              <div className="text-[10px] text-zinc-500 uppercase tracking-wider flex items-center gap-1">
                <Clock size={10} /> Timeline ({result.timeline.length})
              </div>
              {result.timeline.map((e: any, i: number) => (
                <div key={i} className="text-zinc-300 mt-0.5 ml-3">
                  <span className="text-zinc-500">{e.date}</span> {e.event}
                </div>
              ))}
            </div>
          )}
          {result.formatted && (
            <details className="mt-2">
              <summary className="text-[10px] text-zinc-500 cursor-pointer hover:text-zinc-400">Raw formatted output</summary>
              <pre className="mt-1 text-[10px] text-zinc-400 bg-zinc-800/50 p-2 rounded overflow-x-auto whitespace-pre-wrap">
                {result.formatted}
              </pre>
            </details>
          )}
        </div>
      )}
    </div>
  )
}

export function LeftSidebar() {
  const [activeTab, setActiveTab] = useState<TabId>('ingest')

  return (
    <div className="w-[300px] bg-zinc-900/50 border-r border-zinc-800 flex flex-col h-full">
      {/* Header */}
      <div className="px-3 py-2.5 border-b border-zinc-800 space-y-2">
        <h1 className="text-sm font-semibold text-zinc-200 flex items-center gap-1.5">
          <span className="text-base">🦛</span> HippoDb
        </h1>
        <FabricPicker />
      </div>

      {/* Tab bar */}
      <div className="flex border-b border-zinc-800">
        {tabs.map(tab => {
          const Icon = tab.icon
          return (
            <button
              key={tab.id}
              onClick={() => setActiveTab(tab.id)}
              className={`flex-1 flex flex-col items-center gap-0.5 py-2 text-[10px] transition-colors border-b-2 ${
                activeTab === tab.id
                  ? 'border-zinc-400 text-zinc-200'
                  : 'border-transparent text-zinc-500 hover:text-zinc-400'
              }`}
            >
              <Icon size={14} />
              {tab.label}
            </button>
          )
        })}
      </div>

      {/* Form content */}
      <div className="flex-1 overflow-y-auto p-3">
        {activeTab === 'ingest' && <IngestForm />}
        {activeTab === 'think' && <ThinkForm />}
        {activeTab === 'query' && <QueryForm />}
        {activeTab === 'generate' && <GenerateForm />}
      </div>
    </div>
  )
}
