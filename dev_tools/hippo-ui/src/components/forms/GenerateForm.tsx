import { useState } from 'react'
import { useHippoStore } from '@/stores/hippoStore'
import { generateFromGraph, type GenerateOptions } from '@/lib/generate'
import { BookOpen, Loader2, Copy, Check } from 'lucide-react'
import type { ConceptData } from '@/types/hippo'

const API_KEY_STORAGE = 'hippo-claude-api-key'

const STYLES = [
  { id: 'narrative', label: 'Narrative', desc: 'Compelling story weaving all concepts' },
  { id: 'analysis', label: 'Analysis', desc: 'Structured analytical report' },
  { id: 'timeline', label: 'Timeline', desc: 'Chronological reconstruction' },
  { id: 'briefing', label: 'Briefing', desc: 'Executive summary' },
] as const

export function GenerateForm() {
  const nodes = useHippoStore(s => s.nodes)
  const edges = useHippoStore(s => s.edges)

  const [apiKey] = useState(() => localStorage.getItem(API_KEY_STORAGE) || '')
  const [style, setStyle] = useState<string>('narrative')
  const [focus, setFocus] = useState('')
  const [instruction, setInstruction] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [output, setOutput] = useState('')
  const [copied, setCopied] = useState(false)

  const labels = nodes.map(n => n.data.label).sort()

  // Build ConceptData and EdgeData from store nodes/edges
  const conceptData = nodes.map(n => ({
    id: n.id,
    label: n.data.label,
    aliases: n.data.aliases,
    type: n.data.type,
    description: n.data.description,
    tags: n.data.tags,
    properties: n.data.properties || {},
    origin: n.data.origin as 'MANUAL' | 'CRYSTALLIZED',
    activationCount: n.data.activationCount,
    activationThreshold: n.data.activationThreshold,
    lastActivated: null,
    temporalAnchor: n.data.temporalAnchor as ConceptData['temporalAnchor'] ?? null,
    memberships: n.data.memberships,
  }))

  const edgeData = edges.map(e => ({
    id: e.id,
    fromId: e.source as string,
    toId: e.target as string,
    weight: e.data?.weight ?? 0,
    rlBias: e.data?.rlBias ?? 0,
    recency: e.data?.recency ?? 1,
    effectiveWeight: e.data?.effectiveWeight ?? 0,
    traversalCount: e.data?.traversalCount ?? 0,
    description: e.data?.description ?? null,
  }))

  const handleGenerate = async () => {
    if (!apiKey) {
      setError('API key required — set it in the Ingest tab')
      return
    }
    setLoading(true)
    setError('')
    setOutput('')

    try {
      const options: GenerateOptions = {
        style: style as any,
        focus: focus || undefined,
        instruction: instruction || undefined,
      }
      const text = await generateFromGraph(conceptData, edgeData, apiKey, options)
      setOutput(text)
    } catch (e: any) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }

  const copyToClipboard = () => {
    navigator.clipboard.writeText(output)
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }

  return (
    <div className="space-y-3">
      {!output ? (
        <>
          {/* Style selection */}
          <div>
            <label className="text-xs text-zinc-400 mb-1 block">Output style</label>
            <div className="space-y-1">
              {STYLES.map(s => (
                <button
                  key={s.id}
                  onClick={() => setStyle(s.id)}
                  className={`w-full text-left rounded p-2 border transition-colors ${
                    style === s.id
                      ? 'bg-purple-900/30 border-purple-700/50 text-zinc-200'
                      : 'bg-zinc-800/50 border-zinc-700/30 text-zinc-400 hover:border-zinc-600'
                  }`}
                >
                  <div className="text-xs font-medium">{s.label}</div>
                  <div className="text-[10px] text-zinc-500">{s.desc}</div>
                </button>
              ))}
            </div>
          </div>

          {/* Focus concept (optional) */}
          <div>
            <label className="text-xs text-zinc-400 mb-1 block">Focus on (optional)</label>
            <select
              className="w-full bg-zinc-800 border border-zinc-700 rounded px-2.5 py-1.5 text-sm text-zinc-200 focus:border-zinc-500 focus:outline-none"
              value={focus}
              onChange={e => setFocus(e.target.value)}
            >
              <option value="">Entire graph</option>
              {labels.map(l => (
                <option key={l} value={l}>{l}</option>
              ))}
            </select>
          </div>

          {/* Custom instruction (optional) */}
          <div>
            <label className="text-xs text-zinc-400 mb-1 block">Custom instruction (optional)</label>
            <textarea
              className="w-full bg-zinc-800 border border-zinc-700 rounded px-2.5 py-1.5 text-sm text-zinc-200 focus:border-zinc-500 focus:outline-none resize-none"
              rows={2}
              placeholder="e.g. Write from the perspective of an economist..."
              value={instruction}
              onChange={e => setInstruction(e.target.value)}
            />
          </div>

          <div className="text-[10px] text-zinc-600">
            Sending {nodes.length} concepts and {edges.length} edges to Claude
          </div>

          {error && <p className="text-xs text-red-400">{error}</p>}

          <button
            onClick={handleGenerate}
            disabled={loading || nodes.length === 0}
            className="w-full bg-purple-800 hover:bg-purple-700 disabled:opacity-40 text-zinc-200 text-sm py-2 rounded transition-colors flex items-center justify-center gap-2"
          >
            {loading ? (
              <>
                <Loader2 size={14} className="animate-spin" />
                Generating...
              </>
            ) : (
              <>
                <BookOpen size={14} />
                Generate from Graph
              </>
            )}
          </button>
        </>
      ) : (
        <>
          {/* Output */}
          <div className="flex items-center justify-between">
            <span className="text-xs text-zinc-400 font-medium">Generated Output</span>
            <div className="flex gap-2">
              <button
                onClick={copyToClipboard}
                className="flex items-center gap-1 text-[10px] text-zinc-500 hover:text-zinc-300"
              >
                {copied ? <Check size={11} /> : <Copy size={11} />}
                {copied ? 'Copied' : 'Copy'}
              </button>
              <button
                onClick={() => setOutput('')}
                className="text-[10px] text-zinc-500 hover:text-zinc-300"
              >
                Back
              </button>
            </div>
          </div>

          <div className="bg-zinc-800/50 border border-zinc-700/30 rounded p-3 max-h-[500px] overflow-y-auto">
            <div className="text-xs text-zinc-300 leading-relaxed whitespace-pre-wrap">
              {output}
            </div>
          </div>
        </>
      )}
    </div>
  )
}
