import Anthropic from '@anthropic-ai/sdk'
import type { ConceptData, EdgeData } from '@/types/hippo'

export interface GenerateOptions {
  /** Focus concept — if provided, only include concepts reachable from this */
  focus?: string
  /** Style of output */
  style: 'narrative' | 'analysis' | 'timeline' | 'briefing'
  /** Custom instruction */
  instruction?: string
}

interface GraphConcept {
  label: string
  type: string | null
  description: string | null
  tags: string[]
}

interface GraphEdge {
  from: string
  to: string
  weight: number
  description: string | null
}

function buildGraphContext(
  concepts: ConceptData[],
  edges: EdgeData[]
): { concepts: GraphConcept[]; edges: GraphEdge[] } {
  const conceptMap = new Map(concepts.map(c => [c.id, c]))

  const graphConcepts: GraphConcept[] = concepts.map(c => ({
    label: c.label,
    type: c.type,
    description: c.description,
    tags: c.tags,
  }))

  const graphEdges: GraphEdge[] = edges
    .map(e => {
      const from = conceptMap.get(e.fromId)
      const to = conceptMap.get(e.toId)
      if (!from || !to) return null
      return {
        from: from.label,
        to: to.label,
        weight: e.effectiveWeight,
        description: e.description,
      }
    })
    .filter((e): e is GraphEdge => e !== null)

  return { concepts: graphConcepts, edges: graphEdges }
}

const STYLE_INSTRUCTIONS: Record<string, string> = {
  narrative: `Write a compelling narrative that weaves together all the concepts and their relationships into a coherent story. Use the edge descriptions to explain how events/concepts connect. Follow the causal chain — stronger weighted edges represent stronger connections. Negative edges represent opposition or conflict. Make it read like a well-written article.`,
  analysis: `Write a structured analytical report. Identify the key causal chains, feedback loops, and critical relationships. Group related concepts. Highlight the strongest connections and explain the dynamics. Include an assessment of risks and opportunities visible in the graph.`,
  timeline: `Reconstruct a chronological timeline from the graph. Use the relationships and descriptions to determine temporal order. For each event/phase, explain what happened, what caused it, and what it led to. Format as a clear timeline with dates where inferable.`,
  briefing: `Write a concise executive briefing. Start with a one-paragraph summary. Then cover the key actors, events, causes, and consequences. Use bullet points for clarity. End with forward-looking implications visible in the graph.`,
}

export async function generateFromGraph(
  concepts: ConceptData[],
  edges: EdgeData[],
  apiKey: string,
  options: GenerateOptions
): Promise<string> {
  const client = new Anthropic({ apiKey, dangerouslyAllowBrowser: true })

  const graph = buildGraphContext(concepts, edges)

  const styleInstruction = options.instruction
    || STYLE_INSTRUCTIONS[options.style]
    || STYLE_INSTRUCTIONS.narrative

  const response = await client.messages.create({
    model: 'claude-sonnet-4-20250514',
    max_tokens: 4096,
    messages: [
      {
        role: 'user',
        content: `You are given a knowledge graph representing interconnected concepts. Your task is to reconstruct understanding from this graph and produce a well-written output.

## Graph Data

### Concepts (${graph.concepts.length})
${graph.concepts.map(c => {
  let line = `- **${c.label}**`
  if (c.type) line += ` [${c.type}]`
  if (c.description) line += `: ${c.description}`
  if (c.tags.length > 0) line += ` (tags: ${c.tags.join(', ')})`
  return line
}).join('\n')}

### Relationships (${graph.edges.length})
${graph.edges.map(e => {
  const strength = e.weight > 0.7 ? 'strong' : e.weight > 0.3 ? 'moderate' : e.weight > 0 ? 'weak' : e.weight > -0.3 ? 'weakly opposing' : e.weight > -0.7 ? 'opposing' : 'strongly opposing'
  let line = `- ${e.from} →(${strength}, ${e.weight.toFixed(1)})→ ${e.to}`
  if (e.description) line += `: ${e.description}`
  return line
}).join('\n')}

## Instructions

${styleInstruction}

${options.focus ? `Focus primarily on "${options.focus}" and its connections.` : 'Cover the entire graph.'}

Important:
- Use ONLY information from the graph. Do not add facts not present in the concepts or relationships.
- The edge weights indicate relationship strength: 1.0 = very strong, 0.5 = moderate, -1.0 = strong opposition/conflict.
- Edge descriptions explain WHY concepts are related — use these to build your narrative.
- Concept descriptions provide context — weave these in naturally.`
      }
    ]
  })

  const content = response.content[0]
  if (content.type !== 'text') {
    throw new Error('Unexpected response type from Claude')
  }

  return content.text
}
