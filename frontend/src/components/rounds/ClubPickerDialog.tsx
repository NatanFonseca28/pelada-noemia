import { useMemo, useState } from 'react'
import { useCatalogClubs, useCompetitions } from '@/api/catalog'
import type { TeamItem } from '@/api/types'
import { Modal, Spinner, TeamShield, cx } from '@/components/ui'
import { groupCompetitions } from '@/lib/competitions'

/**
 * Escolher na mão o clube de um time já sorteado (de qualquer campeonato do catálogo).
 * Clube que já é de outro time: os dois trocam de clube; os jogadores não mudam.
 */
export function ClubPickerDialog({ team, teams, defaultCompetition, busy, onPick, onClose }: {
  team: TeamItem | null
  teams: TeamItem[]
  defaultCompetition?: string | null
  busy?: boolean
  onPick: (clubId: number) => void
  onClose: () => void
}) {
  const open = !!team
  const competitions = useCompetitions(open)
  const clubs = useCatalogClubs(open)
  const available = (competitions.data ?? []).filter((c) => c.clubs > 0)
  const [picked, setPicked] = useState<string | null>(null)
  const code = picked ?? (available.some((c) => c.code === defaultCompetition) ? defaultCompetition! : available[0]?.code ?? '')
  const owners = useMemo(() => new Map(teams.map((t) => [t.name, t])), [teams])
  const list = (clubs.data ?? []).filter((c) => c.competition_code === code)

  return (
    <Modal open={open} onClose={onClose} title={team ? `Clube do Time ${team.name}` : 'Clube do time'} size="lg">
      {clubs.isLoading || competitions.isLoading ? (
        <Spinner />
      ) : available.length === 0 ? (
        <p className="text-sm text-muted">Nenhum campeonato carregado: o superadmin atualiza em Configurações.</p>
      ) : (
        <>
          <label className="mb-3 flex flex-wrap items-center gap-2 text-sm">
            <span className="font-medium">Campeonato</span>
            <select className="input w-auto" value={code} onChange={(e) => setPicked(e.target.value)}>
              {groupCompetitions(available).map((g) => (
                <optgroup key={g.label} label={g.label}>
                  {g.items.map((c) => (
                    <option key={c.code} value={c.code}>{c.name}{c.season ? ` ${c.season}` : ''}</option>
                  ))}
                </optgroup>
              ))}
            </select>
          </label>
          <ul className="grid grid-cols-2 gap-2 sm:grid-cols-3">
            {list.map((c) => {
              const owner = owners.get(c.name)
              const current = owner?.id === team?.id
              return (
                <li key={c.id}>
                  <button
                    type="button"
                    disabled={busy || current}
                    onClick={() => onPick(c.id)}
                    className={cx(
                      'press flex w-full items-center gap-2 rounded-btn border p-2 text-left text-sm disabled:cursor-default',
                      current ? 'border-primary bg-primary/10' : 'border-line hover:bg-soft',
                    )}
                  >
                    <TeamShield name={c.name} color={c.color} crestUrl={c.crest} size={28} />
                    <span className="min-w-0">
                      <span className="block truncate font-semibold">{c.name}</span>
                      {current ? (
                        <span className="block text-xs text-primary-ink">Clube atual</span>
                      ) : owner ? (
                        <span className="block truncate text-xs text-muted">troca com Time {owner.name}</span>
                      ) : null}
                    </span>
                  </button>
                </li>
              )
            })}
          </ul>
        </>
      )}
    </Modal>
  )
}
