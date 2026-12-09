import { useState } from 'react'
import type { MatchItem, MatchSheet } from '@/api/types'
import { Button, PlayerName, cx } from './ui'

type Team = NonNullable<MatchItem['home']>
const KEEPER_ROLES = new Set(['GOLEIRO_FIXO', 'REVEZAMENTO', 'GOLEIRO_PELADA'])

/**
 * Goleiros da partida na súmula, com a troca do goleiro de cada time.
 * A troca vale para esta e as próximas partidas do time (quem estava no gol volta para a linha).
 */
export function SheetGoalkeepers({ teams, sheet, canEdit, busy, onChange }: {
  teams: Team[]
  sheet: MatchSheet
  canEdit: boolean
  busy?: boolean
  onChange: (teamId: number, playerId: number | null) => void
}) {
  const [open, setOpen] = useState<number | null>(null)
  return (
    <div className="grid grid-cols-2 gap-2 text-xs">
      {teams.map((t) => {
        const roster = sheet.rosters[String(t.id)] ?? []
        const keeper = roster.find((p) => KEEPER_ROLES.has(p.role))
        const shared = keeper?.role === 'GOLEIRO_PELADA'
        const own = roster.filter((p) => p.role !== 'EMPRESTADO' && p.role !== 'GOLEIRO_PELADA')
        return (
          <div key={t.id} className="rounded-card border border-line p-2">
            <p className="flex flex-wrap items-center gap-1 text-muted">
              <span aria-hidden>🧤</span> Gol do {t.name}:{' '}
              <strong className="font-semibold text-ink">{keeper ? keeper.name : 'ninguém'}</strong>
              {shared && <span>(goleiro da pelada)</span>}
              {keeper?.role === 'REVEZAMENTO' && <span>(reveza)</span>}
            </p>
            {canEdit && (
              <Button size="sm" variant="ghost" className="mt-1 px-1" onClick={() => setOpen(open === t.id ? null : t.id)}>
                {open === t.id ? 'Fechar' : 'Trocar goleiro'}
              </Button>
            )}
            {canEdit && open === t.id && (
              <div className="mt-1 grid gap-1">
                {own.map((p) => {
                  const current = p.role === 'GOLEIRO_FIXO'
                  return (
                    <button
                      key={p.player_id}
                      type="button"
                      disabled={busy || current}
                      onClick={() => { onChange(t.id, p.player_id); setOpen(null) }}
                      className={cx('press rounded-btn border px-2 py-1.5 text-left text-sm',
                        current ? 'border-primary bg-primary/10' : 'border-line hover:bg-soft')}
                    >
                      <PlayerName id={p.player_id} name={p.name} />
                      {current && <span className="ml-1 text-xs text-primary-ink">no gol</span>}
                    </button>
                  )
                })}
                {!shared && (keeper || own.length > 0) && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => { onChange(t.id, null); setOpen(null) }}
                    className="press rounded-btn border border-dashed border-line px-2 py-1.5 text-left text-sm text-muted hover:bg-soft"
                  >
                    Sem goleiro próprio (goleiro da pelada cobre)
                  </button>
                )}
                <p className="text-[11px] text-muted">Vale para este e os próximos jogos do {t.name}. Quem estava no gol volta para a linha.</p>
              </div>
            )}
          </div>
        )
      })}
    </div>
  )
}
