import { useState, useMemo } from 'react'
import { useHippoStore } from '@/stores/hippoStore'
import { extractFromText, extractFromCSV, isCSV, type ExtractionResult } from '@/lib/ingest'
import { Sparkles, Check, Loader2, Plus } from 'lucide-react'

// Auto-assign colors to new types
const AUTO_COLORS = [
  '#3b82f6', '#22c55e', '#a855f7', '#06b6d4',
  '#f97316', '#ec4899', '#eab308', '#ef4444',
  '#8b5cf6', '#14b8a6', '#f43f5e', '#84cc16',
]

const API_KEY_STORAGE = 'hippo-claude-api-key'

export function IngestForm() {
  const nodes = useHippoStore(s => s.nodes)
  const ingestAction = useHippoStore(s => s.ingest)
  const refreshGraph = useHippoStore(s => s.refreshGraph)
  const refreshStats = useHippoStore(s => s.refreshStats)

  const [text, setText] = useState('')
  const [apiKey, setApiKey] = useState(() => localStorage.getItem(API_KEY_STORAGE) || '')
  const [showApiKey, setShowApiKey] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState<ExtractionResult | null>(null)
  const [committing, setCommitting] = useState(false)
  const [committed, setCommitted] = useState(false)

  // Track which items user wants to include
  const [includedConcepts, setIncludedConcepts] = useState<Set<string>>(new Set())
  const [includedRelationships, setIncludedRelationships] = useState<Set<string>>(new Set())

  // Detect unique types from extraction
  const extractedTypes = useMemo(() => {
    if (!result) return []
    const types = new Set<string>()
    for (const concept of result.concepts) {
      if (concept.type) types.add(concept.type.toUpperCase())
    }
    return [...types]
  }, [result])

  const saveApiKey = (key: string) => {
    setApiKey(key)
    if (key) localStorage.setItem(API_KEY_STORAGE, key)
    else localStorage.removeItem(API_KEY_STORAGE)
  }

  const handleExtract = async () => {
    if (!text.trim() || !apiKey) return
    setLoading(true)
    setError('')
    setResult(null)
    setCommitted(false)

    try {
      const existingConcepts = nodes.map(n => n.data.label)
      const isCsv = isCSV(text)
      const extracted = isCsv
        ? await extractFromCSV(text, apiKey, [], existingConcepts)
        : await extractFromText(text, apiKey, [], existingConcepts)
      setResult(extracted)
      // Include all by default
      setIncludedConcepts(new Set(extracted.concepts.map(c => c.label)))
      setIncludedRelationships(new Set(extracted.relationships.map(r => `${r.from}→${r.to}`)))
    } catch (e: any) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }

  const toggleConcept = (label: string) => {
    setIncludedConcepts(prev => {
      const next = new Set(prev)
      if (next.has(label)) next.delete(label)
      else next.add(label)
      return next
    })
  }

  const toggleRelationship = (key: string) => {
    setIncludedRelationships(prev => {
      const next = new Set(prev)
      if (next.has(key)) next.delete(key)
      else next.add(key)
      return next
    })
  }

  const handleCommit = async () => {
    if (!result) return
    setCommitting(true)
    setError('')

    try {
      // Convert extracted concepts to v3 ingest format
      const concepts = result.concepts
        .filter(c => includedConcepts.has(c.label))
        .map(concept => ({
          label: concept.label,
          type: concept.type || undefined,
          description: concept.description || undefined,
          tags: concept.tags.length > 0 ? concept.tags : undefined,
        }))

      if (concepts.length > 0) {
        await ingestAction(concepts)
      }

      await refreshGraph()
      await refreshStats()
      setCommitted(true)
    } catch (e: any) {
      setError(e.message)
    } finally {
      setCommitting(false)
    }
  }

  const clearResult = () => {
    setResult(null)
    setCommitted(false)
  }

  return (
    <div className="space-y-3">
      {/* API Key */}
      <div>
        <div className="flex items-center justify-between mb-1">
          <label className="text-xs text-zinc-400">Claude API Key</label>
          <button
            onClick={() => setShowApiKey(!showApiKey)}
            className="text-[10px] text-zinc-600 hover:text-zinc-400"
          >
            {showApiKey ? 'hide' : 'show'}
          </button>
        </div>
        <input
          className="w-full bg-zinc-800 border border-zinc-700 rounded px-2.5 py-1.5 text-sm text-zinc-200 focus:border-zinc-500 focus:outline-none font-mono"
          type={showApiKey ? 'text' : 'password'}
          placeholder="sk-ant-..."
          value={apiKey}
          onChange={e => saveApiKey(e.target.value)}
        />
      </div>

      {/* Text input */}
      {!result && (
        <>
          <div>
            <label className="text-xs text-zinc-400 mb-1 block">Paste text, code, or CSV</label>
            <textarea
              className="w-full bg-zinc-800 border border-zinc-700 rounded px-2.5 py-2 text-sm text-zinc-200 focus:border-zinc-500 focus:outline-none font-mono resize-none"
              rows={12}
              placeholder="Paste any content here:&#10;&#10;• Articles / documentation&#10;• Source code&#10;• CSV data (auto-detected)&#10;&#10;Claude will extract concepts, types, tags, and relationships."
              value={text}
              onChange={e => setText(e.target.value)}
            />
            <div className="flex justify-between text-[10px] text-zinc-600 mt-0.5">
              <span>
                {text && isCSV(text) ? (
                  <span className="text-cyan-400">CSV detected — will extract data patterns</span>
                ) : text ? 'Text mode' : ''}
              </span>
              <span>{text.length} chars</span>
            </div>
          </div>

          {error && <p className="text-xs text-red-400">{error}</p>}

          <button
            onClick={handleExtract}
            disabled={!text.trim() || !apiKey || loading}
            className="w-full bg-purple-800 hover:bg-purple-700 disabled:opacity-40 text-zinc-200 text-sm py-2 rounded transition-colors flex items-center justify-center gap-2"
          >
            {loading ? (
              <>
                <Loader2 size={14} className="animate-spin" />
                Extracting...
              </>
            ) : (
              <>
                <Sparkles size={14} />
                Extract with Claude
              </>
            )}
          </button>
        </>
      )}

      {/* Preview results */}
      {result && !committed && (
        <div className="space-y-3">
          <div className="flex items-center justify-between">
            <span className="text-xs text-zinc-400 font-medium">
              Extracted {result.concepts.length} concepts, {result.relationships.length} relationships
            </span>
            <button onClick={clearResult} className="text-[10px] text-zinc-600 hover:text-zinc-400">
              Back
            </button>
          </div>

          {/* New types that will be auto-registered */}
          {extractedTypes.length > 0 && (
            <div className="bg-purple-950/20 border border-purple-800/30 rounded p-2">
              <label className="text-[10px] text-purple-400 uppercase tracking-wider flex items-center gap-1">
                <Plus size={10} />
                New types to register ({extractedTypes.length})
              </label>
              <div className="flex flex-wrap gap-1 mt-1.5">
                {extractedTypes.map((typeName, i) => (
                  <span
                    key={typeName}
                    className="text-[10px] px-2 py-0.5 rounded-full border border-purple-600/50 text-purple-300 flex items-center gap-1"
                    style={{ backgroundColor: AUTO_COLORS[i % AUTO_COLORS.length] + '20' }}
                  >
                    <span
                      className="w-2 h-2 rounded-full"
                      style={{ backgroundColor: AUTO_COLORS[i % AUTO_COLORS.length] }}
                    />
                    {typeName}
                  </span>
                ))}
              </div>
              <p className="text-[9px] text-zinc-500 mt-1">Will be auto-registered on commit. You can change colors later in Types tab.</p>
            </div>
          )}

          {/* Concepts */}
          <div>
            <label className="text-[10px] text-zinc-500 uppercase tracking-wider">Concepts</label>
            <div className="mt-1 space-y-1 max-h-[200px] overflow-y-auto">
              {result.concepts.map(concept => {
                const included = includedConcepts.has(concept.label)
                const exists = nodes.some(n => n.data.label.toLowerCase() === concept.label.toLowerCase())
                const isNewType = concept.type && extractedTypes.includes(concept.type.toUpperCase())
                return (
                  <div
                    key={concept.label}
                    className={`rounded p-2 border text-xs cursor-pointer transition-colors ${
                      included
                        ? 'bg-zinc-800/70 border-zinc-700/50'
                        : 'bg-zinc-900/50 border-zinc-800/30 opacity-40'
                    }`}
                    onClick={() => toggleConcept(concept.label)}
                  >
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-1.5">
                        <div className={`w-3 h-3 rounded border flex items-center justify-center ${
                          included ? 'bg-emerald-800 border-emerald-600' : 'border-zinc-600'
                        }`}>
                          {included && <Check size={8} className="text-emerald-300" />}
                        </div>
                        <span className="text-zinc-200 font-medium">{concept.label}</span>
                        {exists && <span className="text-[9px] text-amber-500">(exists)</span>}
                      </div>
                      {concept.type && (
                        <span className={`text-[9px] px-1.5 py-0.5 rounded ${
                          isNewType
                            ? 'text-purple-300 bg-purple-900/40 border border-purple-700/50'
                            : 'text-zinc-500 bg-zinc-700/50'
                        }`}>
                          {concept.type}{isNewType && ' ✦'}
                        </span>
                      )}
                    </div>
                    {concept.description && (
                      <div className="text-[9px] text-zinc-500 mt-1 ml-5 leading-relaxed">{concept.description}</div>
                    )}
                    {concept.tags.length > 0 && (
                      <div className="flex flex-wrap gap-1 mt-1 ml-5">
                        {concept.tags.map(t => (
                          <span key={t} className="text-[9px] bg-emerald-900/30 text-emerald-400/70 px-1 rounded">{t}</span>
                        ))}
                      </div>
                    )}
                  </div>
                )
              })}
            </div>
          </div>

          {/* Relationships */}
          <div>
            <label className="text-[10px] text-zinc-500 uppercase tracking-wider">Relationships</label>
            <div className="mt-1 space-y-1 max-h-[200px] overflow-y-auto">
              {result.relationships.map(rel => {
                const key = `${rel.from}→${rel.to}`
                const included = includedRelationships.has(key)
                return (
                  <div
                    key={key}
                    className={`rounded p-2 border text-xs cursor-pointer transition-colors ${
                      included
                        ? 'bg-zinc-800/70 border-zinc-700/50'
                        : 'bg-zinc-900/50 border-zinc-800/30 opacity-40'
                    }`}
                    onClick={() => toggleRelationship(key)}
                  >
                    <div className="flex items-center gap-1.5">
                      <div className={`w-3 h-3 rounded border flex items-center justify-center flex-shrink-0 ${
                        included ? 'bg-emerald-800 border-emerald-600' : 'border-zinc-600'
                      }`}>
                        {included && <Check size={8} className="text-emerald-300" />}
                      </div>
                      <span className="text-zinc-300">{rel.from}</span>
                      <span className="text-zinc-600">→</span>
                      <span className="text-zinc-300">{rel.to}</span>
                      <span className={`ml-auto font-mono text-[10px] ${
                        rel.weight >= 0 ? 'text-emerald-400/70' : 'text-red-400/70'
                      }`}>
                        {rel.weight.toFixed(2)}
                      </span>
                    </div>
                    <div className="text-[10px] text-zinc-500 mt-0.5 ml-5">{rel.reason}</div>
                  </div>
                )
              })}
            </div>
          </div>

          {error && <p className="text-xs text-red-400">{error}</p>}

          <button
            onClick={handleCommit}
            disabled={committing || (includedConcepts.size === 0 && includedRelationships.size === 0)}
            className="w-full bg-emerald-800 hover:bg-emerald-700 disabled:opacity-40 text-zinc-200 text-sm py-2 rounded transition-colors flex items-center justify-center gap-2"
          >
            {committing ? (
              <>
                <Loader2 size={14} className="animate-spin" />
                Committing...
              </>
            ) : (
              <>
                <Check size={14} />
                Commit{extractedTypes.length > 0 ? ` ${extractedTypes.length} types,` : ''} {includedConcepts.size} concepts, {includedRelationships.size} links
              </>
            )}
          </button>
        </div>
      )}

      {/* Success */}
      {committed && (
        <div className="text-center py-4 space-y-2">
          <div className="text-2xl">✓</div>
          <p className="text-sm text-emerald-400">Ingested successfully!</p>
          <p className="text-xs text-zinc-500">
            Graph updated with new concepts and relationships.
          </p>
          <div className="flex gap-2 mt-3">
            <button
              onClick={() => { setResult(null); setCommitted(false); setText('') }}
              className="flex-1 bg-zinc-700 hover:bg-zinc-600 text-xs text-zinc-200 py-1.5 rounded"
            >
              Ingest More
            </button>
          </div>
        </div>
      )}
    </div>
  )
}
