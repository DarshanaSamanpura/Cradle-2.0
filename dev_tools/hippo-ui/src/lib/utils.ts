import { type ClassValue, clsx } from 'clsx'
import { twMerge } from 'tailwind-merge'

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

/** Interpolate edge color based on effective weight: green (positive) to red (negative) */
export function edgeColor(effectiveWeight: number): string {
  if (effectiveWeight > 0) {
    const intensity = Math.min(effectiveWeight, 1)
    return `hsl(142, ${50 + intensity * 30}%, ${30 + intensity * 25}%)`
  } else if (effectiveWeight < 0) {
    const intensity = Math.min(Math.abs(effectiveWeight), 1)
    return `hsl(0, ${50 + intensity * 30}%, ${30 + intensity * 25}%)`
  }
  return 'hsl(240, 5%, 40%)'
}

/** Compute node size based on activation count (logarithmic) */
export function nodeSize(activationCount: number): number {
  return Math.max(40, 40 + Math.log2(1 + activationCount) * 12)
}

export const DEFAULT_TYPE_COLOR = '#52525b'

/** Color edges by semantic type. Falls back to weight-based gradient when undefined. */
const EDGE_TYPE_COLORS: Record<string, string> = {
  DUPLICATE_OF: '#ef4444',      // red — identity merge
  IDENTITY_OF: '#ef4444',
  ALIAS_OF: '#f97316',          // orange
  SIMILAR_TO: '#a855f7',        // purple — semantic similarity
  RELATED_TO: '#52525b',        // zinc — generic
  CO_OCCURS_WITH: '#3b82f6',    // blue — co-activation/co-mention
  IS_A: '#10b981',              // emerald — taxonomic
  PART_OF: '#14b8a6',           // teal — meronymy
  HAS_PART: '#14b8a6',
  CAUSES: '#eab308',            // yellow — causal
  CAUSED_BY: '#eab308',
  PRECEDES: '#06b6d4',          // cyan — temporal
  FOLLOWS: '#06b6d4',
  MENTIONED_BY: '#71717a',
  CONTRADICTS: '#dc2626',
}

export function edgeTypeColor(edgeType: string | null | undefined): string | null {
  if (!edgeType) return null
  return EDGE_TYPE_COLORS[edgeType] ?? null
}
