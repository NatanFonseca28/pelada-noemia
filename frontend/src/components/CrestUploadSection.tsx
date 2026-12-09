import { Upload } from 'lucide-react'
import { useRef, useState } from 'react'
import { ApiError } from '@/api/client'
import { useCatalogClubs, useCompetitions, useUploadCrest } from '@/api/catalog'
import type { CatalogClub } from '@/api/types'
import { Alert, ICON_STROKE, Spinner, TeamShield } from '@/components/ui'
import { groupCompetitions } from '@/lib/competitions'

/** Superadmin: enviar o escudo de clubes que não têm escudo livre (ex.: Sport, Retrô). */
export function CrestUploadSection() {
  const competitions = useCompetitions()
  const clubs = useCatalogClubs()
  const upload = useUploadCrest()
  const available = (competitions.data ?? []).filter((c) => c.clubs > 0)
  const [code, setCode] = useState('')
  const [onlyMissing, setOnlyMissing] = useState(true)
  const [target, setTarget] = useState<CatalogClub | null>(null)
  const input = useRef<HTMLInputElement>(null)
  const chosen = code || available[0]?.code || ''
  const list = (clubs.data ?? []).filter((c) => c.competition_code === chosen && (!onlyMissing || !c.crest))

  const pick = (club: CatalogClub) => {
    setTarget(club)
    input.current?.click()
  }
  return (
    <div className="mt-4 border-t border-line pt-3">
      <h3 className="mb-1 font-semibold">Enviar escudo de um clube</h3>
      <p className="mb-2 text-sm text-muted">Para clubes sem escudo livre na internet. JPG, PNG ou WEBP; vale para o clube em todos os campeonatos.</p>
      <div className="mb-2 flex flex-wrap items-center gap-3 text-sm">
        <select className="input w-auto" value={chosen} onChange={(e) => setCode(e.target.value)} aria-label="Campeonato">
          {groupCompetitions(available).map((g) => (
            <optgroup key={g.label} label={g.label}>
              {g.items.map((c) => <option key={c.code} value={c.code}>{c.name}</option>)}
            </optgroup>
          ))}
        </select>
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={onlyMissing} onChange={(e) => setOnlyMissing(e.target.checked)} /> Só os sem escudo
        </label>
      </div>
      {upload.error && <div className="mb-2"><Alert>{upload.error instanceof ApiError ? upload.error.message : 'Erro ao enviar o escudo'}</Alert></div>}
      <input
        ref={input}
        type="file"
        accept="image/png,image/jpeg,image/webp"
        className="hidden"
        onChange={(e) => {
          const file = e.target.files?.[0]
          e.target.value = ''
          if (file && target) upload.mutate({ clubId: target.id, file })
        }}
      />
      {clubs.isLoading ? <Spinner /> : list.length === 0 ? (
        <p className="text-sm text-muted">{onlyMissing ? 'Todos os clubes deste campeonato já têm escudo.' : 'Nenhum clube.'}</p>
      ) : (
        <ul className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
          {list.map((c) => (
            <li key={c.id} className="flex items-center gap-2 rounded-btn border border-line p-1.5 text-sm">
              <TeamShield name={c.name} color={c.color} crestUrl={c.crest} size={24} />
              <span className="min-w-0 flex-1 truncate">{c.name}</span>
              <button
                type="button"
                className="press inline-flex items-center gap-1 rounded-btn px-2 py-1 text-xs font-semibold text-primary-ink hover:bg-soft disabled:opacity-50"
                disabled={upload.isPending}
                onClick={() => pick(c)}
              >
                <Upload size={13} strokeWidth={ICON_STROKE} aria-hidden /> {upload.isPending && target?.id === c.id ? 'Enviando…' : 'Enviar escudo'}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
