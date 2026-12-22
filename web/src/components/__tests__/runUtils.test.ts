import { describe, expect, it } from 'vitest'
import { buildStageRows, diffManifests, formatDuration, summarizeUsage } from '@/components/runs'
import { doc, runDetails, RUN1 } from '@/test/runsFixtures'

describe('diffManifests', () => {
  it('finds added, removed, changed and unchanged documents', () => {
    const prev = [doc('a.txt', '1'), doc('b.txt', '2'), doc('c.txt', '3')]
    const cur = [doc('a.txt', '1'), doc('b.txt', '9'), doc('d.txt', '4')]
    const d = diffManifests(cur, prev)
    expect(d.unchanged.map((x) => x.filename)).toEqual(['a.txt'])
    expect(d.changed.map((x) => x.after.filename)).toEqual(['b.txt'])
    expect(d.added.map((x) => x.filename)).toEqual(['d.txt'])
    expect(d.removed.map((x) => x.filename)).toEqual(['c.txt'])
  })
})

describe('stage rows and usage', () => {
  it('folds events into durations, retries and failures', () => {
    const rows = buildStageRows(runDetails[RUN1]!.stages ?? [])
    expect(rows.map((r) => r.stage)).toEqual(['validate_case', 'extract_facts'])
    expect(rows[0]).toMatchObject({ state: 'completed', durationMs: 100 })
    expect(rows[1]).toMatchObject({ state: 'failed', retries: 2 })
  })
  it('summarises usage and formats durations', () => {
    expect(summarizeUsage(runDetails[RUN1]!.usage)).toMatchObject({
      llmCalls: 2,
      cacheHits: 1,
      inputTokens: 1200,
    })
    expect(summarizeUsage(undefined).llmCalls).toBe(0)
    expect(formatDuration(340)).toBe('340 ms')
    expect(formatDuration(125_000)).toBe('2 m 05 s')
    expect(formatDuration(null)).toBe('—')
  })
})
