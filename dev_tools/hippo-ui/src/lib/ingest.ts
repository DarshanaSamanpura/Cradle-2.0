import Anthropic from '@anthropic-ai/sdk'
// ConceptTypeData removed in v3 — types param kept for API compat but unused

export interface ExtractedTemporal {
  start: number    // epoch millis
  end: number      // epoch millis
  precision: 'YEAR' | 'QUARTER' | 'MONTH' | 'DAY' | 'EXACT'
}

export interface ExtractedConcept {
  label: string
  type: string
  description: string
  tags: string[]
  aliases: string[]
  properties?: Record<string, any>
  temporalAnchor?: ExtractedTemporal
}

export interface ExtractedRelationship {
  from: string
  to: string
  weight: number
  reason: string
}

export interface ExtractionResult {
  concepts: ExtractedConcept[]
  relationships: ExtractedRelationship[]
}

/** Detect if input looks like CSV data */
export function isCSV(text: string): boolean {
  const lines = text.trim().split('\n')
  if (lines.length < 2) return false
  const headerCommas = (lines[0].match(/,/g) || []).length
  if (headerCommas < 1) return false
  // Check if at least half the lines have similar comma count
  let matching = 0
  for (let i = 1; i < Math.min(lines.length, 5); i++) {
    const commas = (lines[i].match(/,/g) || []).length
    if (Math.abs(commas - headerCommas) <= 1) matching++
  }
  return matching >= Math.min(lines.length - 1, 2)
}

function buildCommonPromptParts(
  existingTypes: any[],
  existingConcepts: string[]
) {
  const typeList = existingTypes.map(t => `${t.name}${t.description ? ` (${t.description})` : ''}`).join(', ')
  const existingList = existingConcepts.length > 0
    ? `\n\nExisting concepts in the database (reuse these labels if they match): ${existingConcepts.join(', ')}`
    : ''
  const typeInstruction = typeList
    ? `Reuse these existing types when they fit: ${typeList}. But if none fit well, create a new descriptive type.`
    : 'Choose any descriptive category.'

  return { typeList, existingList, typeInstruction }
}

function parseResponse(response: any): ExtractionResult {
  const content = response.content[0]
  if (content.type !== 'text') {
    throw new Error('Unexpected response type from Claude')
  }

  let jsonStr = content.text.trim()
  if (jsonStr.startsWith('```')) {
    jsonStr = jsonStr.replace(/^```(?:json)?\n?/, '').replace(/\n?```$/, '')
  }

  const result = JSON.parse(jsonStr) as ExtractionResult

  if (!Array.isArray(result.concepts) || !Array.isArray(result.relationships)) {
    throw new Error('Invalid extraction result structure')
  }

  return result
}

export async function extractFromText(
  text: string,
  apiKey: string,
  existingTypes: any[],
  existingConcepts: string[]
): Promise<ExtractionResult> {
  const client = new Anthropic({ apiKey, dangerouslyAllowBrowser: true })
  const { existingList, typeInstruction } = buildCommonPromptParts(existingTypes, existingConcepts)

  const response = await client.messages.create({
    model: 'claude-sonnet-4-20250514',
    max_tokens: 4096,
    messages: [
      {
        role: 'user',
        content: `Analyze the following text and extract concepts and their relationships for a knowledge graph database.

For each concept, identify:
- label: a clear, concise name
- type: choose the most precise semantic category for this concept. ${typeInstruction} Types should be specific and meaningful (e.g. COUNTRY, POLITICAL_MOVEMENT, MILITARY_OPERATION, TREATY, LEADER, ORGANIZATION, TECHNOLOGY, IDEOLOGY) — not generic labels like ENTITY or CONCEPT. Always UPPERCASE.
- description: a brief but informative explanation of what this concept is, its significance, and key context from the text (1-3 sentences)
- tags: relevant free-form tags for categorization (lowercase)
- aliases: alternative names, abbreviations, and important individual words from the label that someone might search by
- temporalAnchor: if this concept is an event, period, or time-bound entity, provide temporal anchoring. Use epoch milliseconds. Set precision to YEAR, QUARTER, MONTH, DAY, or EXACT. For ranges (e.g. "2009-2012"), set start and end differently. For point-in-time events, set start=end. Omit for timeless/atemporal concepts (e.g. "Democracy", "IMF" as an institution).

For each relationship, identify:
- from: source concept label
- to: target concept label
- weight: connection strength from -1.0 to 1.0 (positive = related/supports, negative = conflicts/inhibits)
- reason: brief explanation of the relationship
${existingList}

Respond with ONLY valid JSON in this exact format, no other text:
{
  "concepts": [
    { "label": "...", "type": "...", "description": "...", "tags": ["..."], "aliases": ["..."], "temporalAnchor": { "start": 1230768000000, "end": 1356912000000, "precision": "YEAR" } }
  ],
  "relationships": [
    { "from": "...", "to": "...", "weight": 0.7, "reason": "..." }
  ]
}

Note: temporalAnchor is optional — only include it for time-bound concepts (events, crises, periods, dated policies). Omit it entirely for atemporal concepts (countries, organizations, abstract ideas).

Text to analyze:
${text}`
      }
    ]
  })

  return parseResponse(response)
}

