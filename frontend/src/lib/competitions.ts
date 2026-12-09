import type { CatalogCompetition } from '@/api/types'

const NATIONAL = new Set(['BSA', 'BSB', 'BSC'])
const UFS = new Set('AC AL AM AP BA CE DF ES GO MA MG MS MT PA PB PE PI PR RJ RN RO RR RS SC SE SP TO'.split(' '))
/** Estaduais: UF + divisão (SP1 = elite, SP2 = segunda divisão). BL1 (Bundesliga) não é UF. */
const STATE = { test: (code: string) => /^[A-Z]{2}[12]$/.test(code) && UFS.has(code.slice(0, 2)) }

export type CompetitionGroup = { label: string; items: CatalogCompetition[] }

/** Agrupa o seletor em Brasileirão / Estaduais / Internacionais, mantendo a ordem do servidor. */
export function groupCompetitions(list: CatalogCompetition[]): CompetitionGroup[] {
  const groups: CompetitionGroup[] = [
    { label: 'Brasileirão', items: list.filter((c) => NATIONAL.has(c.code)) },
    { label: 'Estaduais', items: list.filter((c) => !NATIONAL.has(c.code) && STATE.test(c.code)) },
    { label: 'Internacionais', items: list.filter((c) => !NATIONAL.has(c.code) && !STATE.test(c.code)) },
  ]
  return groups.filter((g) => g.items.length > 0)
}
