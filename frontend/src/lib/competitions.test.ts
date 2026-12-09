import { describe, expect, it } from 'vitest'
import { groupCompetitions } from './competitions'

const c = (code: string) => ({ code, name: code, season: 2026, clubs: 10, updated_at: null })

describe('groupCompetitions', () => {
  it('separa Brasileirão, estaduais e internacionais', () => {
    const groups = groupCompetitions([c('BSA'), c('BSB'), c('SP1'), c('SP2'), c('CL'), c('BL1')])
    expect(groups.map((g) => [g.label, g.items.map((i) => i.code)])).toEqual([
      ['Brasileirão', ['BSA', 'BSB']],
      ['Estaduais', ['SP1', 'SP2']],
      ['Internacionais', ['CL', 'BL1']],
    ])
  })
})
