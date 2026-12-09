import { Shield } from 'lucide-react'
import type { TeamItem } from '@/api/types'
import { Button, ICON_STROKE, Modal, PlayerName, cx } from '@/components/ui'

/**
 * Trocar o goleiro de um time depois do sorteio (vale também com os times travados).
 * O goleiro anterior volta para a linha; "sem goleiro próprio" deixa o gol com o goleiro da pelada.
 */
export function GoalkeeperDialog({ team, busy, onPick, onClose }: {
  team: TeamItem | null
  busy?: boolean
  onPick: (playerId: number | null) => void
  onClose: () => void
}) {
  const current = team?.players.find((p) => p.role === 'GOLEIRO_FIXO' || p.role === 'REVEZAMENTO')
  return (
    <Modal open={!!team} onClose={onClose} title={team ? `Goleiro do ${team.name}` : 'Goleiro'}>
      {team && (
        <>
          <p className="mb-3 text-sm text-muted">Quem ficar no gol sai da linha; o goleiro de antes volta para a linha.</p>
          <ul className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
            {team.players.map((p) => {
              const isGk = p.player_id === current?.player_id && p.role === 'GOLEIRO_FIXO'
              return (
                <li key={p.player_id}>
                  <button
                    type="button"
                    disabled={busy || isGk}
                    onClick={() => onPick(p.player_id)}
                    className={cx('press flex w-full items-center gap-2 rounded-btn border p-2 text-left text-sm disabled:cursor-default',
                      isGk ? 'border-primary bg-primary/10' : 'border-line hover:bg-soft')}
                  >
                    {isGk && <Shield size={15} strokeWidth={ICON_STROKE} aria-hidden className="text-primary-ink" />}
                    <PlayerName id={p.player_id} name={p.name} />
                    {isGk && <span className="ml-auto text-xs text-primary-ink">no gol</span>}
                    {p.role === 'REVEZAMENTO' && <span className="ml-auto text-xs text-muted">reveza</span>}
                  </button>
                </li>
              )
            })}
          </ul>
          {current && (
            <Button variant="ghost" size="sm" className="mt-3" disabled={busy} onClick={() => onPick(null)}>
              Sem goleiro próprio (o goleiro da pelada cobre)
            </Button>
          )}
        </>
      )}
    </Modal>
  )
}
