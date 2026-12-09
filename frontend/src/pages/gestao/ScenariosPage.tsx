import { Minus, Plus } from 'lucide-react'
import { useState } from 'react'
import { useDrawScenarios } from '@/api/catalog'
import type { DrawScenario } from '@/api/types'
import { Card, ICON_STROKE, PageHeader, QueryState, SkeletonList, cx } from '@/components/ui'
import { compressRanges } from '@/lib/ranges'

const MAX_GK = 4

const label = (s: DrawScenario) => `${s.teams} times${s.short ? ' c/ menos 1' : ''}`

/** Só o superadmin: quantos jogadores fecham cada cenário do sorteio (mesmas contas da faixa de situação). */
export function ScenariosPage() {
  const [goalkeepers, setGoalkeepers] = useState(2)
  const [line, setLine] = useState('')
  const query = useDrawScenarios(goalkeepers)
  const current = line.trim() === '' ? null : Number(line)
  const valid = current !== null && Number.isInteger(current) && current >= 0
  const data = query.data
  const hit = valid && data ? data.scenarios.find((s) => s.lines.includes(current)) : undefined

  return (
    <div className="space-y-4">
      <PageHeader title="Cenários do sorteio" subtitle="Quantos jogadores fecham cada formação de times" />

      <Card className="flex flex-wrap items-end gap-6 p-4">
        <div>
          <span className="mb-1 block text-sm font-medium" id="gk-label">Goleiros fixos confirmados</span>
          <div className="flex items-center gap-2" role="group" aria-labelledby="gk-label">
            <button type="button" className="press grid h-9 w-9 place-items-center rounded-btn border border-line disabled:opacity-40" aria-label="Menos um goleiro" disabled={goalkeepers <= 0} onClick={() => setGoalkeepers((g) => g - 1)}>
              <Minus size={16} strokeWidth={ICON_STROKE} />
            </button>
            <span className="w-8 text-center font-display text-xl font-bold tabular" aria-live="polite">{goalkeepers}</span>
            <button type="button" className="press grid h-9 w-9 place-items-center rounded-btn border border-line disabled:opacity-40" aria-label="Mais um goleiro" disabled={goalkeepers >= MAX_GK} onClick={() => setGoalkeepers((g) => g + 1)}>
              <Plus size={16} strokeWidth={ICON_STROKE} />
            </button>
          </div>
        </div>
        <label className="block">
          <span className="mb-1 block text-sm font-medium">Jogadores de linha confirmados <span className="font-normal text-muted">(opcional)</span></span>
          <input className="input w-32" type="number" min={0} inputMode="numeric" value={line} onChange={(e) => setLine(e.target.value)} placeholder="ex.: 16" />
        </label>
      </Card>

      <QueryState query={query} skeleton={<SkeletonList rows={5} />}>
        {data && (
            <Card className="p-4">
              {valid && (
                <p className={cx('mb-3 text-sm font-semibold', hit ? 'text-primary-ink' : 'text-danger-ink')} aria-live="polite">
                  {hit
                    ? `${current} de linha + ${goalkeepers} ${goalkeepers === 1 ? 'goleiro' : 'goleiros'} = ${current + goalkeepers}: fecha ${label(hit)}`
                    : `${current} de linha + ${goalkeepers} ${goalkeepers === 1 ? 'goleiro' : 'goleiros'}: não fecha nenhum cenário`}
                </p>
              )}
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-line text-left text-xs uppercase tracking-wide text-muted">
                    <th className="py-2 pr-3 font-semibold">Cenário</th>
                    <th className="py-2 pr-3 font-semibold">Linha</th>
                    <th className="py-2 font-semibold">Total c/ gol</th>
                  </tr>
                </thead>
                <tbody>
                  {data.scenarios.map((s) => {
                    const here = s === hit
                    return (
                      <tr key={`${s.teams}-${s.short}`} className={cx('border-b border-line/60', here && 'bg-primary/10 font-semibold')}>
                        <td className="py-2 pr-3">
                          {label(s)} {here && <span className="ml-1 text-primary-ink">◀ aqui</span>}
                        </td>
                        <td className="py-2 pr-3 tabular">{compressRanges(s.lines)}</td>
                        <td className="py-2 tabular">{compressRanges(s.lines.map((n) => n + goalkeepers))}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
              <p className="mt-3 text-xs text-muted">
                Cada time tem {data.per_team} na linha + 1 no gol e não existe reserva. "Com menos 1": um time joga com {data.per_team - 1} na linha (só em campeonato).
                Números fora da tabela não fecham: sobra ou falta gente. Mesmas contas da faixa de situação do sorteio.
              </p>
            </Card>
        )}
      </QueryState>
    </div>
  )
}
