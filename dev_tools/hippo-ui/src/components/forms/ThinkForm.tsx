import { useState } from 'react'
import { useHippoStore } from '@/stores/hippoStore'
import { Plus, X } from 'lucide-react'

export function ThinkForm() {
  const think = useHippoStore(s => s.think)
  const thinkResult = useHippoStore(s => s.thinkResult)
  const clearThinkHighlight = useHippoStore(s => s.clearThinkHighlight)
  const nodes = useHippoStore(s => s.nodes)
  const [about, setAbout] = useState('')
  const [contextInput, setContextInput] = useState('')
  const [context, setContext] = useState<string[]>([])
  const [selectedTypes, setSelectedTypes] = useState<string[]>([])
  const [selectedTags, setSelectedTags] = useState<string[]>([])
  const [steps, setSteps] = useState(3)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  // Collect all unique tags from existing nodes
  const allTags = [...new Set(nodes.flatMap(n => n.data.tags))].sort()

  const addContext = () => {
    const val = contextInput.trim()
    if (val && !context.includes(val)) {
      setContext([...context, val])
      setContextInput('')
    }
  }

  const toggleType = (type: string) => {
    setSelectedTypes(prev =>
      prev.includes(type) ? prev.filter(t => t !== type) : [...prev, type]
    )
  }

  const toggleTag = (tag: string) => {
    setSelectedTags(prev =>
      prev.includes(tag) ? prev.filter(t => t !== tag) : [...prev, tag]
    )
  }

  const handleSubmit = async () => {
    if (!about.trim()) return
    setLoading(true)
    setError('')
    try {
      await think({
        about: about.trim(),
        context: context.length > 0 ? context : undefined,
        types: selectedTypes.length > 0 ? selectedTypes : undefined,
        tags: selectedTags.length > 0 ? selectedTags : undefined,
        steps,
      })
    } catch (e: any) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="space-y-3">
      <div>
        <label className="text-xs text-zinc-400 mb-1 block">Think about</label>
        <input
          className="w-full bg-zinc-800 border border-zinc-700 rounded px-2.5 py-1.5 text-sm text-zinc-200 focus:border-zinc-500 focus:outline-none"
          placeholder="e.g. performance issue"
          value={about}
          onChange={e => setAbout(e.target.value)}
          onKeyDown={e => e.key === 'Enter' && handleSubmit()}
        />
      </div>

      <div>
        <label className="text-xs text-zinc-400 mb-1 block">Context</label>
        <div className="flex gap-1">
          <input
            className="flex-1 bg-zinc-800 border border-zinc-700 rounded px-2.5 py-1.5 text-sm text-zinc-200 focus:border-zinc-500 focus:outline-none"
            placeholder="Add context..."
            value={contextInput}
            onChange={e => setContextInput(e.target.value)}
            onKeyDown={e => e.key === 'Enter' && addContext()}
          />
          <button onClick={addContext} className="px-2 bg-zinc-700 rounded hover:bg-zinc-600 text-zinc-300">
            <Plus size={14} />
          </button>
        </div>
        {context.length > 0 && (
          <div className="flex flex-wrap gap-1 mt-1.5">
            {context.map(c => (
              <span key={c} className="text-xs bg-purple-900/50 text-purple-300 px-2 py-0.5 rounded-full flex items-center gap-1">
                {c}
                <X size={10} className="cursor-pointer" onClick={() => setContext(context.filter(x => x !== c))} />
              </span>
            ))}
          </div>
        )}
      </div>

      {allTags.length > 0 && (
        <div>
          <label className="text-xs text-zinc-400 mb-1 block">Tag filter (boost matching tags)</label>
          <div className="flex flex-wrap gap-1">
            {allTags.map(tag => {
              const isSelected = selectedTags.includes(tag)
              return (
                <button
                  key={tag}
                  onClick={() => toggleTag(tag)}
                  className={`text-[10px] px-2 py-0.5 rounded-full border transition-colors ${
                    isSelected
                      ? 'bg-emerald-900/40 text-emerald-300 border-emerald-600'
                      : 'bg-zinc-800 text-zinc-500 border-zinc-700 hover:border-zinc-600'
                  }`}
                >
                  {tag}
                </button>
              )
            })}
          </div>
        </div>
      )}


      <div>
        <label className="text-xs text-zinc-400 mb-1 block">Steps: {steps}</label>
        <input
          type="range"
          min="1"
          max="10"
          step="1"
          value={steps}
          onChange={e => setSteps(parseInt(e.target.value))}
          className="w-full accent-zinc-400"
        />
      </div>

      {error && <p className="text-xs text-red-400">{error}</p>}

      <button
        onClick={handleSubmit}
        disabled={!about.trim() || loading}
        className="w-full bg-emerald-800 hover:bg-emerald-700 disabled:opacity-40 text-zinc-200 text-sm py-1.5 rounded transition-colors"
      >
        {loading ? 'Thinking...' : 'Think'}
      </button>

      {thinkResult && (
        <div className="mt-3 space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-xs text-zinc-400 font-medium">Results ({thinkResult.paths.length} paths)</span>
            <button onClick={clearThinkHighlight} className="text-[10px] text-zinc-500 hover:text-zinc-300">
              Clear
            </button>
          </div>
          {thinkResult.paths.map((path, i) => (
            <div key={i} className="bg-zinc-800/50 rounded p-2 border border-zinc-700/50">
              <div className="text-[10px] text-emerald-400 mb-1">
                Activation: {path.activation.toFixed(4)}
              </div>
              <div className="text-xs text-zinc-300">
                {path.concepts.join(' → ')}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
