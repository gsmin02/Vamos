// 진행 중인 방장 확정·확정 취소 요청(api.md 7.21)을 후보마다 추적한다.
// 화면이 포커스를 잃거나 다시 만들어져도 요청이 끝날 때까지 같은 후보로 다시 보내지 않도록
// 화면 밖(모듈)에 둔다.

import { useSyncExternalStore } from 'react';

import { confirmCandidate, unconfirmCandidate } from '@/api/endpoints';
import type { CandidateSummary } from '@/api/types';

export type DecisionAction = 'confirm' | 'unconfirm';

type PendingDecision = { tripId: string; action: DecisionAction };

let pending: ReadonlyMap<string, PendingDecision> = new Map();
const changeListeners = new Set<() => void>();
const settleListeners = new Set<(tripId: string) => void>();

function setPending(next: ReadonlyMap<string, PendingDecision>) {
  pending = next;
  changeListeners.forEach((listener) => listener());
}

/**
 * 확정·확정 취소를 보낸다. 같은 후보의 요청이 아직 진행 중이면 보내지 않고 null을 준다.
 * 요청이 끝나면(성공·실패 모두) 그 여행방을 구독한 화면에 알린다.
 */
export function sendDecision(
  tripId: string,
  candidateId: string,
  action: DecisionAction,
): Promise<CandidateSummary> | null {
  if (pending.has(candidateId)) return null;
  setPending(new Map(pending).set(candidateId, { tripId, action }));
  const request =
    action === 'confirm' ? confirmCandidate(candidateId) : unconfirmCandidate(candidateId);
  const settle = () => {
    const next = new Map(pending);
    next.delete(candidateId);
    setPending(next);
    settleListeners.forEach((listener) => listener(tripId));
  };
  request.then(settle, settle);
  return request;
}

function subscribe(listener: () => void) {
  changeListeners.add(listener);
  return () => changeListeners.delete(listener);
}

/** 후보 ID별로 진행 중인 요청. */
export function usePendingDecisions(): ReadonlyMap<string, PendingDecision> {
  return useSyncExternalStore(subscribe, () => pending);
}

/** 요청이 끝날 때마다 그 요청의 여행방 ID로 listener를 부른다. 구독 해제 함수를 준다. */
export function onDecisionSettled(listener: (tripId: string) => void): () => void {
  settleListeners.add(listener);
  return () => settleListeners.delete(listener);
}
