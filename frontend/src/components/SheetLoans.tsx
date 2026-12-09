import { ArrowLeftRight } from 'lucide-react'
import { useState } from 'react'
import type { MatchItem, SheetLoan } from '@/api/types'
import { Button, ICON_STROKE, PlayerName, cx } from './ui'

type Team = NonNullable<MatchItem['home']>

/**
 * Quem completa os times desfalcados nesta partida, com a troca (ex.: o escolhido está cansado).
 * A escolha vale só para esta partida; "Automático" devolve a escolha ao app.
 */
export function SheetLoans({ loans, teams, canEdit, busy, onChange }: {
  loans: SheetLoan[]
  teams: Team[]
  canEdit: boolean
  busy?: boolean
  onChange: (replacesId: number, playerId: number | null) => void
}) {
  const [open, setOpen] = useState<number | null>(null)
  if (!loans.length) return null
  const teamName = (id: number) => teams.find((t) => t.id === id)?.name ?? '?'
  return (
    <div className="space-y-2 text-xs">
      {loans.map((x) => (
        <div key={x.replaces_id} className="rounded-card border border-line p-2">
          <p className="flex flex-wrap items-center gap-1 text-muted">
            <ArrowLeftRight size={13} strokeWidth={ICON_STROKE} aria-hidden />
            <strong className="font-semibold text-ink">{teamName(x.team_id)}</strong> completa com{' '}
            <strong className="font-semibold text-ink">{x.player_name}</strong> (do {x.from_team_name}, no lugar de {x.replaces_name})
            {x.manual && <span className="rounded-full bg-soft px-1.5 text-[10px] font-semibold uppercase">escolhido</span>}
          </p>
          {canEdit && (
            <Button size="sm" variant="ghost" className="mt-1 px-1" onClick={() => setOpen(open === x.replaces_id ? null : x.replaces_id)}>
              {open === x.replaces_id ? 'Fechar' : 'Trocar quem completa'}
            </Button>
          )}
          {canEdit && open === x.replaces_id && (
            <div className="mt-1 grid grid-cols-2 gap-1">
              {x.options.map((o) => {
                const current = o.player_id === x.player_id
                return (
                  <button
                    key={o.player_id}
                    type="button"
                    disabled={busy || current}
                    onClick={() => { onChange(x.replaces_id, o.player_id); setOpen(null) }}
                    className={cx('press rounded-btn border px-2 py-1.5 text-left text-sm',
                      current ? 'border-primary bg-primary/10' : 'border-line hover:bg-soft')}
                  >
                    <PlayerName id={o.player_id} name={o.name} />
                    <span className="block text-[11px] text-muted">{current ? 'completa agora' : `do ${o.team_name}`}</span>
                  </button>
                )
              })}
              {x.manual && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => { onChange(x.replaces_id, null); setOpen(null) }}
                  className="press col-span-2 rounded-btn border border-dashed border-line px-2 py-1.5 text-left text-sm text-muted hover:bg-soft"
                >
                  Automático (o app escolhe pelo rodízio)
                </button>
              )}
              <p className="col-span-2 text-[11px] text-muted">Vale só para esta partida. Quem joga pelo próprio time nesta partida não aparece.</p>
            </div>
          )}
        </div>
      ))}
    </div>
  )
}
