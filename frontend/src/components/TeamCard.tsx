import { useEffect, useRef, type CSSProperties, type DragEvent, type ReactNode } from 'react'
import { Hand, Repeat, Shield } from 'lucide-react'
import type { TeamItem, TeamPlayerItem } from '@/api/types'
import { slotPositionShort } from '@/lib/labels'
import { teamColor, teamInk } from '@/lib/teamColors'
import { Badge, ICON_STROKE, PlayerName, TeamShield, cx } from './ui'

export const DRAG_MIME = 'application/x-pelada-player'

export function PlayerChip({
  player,
  draggable,
  onClick,
  index = 0,
  jump,
}: {
  player: TeamPlayerItem
  draggable?: boolean
  onClick?: () => void
  /** posição na lista: escalona a entrada em 30ms */
  index?: number
  /** acabou de chegar neste time: faz o "pulo" */
  jump?: boolean
}) {
  const gk = player.role === 'GOLEIRO_FIXO'
  const rot = player.role === 'REVEZAMENTO'
  const sub = player.filled_by !== 'PRIMARIA' && !rot
  return (
    <li
      draggable={draggable}
      onDragStart={(e) => e.dataTransfer.setData(DRAG_MIME, String(player.player_id))}
      onClick={onClick}
      style={{ '--i': index } as CSSProperties}
      className={cx(
        'flex min-h-[44px] items-center gap-2 rounded-btn px-2 py-1.5 text-sm',
        jump ? 'anim-jump' : 'anim-rise',
        onClick && 'cursor-pointer hover:bg-soft',
        draggable && 'cursor-grab active:cursor-grabbing',
      )}
    >
      <span className={cx('w-9 shrink-0 rounded-full py-0.5 text-center text-[11px] font-bold', gk ? 'bg-primary/15 text-primary-ink' : 'bg-soft text-muted')}>
        {slotPositionShort[player.position] ?? player.position}
      </span>
      <PlayerName id={player.player_id} name={player.name} className="flex-1" />
      {rot && <Badge color="blue">🧤 reveza no gol</Badge>}
      {sub && <Badge color="yellow">{player.filled_by === 'SEM_POSICAO' ? 'sem posição' : 'fora de posição'}</Badge>}
      {player.moved_manually && (
        <Hand size={14} strokeWidth={ICON_STROKE} className="text-muted" aria-label="Ajustado manualmente" />
      )}
    </li>
  )
}

/** "5 + goleiro", "5 + 1 reveza no gol" ou "4 na linha": a contagem sem confundir o 6º jogador com a linha. */
function composition(team: TeamItem) {
  if (team.has_fixed_gk) return `${team.line_count} na linha + goleiro`
  if (team.has_rotation_gk) return `${team.line_count - 1} na linha + 1 reveza no gol`
  return `${team.line_count} na linha`
}