export async function extractFromCSV(
  csv: string,
  apiKey: string,
  existingTypes: any[],
  existingConcepts: string[]
): Promise<ExtractionResult> {
  const client = new Anthropic({ apiKey, dangerouslyAllowBrowser: true })
  const { existingList, typeInstruction } = buildCommonPromptParts(existingTypes, existingConcepts)

  const response = await client.messages.create({
    model: 'claude-sonnet-4-20250514',
    max_tokens: 4096,
    messages: [
      {
        role: 'user',
        content: `Analyze the following CSV data and extract concepts and their relationships for a knowledge graph database.

The CSV contains structured data. Your job is to:
1. Identify the key entities, events, metrics, and patterns in the data
2. Create concepts for significant items — NOT one concept per row, but meaningful aggregated concepts (e.g. "Argentina 2001 Default" not separate rows for each year)
3. Capture quantitative data in concept descriptions (e.g. "GDP contracted 7.3% in 2022, inflation peaked at 49.7%")
4. Identify relationships between concepts — especially trends, causes, comparisons, and outcomes visible in the data
5. Look for patterns across rows — correlations, turning points, before/after comparisons

For each concept:
- label: clear name for the concept
- type: ${typeInstruction} Types should be specific (COUNTRY, ECONOMIC_INDICATOR, FINANCIAL_EVENT, POLICY, CRISIS_PERIOD, RECOVERY_PERIOD, etc.). Always UPPERCASE.
- description: include key numbers and data points from the CSV. Be quantitative — this is structured data, preserve the precision.
- tags: relevant categorization tags (lowercase)
- aliases: alternative names and search terms
- properties: a flat key-value object of NUMERIC data extracted from the CSV. Keys should be descriptive snake_case metric names. Values must be numbers (not strings). Examples: {"gdp_growth_peak": 5.0, "gdp_contraction_worst": -7.3, "inflation_peak": 49.7, "debt_to_gdp_peak": 128.0, "bailout_amount_usd_billion": 2.9, "duration_years": 2}. This is critical — preserve all quantitative data as structured properties.
- temporalAnchor: if this concept represents a time-bound event, period, or snapshot, provide temporal anchoring using epoch milliseconds. Set precision to YEAR, QUARTER, MONTH, DAY, or EXACT. For date ranges set start != end. For point-in-time, set start=end. Omit for atemporal concepts. CSV data often contains dates/years — use them to anchor concepts in time.

For each relationship:
- from/to: concept labels
- weight: -1.0 to 1.0 based on the data (strong correlation = high weight, inverse correlation = negative)
- reason: explain the relationship using data from the CSV
${existingList}

Respond with ONLY valid JSON:
{
  "concepts": [
    { "label": "...", "type": "...", "description": "...", "tags": ["..."], "aliases": ["..."], "properties": {"metric_name": 123.4}, "temporalAnchor": { "start": 1230768000000, "end": 1356912000000, "precision": "YEAR" } }
  ],
  "relationships": [
    { "from": "...", "to": "...", "weight": 0.7, "reason": "..." }
  ]
}

Note: temporalAnchor is optional — only include for time-bound concepts. Omit entirely for atemporal concepts.

CSV data:
${csv}`
      }
    ]
  })

  return parseResponse(response)
}
