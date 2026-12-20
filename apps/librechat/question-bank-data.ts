import { useEffect } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import type { components } from '@leornian/api-contracts';
import { nativeRequest, nativeStore } from './native-client.mjs';

type Schema = components['schemas'];
export type BankTarget = { planId: string; revision: number; nodeKey: string };
export const ongoing = (status: Schema['BankPack']['status']) =>
  ['authoring', 'blind_solving', 'qualifying', 'reviewing', 'ready'].includes(status);

export function bankTarget(search: string): BankTarget | null {
  const params = new URLSearchParams(search);
  const planId = params.get('bankPlan'), revision = Number(params.get('bankRev')), nodeKey = params.get('bankNode');
  return planId && nodeKey && Number.isSafeInteger(revision) && revision > 0 ? { planId, revision, nodeKey } : null;
}

export function bankLocation(pathname: string, search: string, target: BankTarget | null) {
  const params = new URLSearchParams(search);
  if (target) {
    params.set('bankPlan', target.planId); params.set('bankRev', String(target.revision)); params.set('bankNode', target.nodeKey);
  } else {
    for (const key of ['bankPlan', 'bankRev', 'bankNode']) params.delete(key);
  }
  return { pathname: pathname.startsWith('/c/') ? pathname : '/c/new', search: params.toString() };
}

export function useBankUpdates() {
  const query = useQueryClient();
  useEffect(() => nativeStore.onBankUpdate((actorId: string, packId: string | null) => {
    const key = ['question-bank', actorId];
    const invalidate = async (queryKey: string[]) => {
      await query.cancelQueries({ queryKey, fetchStatus: 'fetching', predicate: (entry) => entry.state.data === undefined });
      await query.invalidateQueries({ queryKey });
    };
    void invalidate([...key, 'directory']);
    void invalidate(packId ? [...key, 'report', packId] : [...key, 'report']);
  }), [query]);
}

export function bankDirectoryQuery(actorId: string, plan: Schema['LearningPlan']) {
  const queryKey = ['question-bank', actorId, 'directory', plan.id, (plan.active ?? plan.latest).revision];
  return {
    queryKey,
    queryFn: ({ signal }: { signal?: AbortSignal }): Promise<Schema['BankNode'][]> =>
      nativeRequest(`/v1/plans/${encodeURIComponent(plan.id)}/question-bank`, { signal }),
    staleTime: Infinity, retry: false,
  };
}

export function useBankDirectory(actorId: string, plan: Schema['LearningPlan']) {
  const options = bankDirectoryQuery(actorId, plan);
  const cacheTime = useQueryClient().getQueryDefaults(options.queryKey)?.cacheTime ?? 0;
  return useQuery<Schema['BankNode'][], Error>({ ...options, cacheTime });
}

export function useGenerationReport(actorId: string, packId: string) {
  return useQuery<Schema['GenerationReport'], Error>({
    queryKey: ['question-bank', actorId, 'report', packId],
    queryFn: ({ signal }) => nativeRequest(`/v1/packs/${encodeURIComponent(packId)}/generation`, { signal }),
    staleTime: Infinity, cacheTime: 0, retry: false,
    refetchInterval: (report) => report && ongoing(report.status) ? 3000 : false,
  });
}
