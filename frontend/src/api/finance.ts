import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, json } from './client'
import type { CashEntry, ChargeMessage, DailyOverview, MyFinance, Collection, Delinquent, FeeCell, FinanceConfig, FinanceOverview, ImportResult, Transparency } from './types'

const invalidateFinance = (qc: ReturnType<typeof useQueryClient>) => qc.invalidateQueries({ queryKey: ['finance'] })

export function useFinanceOverview(year: number) {
  return useQuery({
    queryKey: ['finance', 'overview', year],
    queryFn: () => api<FinanceOverview>(`/finance/overview?year=${year}`),
  })
}

/** Diárias antecipadas dos diaristas por rodada de um mês (YYYY-MM). */
export function useDailyOverview(month: string) {
  return useQuery({ queryKey: ['finance', 'daily', month], queryFn: () => api<DailyOverview>(`/finance/daily?month=${month}-01`) })
}

/** Marca a diária de um diarista numa rodada como paga (ou desfaz). */
export function usePayDaily() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ roundId, playerId, paid }: { roundId: number; playerId: number; paid: boolean }) =>
      api(`/rounds/${roundId}/attendances/${playerId}/paid`, { method: 'PUT', body: json({ paid }) }),
    onSuccess: () => {
      invalidateFinance(qc)
      qc.invalidateQueries({ queryKey: ['rounds'] })
    },
  })
}

/** Tira (charged=false) ou devolve a diária de um diarista numa rodada. */
export function useChargeDaily() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ roundId, playerId, charged }: { roundId: number; playerId: number; charged: boolean }) =>
      api(`/rounds/${roundId}/attendances/${playerId}/charge`, { method: 'PUT', body: json({ charged }) }),
    onSuccess: () => {
      invalidateFinance(qc)
      qc.invalidateQueries({ queryKey: ['rounds'] })
    },
  })
}

/** Inadimplentes (mês atual e anterior) com contato — base da futura cobrança por WhatsApp. */
export function useDelinquents(enabled = true) {
  return useQuery({ queryKey: ['finance', 'delinquents'], queryFn: () => api<Delinquent[]>('/finance/delinquents'), enabled })
}

/** Mensalidades do próprio jogador (qualquer usuário logado). */
export function useMyFinance(year: number) {
  return useQuery({ queryKey: ['finance', 'me', year], queryFn: () => api<MyFinance>(`/finance/me?year=${year}`) })
}

/** Portal da transparência (qualquer usuário logado): caixa, despesas e situação dos mensalistas. */
export function useTransparency(year: number) {
  return useQuery({ queryKey: ['finance', 'transparency', year], queryFn: () => api<Transparency>(`/finance/transparency?year=${year}`) })
}

/** "Para cobrar": quem deve os 2 últimos meses ou só 1 deles. */
export function useToCharge(enabled = true) {
  return useQuery({ queryKey: ['finance', 'to-charge'], queryFn: () => api<Delinquent[]>('/finance/to-charge'), enabled })
}

export function useChargeMessage() {
  return useQuery({ queryKey: ['finance', 'charge-message'], queryFn: () => api<ChargeMessage>('/finance/charge-message') })
}

/** Só o superadmin consegue salvar (a API recusa os demais). */
export function useSaveChargeMessage() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (data: { message: string; pix_key: string | null }) =>
      api<ChargeMessage>('/finance/charge-message', { method: 'PUT', body: json(data) }),
    onSuccess: (data) => qc.setQueryData(['finance', 'charge-message'], data),
  })
}

/** Registra que o administrador abriu a cobrança no WhatsApp (o envio sai do aparelho dele). */
export function useRegisterCharge() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (playerId: number) =>
      api<{ player_id: number; charged_at: string; charged_by: string }>('/finance/charges', {
        method: 'POST',
        body: json({ player_id: playerId }),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['finance', 'delinquents'] })
      qc.invalidateQueries({ queryKey: ['finance', 'to-charge'] })
    },
  })
}

export function useSetFee() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (data: { player_id: number; month: string; amount: string | null; marker: string | null; settled?: boolean }) =>
      api<FeeCell | null>('/finance/fees', { method: 'PUT', body: json(data) }),
    onSuccess: () => invalidateFinance(qc),
  })
}

export function useCashEntries(year: number) {
  return useQuery({
    queryKey: ['finance', 'entries', year],
    queryFn: () => api<CashEntry[]>(`/finance/entries?year=${year}`),
  })
}

export function useSaveEntry() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, data }: { id?: number; data: Omit<CashEntry, 'id'> }) =>
      id
        ? api<CashEntry>(`/finance/entries/${id}`, { method: 'PUT', body: json(data) })
        : api<CashEntry>('/finance/entries', { method: 'POST', body: json(data) }),
    onSuccess: () => invalidateFinance(qc),
  })
}

export function useDeleteEntry() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: number) => api(`/finance/entries/${id}`, { method: 'DELETE' }),
    onSuccess: () => invalidateFinance(qc),
  })
}

export function useCollections() {
  return useQuery({ queryKey: ['finance', 'collections'], queryFn: () => api<Collection[]>('/finance/collections') })
}

export function useCollectionMutations() {
  const qc = useQueryClient()
  const done = { onSuccess: () => invalidateFinance(qc) }
  return {
    create: useMutation({
      mutationFn: (data: { title: string; amount_per_person: string }) =>
        api<Collection>('/finance/collections', { method: 'POST', body: json(data) }),
      ...done,
    }),
    remove: useMutation({
      mutationFn: (id: number) => api(`/finance/collections/${id}`, { method: 'DELETE' }),
      ...done,
    }),
    addItem: useMutation({
      mutationFn: ({ collectionId, ...data }: { collectionId: number; name: string; player_id: number | null }) =>
        api<Collection>(`/finance/collections/${collectionId}/items`, { method: 'POST', body: json(data) }),
      ...done,
    }),
    updateItem: useMutation({
      mutationFn: ({ id, ...data }: { id: number; paid?: boolean; amount?: string; player_id?: number | null }) =>
        api<Collection>(`/finance/collection-items/${id}`, { method: 'PATCH', body: json(data) }),
      ...done,
    }),
    removeItem: useMutation({
      mutationFn: (id: number) => api<Collection>(`/finance/collection-items/${id}`, { method: 'DELETE' }),
      ...done,
    }),
  }
}

export function useSaveFinanceConfig() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (data: FinanceConfig) => api<FinanceConfig>('/finance/config', { method: 'PUT', body: json(data) }),
    onSuccess: () => invalidateFinance(qc),
  })
}

export function useImportSheet() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (file: File) => {
      const body = new FormData()
      body.append('file', file)
      return api<ImportResult>('/finance/import', { method: 'POST', body })
    },
    onSuccess: () => {
      invalidateFinance(qc)
      qc.invalidateQueries({ queryKey: ['players'] })
    },
  })
}