export function TeamCard({
  team,
  editable,
  onDropPlayer,
  onPlayerClick,
  onChangeClub,
  footer,
}: {
  team: TeamItem
  editable?: boolean
  onDropPlayer?: (playerId: number) => void
  onPlayerClick?: (p: TeamPlayerItem) => void
  /** Abre a escolha manual do clube deste time */
  onChangeClub?: () => void
  footer?: ReactNode
}) {
  const color = teamColor(team.name, team.color)

  // Detecta quem acabou de chegar (para o "pulo"); na 1ª renderização ninguém pula
  const seen = useRef<Set<number> | null>(null)
  const ids = team.players.map((p) => p.player_id)
  const previous = seen.current
  const arrived = previous ? new Set(ids.filter((id) => !previous.has(id))) : new Set<number>()
  useEffect(() => {
    seen.current = new Set(ids)
  })

  const onDrop = (e: DragEvent) => {
    e.preventDefault()
    const id = Number(e.dataTransfer.getData(DRAG_MIME))
    if (id) onDropPlayer?.(id)
  }
  return (
    <div
      className="card overflow-hidden border-t-[3px]"
      style={{ borderTopColor: color }}
      onDragOver={editable ? (e) => e.preventDefault() : undefined}
      onDrop={editable ? onDrop : undefined}
    >
      <div className="px-3 py-2" style={{ background: color, color: teamInk(color) }}>
        {/* 19px negrito = texto grande (AA 3:1) para a tinta #0e1a12 sobre as cores de time */}
        <span className="flex min-w-0 items-center gap-2">
          {team.crest_url && (
            <span className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-white/90 p-0.5">
              <TeamShield name={team.name} crestUrl={team.crest_url} size={24} />
            </span>
          )}
          <span className="min-w-0 font-display text-[19px] font-bold leading-tight">Time {team.name}</span>
          {onChangeClub && (
            <button
              type="button"
              onClick={onChangeClub}
              className="press ml-auto inline-flex shrink-0 items-center gap-1 rounded-full bg-surface/90 px-2 py-1 text-xs font-semibold text-ink hover:bg-surface"
              title="Escolher o clube deste time"
            >
              <Repeat size={13} strokeWidth={ICON_STROKE} aria-hidden /> Clube
            </button>
          )}
        </span>
        {/* texto pequeno vai num chip claro para manter AA 4.5:1; em linha própria para o nome não ser cortado */}
        <span className="mt-1 inline-block rounded-full bg-surface/90 px-2 py-0.5 text-xs font-semibold text-ink">{composition(team)}</span>
      </div>
      <ul className="space-y-0.5 p-2">
        {team.players.map((p, i) => (
          <PlayerChip
            key={p.player_id}
            player={p}
            index={i}
            jump={arrived.has(p.player_id)}
            draggable={editable}
            onClick={onPlayerClick ? () => onPlayerClick(p) : undefined}
          />
        ))}
      </ul>
      {team.strength_avg != null && (
        <p className="border-t border-line px-3 py-1.5 text-xs text-muted tabular">
          Força <strong className="text-ink">{dec(team.strength_avg)}</strong> · Nível {dec(team.level_avg)} · Velocidade {dec(team.speed_avg)}
        </p>
      )}
      <div className="flex items-center gap-1.5 border-t border-line px-3 py-2 text-xs text-muted">
        <Shield size={14} strokeWidth={ICON_STROKE} aria-hidden />
        {team.has_fixed_gk ? 'Gol: goleiro fixo do time' : team.has_rotation_gk ? 'Gol: o 6º jogador reveza' : team.uses_shared_gk ? 'Gol: goleiro da pelada (agarra para todos)' : team.uses_volunteer_gk ? 'Gol: alguém do time de fora' : 'Sem goleiro'}
        {footer}
      </div>
    </div>
  )
}

/** Goleiros fixos que não pertencem a nenhum time (só ficam em um time quando há um por time). */
const dec = (n: number | null | undefined) => (n ?? 0).toLocaleString('pt-BR', { minimumFractionDigits: 1, maximumFractionDigits: 1 })

/** Diferença entre a maior e a menor força média dos times (só ADMIN recebe os números). */
export function BalanceSummary({ teams }: { teams: TeamItem[] }) {
  const avgs = teams.map((t) => t.strength_avg).filter((a): a is number => a != null)
  if (avgs.length < 2 || avgs.length !== teams.length) return null
  const spread = Math.max(...avgs) - Math.min(...avgs)
  const [color, label] = spread <= 0.5 ? (['green', 'Times equilibrados'] as const)
    : spread <= 1 ? (['yellow', 'Equilíbrio razoável'] as const)
    : (['red', 'Times desequilibrados'] as const)
  return (
    <span className="flex flex-wrap items-center gap-1.5" title="Força = nível + velocidade, média por jogador de linha (escala 2 a 10). Goleiro fixo não conta.">
      <Badge color={color}>{label}</Badge>
      <span>diferença de força {dec(spread)}</span>
    </span>
  )
}

export function SharedGoalkeepers({ players = [] }: { players?: { player_id: number; name: string }[] }) {
  // a API pode ainda não enviar o campo (front publicado antes do back)
  if (!players.length) return null
  return (
    <p className="mb-3 flex flex-wrap items-center gap-1.5 rounded-lg border border-line bg-surface px-3 py-2 text-sm">
      <Shield size={14} strokeWidth={ICON_STROKE} aria-hidden />
      <span className="font-medium">Goleiro{players.length > 1 ? 's' : ''} da pelada:</span>
      <span>{players.map((p) => p.name).join(', ')}</span>
      <span className="text-xs text-muted">· agarra{players.length > 1 ? 'm' : ''} para os times em campo, sem time fixo</span>
    </p>
  )
}
