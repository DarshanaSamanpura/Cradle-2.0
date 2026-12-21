import { useEffect, useRef, useState } from 'react'
import { Database, Plus, Search } from 'lucide-react'
import { useHippoStore } from '@/stores/hippoStore'

/**
 * Fabric picker — a search/select combo, not a plain <select>.
 *
 * The engine's own /fabrics listing endpoint can under-report what
 * actually exists (confirmed: a fabric with real, queryable data was
 * missing from GET /fabrics entirely). So beyond picking from the list,
 * this lets you type any fabric name directly and load it — the
 * workaround for that upstream gap. A name that loads successfully is
 * remembered in the list for the rest of the session (see
 * hippoStore.setFabricName).
 */
export function FabricPicker() {
  const fabricName = useHippoStore(s => s.fabricName)
  const availableFabrics = useHippoStore(s => s.availableFabrics)
  const setFabricName = useHippoStore(s => s.setFabricName)

  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const containerRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    if (!open) return
    function onClickOutside(e: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false)
      }
    }
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === 'Escape') setOpen(false)
    }
    document.addEventListener('mousedown', onClickOutside)
    document.addEventListener('keydown', onKeyDown)
    return () => {
      document.removeEventListener('mousedown', onClickOutside)
      document.removeEventListener('keydown', onKeyDown)
    }
  }, [open])

  useEffect(() => {
    if (!open) return
    setQuery('')
    const id = requestAnimationFrame(() => inputRef.current?.focus())
    return () => cancelAnimationFrame(id)
  }, [open])

  const trimmedQuery = query.trim()
  const filtered = availableFabrics.filter(name =>
    name.toLowerCase().includes(trimmedQuery.toLowerCase())
  )
  const exactMatch = availableFabrics.some(name => name === trimmedQuery)

  function select(name: string) {
    setFabricName(name)
    setOpen(false)
  }

  return (
    <div ref={containerRef} className="relative">
      <button
        onClick={() => setOpen(o => !o)}
        className="w-full flex items-center gap-1.5 bg-zinc-800 text-zinc-300 text-xs border border-zinc-700 rounded px-2 py-1.5 outline-none hover:border-zinc-600 focus:border-zinc-500 transition-colors"
      >
        <Database size={12} className="text-zinc-500 flex-shrink-0" />
        <span className="flex-1 text-left truncate font-mono">{fabricName}</span>
        <Search size={12} className="text-zinc-500 flex-shrink-0" />
      </button>

      {open && (
        <div className="absolute left-0 right-0 mt-1 z-20 bg-zinc-900 border border-zinc-700 rounded shadow-xl overflow-hidden">
          <div className="p-1.5 border-b border-zinc-800">
            <input
              ref={inputRef}
              value={query}
              onChange={e => setQuery(e.target.value)}
              onKeyDown={e => { if (e.key === 'Enter' && trimmedQuery) select(trimmedQuery) }}
              placeholder="Search or type a fabric name..."
              className="w-full bg-zinc-800 border border-zinc-700 rounded px-2 py-1 text-xs text-zinc-200 font-mono outline-none focus:border-zinc-500"
            />
          </div>

          <div className="max-h-48 overflow-y-auto">
            {filtered.map(name => (
              <button
                key={name}
                onClick={() => select(name)}
                className={`w-full text-left px-2.5 py-1.5 text-xs font-mono truncate transition-colors ${
                  name === fabricName ? 'bg-zinc-800 text-zinc-100' : 'text-zinc-300 hover:bg-zinc-800/70'
                }`}
              >
                {name}
              </button>
            ))}
            {filtered.length === 0 && (
              <div className="px-2.5 py-2 text-[10px] text-zinc-600">
                {trimmedQuery ? 'No match in the known list.' : 'No fabrics listed by the engine yet.'}
              </div>
            )}
          </div>

          {trimmedQuery && !exactMatch && (
            <button
              onClick={() => select(trimmedQuery)}
              className="w-full flex items-center gap-1.5 px-2.5 py-1.5 text-xs text-emerald-400 hover:bg-zinc-800/70 border-t border-zinc-800 transition-colors"
            >
              <Plus size={12} />
              Load "{trimmedQuery}" — not in the list above
            </button>
          )}
        </div>
      )}
    </div>
  )
}
