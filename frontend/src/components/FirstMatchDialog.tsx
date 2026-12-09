import { ListOrdered } from 'lucide-react'
import { useState } from 'react'
import { useTournamentActions } from '@/api/tournaments'
import type { Tournament } from '@/api/types'
import { useOnline } from '@/hooks/useSheetQueue'
import { Alert, Button, ICON_STROKE, Modal, TeamShield, cx } from './ui'

/** A fase de grupos ainda não começou: nenhum jogo com placar ou cronômetro. */
function canReorder(t: Tournament) {
  const group = t.matches.filter((m) => m.stage === 'GRUPO')
  return t.format_code !== 'PELADA_NORMAL' && group.length > 1 && group.every((m) => m.status === 'AGENDADA' && !m.started_at)
}

/** Admin ou mesário troca qual é o 1º jogo; o resto da fase de grupos é reorganizado para cansar menos. */
export function FirstMatchButton({ t }: { t: Tournament }) {
  const [open, setOpen] = useState(false)
  const online = useOnline()
  const { firstMatch } = useTournamentActions(t.id)
  if (!canReorder(t)) return null
  const group = t.matches.filter((m) => m.stage === 'GRUPO')
  return (
    <>
      <Button size="sm" variant="ghost" disabled={!online} title={online ? undefined : 'Precisa de internet'} onClick={() => { firstMatch.reset(); setOpen(true) }}>
        <ListOrdered size={16} strokeWidth={ICON_STROKE} aria-hidden /> Trocar 1º jogo
      </Button>
      <Modal open={open} onClose={() => setOpen(false)} title="Qual será o primeiro jogo?">
        <p className="mb-3 text-sm text-muted">
          Os outros jogos da fase de grupos são reorganizados para cansar menos: ninguém joga 3 seguidos e, sempre que der, ninguém joga dois seguidos. O mata-mata não muda.
        </p>
        {firstMatch.error && <div className="mb-3"><Alert>{firstMatch.error instanceof Error ? firstMatch.error.message : 'Não foi possível trocar'}</Alert></div>}
        <ul className="grid gap-1.5">
          {group.map((m) => {
            const current = m.seq === 1
            return (
              <li key={m.id}>
                <button
                  type="button"
                  disabled={current || firstMatch.isPending}
                  onClick={() => firstMatch.mutate(m.id, { onSuccess: () => setOpen(false) })}
                  className={cx('press flex w-full items-center gap-2 rounded-btn border px-3 py-2 text-left text-sm',
                    current ? 'border-primary bg-primary/10' : 'border-line hover:bg-soft')}
                >
                  {m.home && <TeamShield name={m.home.name} color={m.home.color} size={22} crestUrl={m.home.crest_url} />}
                  <span className="font-medium">{m.home?.name ?? '?'}</span>
                  <span className="text-muted">×</span>
                  <span className="font-medium">{m.away?.name ?? '?'}</span>
                  {m.away && <TeamShield name={m.away.name} color={m.away.color} size={22} crestUrl={m.away.crest_url} />}
                  <span className="ml-auto text-xs text-muted">{current ? 'é o 1º agora' : `hoje é o ${m.seq}º`}{m.group && t.groups.length > 1 ? ` · Grupo ${m.group}` : ''}</span>
                </button>
              </li>
            )
          })}
        </ul>
      </Modal>
    </>
  )
}
