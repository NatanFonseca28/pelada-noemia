import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from './client'
import type { CatalogClub, CatalogCompetition, DrawScenarios } from './types'

/** Campeonatos (football-data.org) para dar nomes de clubes aos times do sorteio. */
export function useCompetitions(enabled = true) {
  return useQuery({ queryKey: ['catalog', 'competitions'], queryFn: () => api<CatalogCompetition[]>('/catalog/competitions'), enabled })
}

/** Só o superadmin: atualiza clubes e escudos em segundo plano (~1,5 min). */
export function useSyncCatalog() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => api<{ message: string }>('/catalog/sync', { method: 'POST' }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['catalog'] }),
  })
}

/** Todos os clubes do catálogo, para escolher na mão o clube de cada time sorteado. */
export function useCatalogClubs(enabled = true) {
  return useQuery({ queryKey: ['catalog', 'clubs'], queryFn: () => api<CatalogClub[]>('/catalog/clubs'), enabled, refetchOnMount: 'always' })
}

/** Só o superadmin: quantos jogadores de linha fecham cada cenário para N goleiros fixos. */
export function useDrawScenarios(goalkeepers: number) {
  return useQuery({ queryKey: ['draw', 'scenarios', goalkeepers], queryFn: () => api<DrawScenarios>(`/draw/scenarios?goalkeepers=${goalkeepers}`) })
}

/** Só o superadmin: baixa do Wikimedia Commons os escudos de Série B, Série C e estaduais (segundo plano). */
export function useSyncCrests() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => api<{ message: string }>('/catalog/sync-crests', { method: 'POST' }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['catalog'] }),
  })
}

/** Só o superadmin: envia o escudo de um clube (vale para o clube em todos os campeonatos). */
export function useUploadCrest() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ clubId, file }: { clubId: number; file: File }) => {
      const body = new FormData()
      body.append('file', file)
      return api<CatalogClub>(`/catalog/clubs/${clubId}/crest`, { method: 'PUT', body })
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ['catalog'] }),
  })
}
