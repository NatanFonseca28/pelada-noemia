import { UserPlus } from 'lucide-react'
import { useMemo, useState } from 'react'
import { usePlayers } from '@/api/queries'
import { useRoundActions } from '@/api/rounds'
import type { RoundDetail } from '@/api/types'
import { Alert, Button, ICON_STROKE, Modal, PlayerName, cx } from '@/components/ui'
import { teamColor } from '@/lib/teamColors'

const MAX_TEAM = 6

/**
 * Times travados: o admin põe num time quem chegou sem ter confirmado presença.
 * A presença é confirmada na hora (já presente na chamada) e o diarista entra na cobrança da diária.
 */
export function LateAddButton({ round, className }: { round: RoundDetail; className?: string }) {
  const [open, setOpen] = useState(false)
  if (round.status !== 'TIMES_TRAVADOS' || round.teams.length === 0) return null
  return (
    <>
      <Button size="sm" variant="secondary" className={className} onClick={() => setOpen(true)}>
        <UserPlus size={16} strokeWidth={ICON_STROKE} aria-hidden /> Adicionar jogador a um time
      </Button>
      <Modal open={open} onClose={() => setOpen(false)} title="Adicionar jogador a um time">
        {open && <LateAddForm round={round} onDone={() => setOpen(false)} />}
      </Modal>
    </>
  )
}

function LateAddForm({ round, onDone }: { round: RoundDetail; onDone: () => void }) {
  const { data: players = [], isLoading } = usePlayers({ active: true })
  const { lateAdd } = useRoundActions(round.id)
  const [q, setQ] = useState('')
  const [playerId, setPlayerId] = useState<number | null>(null)
  const inTeams = useMemo(() => new Set(round.teams.flatMap((t) => t.players.map((p) => p.player_id))), [round.teams])
  const out = useMemo(() => new Set(round.attendances.filter((a) => a.checkin === 'FALTOU').map((a) => a.player_id)), [round.attendances])
  const term = q.trim().toLowerCase()
  const list = players
    .filter((p) => !inTeams.has(p.id))
    .filter((p) => !term || p.display_name.toLowerCase().includes(term) || p.name.toLowerCase().includes(term))
    .sort((a, b) => a.display_name.localeCompare(b.display_name))
  const chosen = players.find((p) => p.id === playerId)

  return (
    <div className="space-y-3">
      <p className="text-sm text-muted">
        Para quem chegou sem confirmar. A presença é confirmada na hora (já como presente na chamada) e, se for diarista, a diária entra na cobrança.
      </p>
      {lateAdd.error && <Alert>{lateAdd.error instanceof Error ? lateAdd.error.message : 'Não foi possível adicionar'}</Alert>}
      {!chosen ? (
        <>
          <input className="input" placeholder="Buscar jogador" value={q} onChange={(e) => setQ(e.target.value)} autoFocus />
          {isLoading ? (
            <p className="text-sm text-muted">Carregando…</p>
          ) : (
            <ul className="grid max-h-72 gap-1 overflow-y-auto sm:grid-cols-2">
              {list.map((p) => (
                <li key={p.id}>
                  <button type="button" onClick={() => setPlayerId(p.id)} className="press flex w-full items-center gap-2 rounded-btn border border-line px-3 py-2 text-left text-sm hover:bg-soft">
                    <PlayerName name={p.display_name} type={p.type} className="flex-1" />
                  </button>
                </li>
              ))}
              {list.length === 0 && <li className="text-sm text-muted">Ninguém encontrado fora dos times.</li>}
            </ul>
          )}
        </>
      ) : (
        <>
          <p className="text-sm">
            <strong>{chosen.display_name}</strong> entra em qual time?{' '}
            <button type="button" className="text-primary-ink underline" onClick={() => setPlayerId(null)}>trocar jogador</button>
          </p>
          <ul className="grid gap-1.5 sm:grid-cols-2">
            {round.teams.map((t) => {
              const present = t.players.filter((p) => !out.has(p.player_id)).length
              const full = present >= MAX_TEAM
              return (
                <li key={t.id}>
                  <button
                    type="button"
                    disabled={full || lateAdd.isPending}
                    onClick={() => lateAdd.mutate({ player_id: chosen.id, team_id: t.id }, { onSuccess: onDone })}
                    className={cx('press flex w-full items-center gap-2 rounded-btn border border-line px-3 py-2 text-left text-sm', full ? 'opacity-50' : 'hover:bg-soft')}
                  >
                    <span className="h-3 w-3 rounded-full" style={{ background: teamColor(t.name, t.color) }} aria-hidden />
                    <span className="flex-1 font-medium">{t.name}</span>
                    <span className="text-xs text-muted">{full ? 'completo' : `${present} presentes`}</span>
                  </button>
                </li>
              )
            })}
          </ul>
        </>
      )}
    </div>
  )
}
