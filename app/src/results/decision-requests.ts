// 진행 중인 방장 확정·확정 취소 요청(api.md 7.21)을 후보마다 추적한다.
// 화면이 포커스를 잃거나 다시 만들어져도 요청이 끝날 때까지 같은 후보로 다시 보내지 않도록
// 화면 밖(모듈)에 둔다.

import { useSyncExternalStore } from 'react';

import { confirmCandidate, unconfirmCandidate } from '@/api/endpoints';

export type DecisionAction = 'confirm' | 'unconfirm';

type PendingDecision = { tripId: string; action: DecisionAction };
type DecisionOutcome = { ok: true } | { ok: false; error: unknown };

let pending: ReadonlyMap<string, PendingDecision> = new Map();
const changeListeners = new Set<() => void>();
const settleListeners = new Set<(tripId: string, outcome: DecisionOutcome) => void>();

function setPending(next: ReadonlyMap<string, PendingDecision>) {
  pending = next;
  changeListeners.forEach((listener) => listener());
}

/**
 * 확정·확정 취소를 보낸다. 같은 후보의 요청이 아직 진행 중이면 건너뛴다.
 * 요청이 끝나면(성공·실패 모두) 그 여행방을 구독한 화면에 알린다.
 */
export function sendDecision(tripId: string, candidateId: string, action: DecisionAction): void {
  if (pending.has(candidateId)) return;
  setPending(new Map(pending).set(candidateId, { tripId, action }));
  const request =
    action === 'confirm' ? confirmCandidate(candidateId) : unconfirmCandidate(candidateId);
  const settle = (outcome: DecisionOutcome) => {
    const next = new Map(pending);
    next.delete(candidateId);
    setPending(next);
    settleListeners.forEach((listener) => listener(tripId, outcome));
  };
  request.then(
    () => settle({ ok: true }),
    (error: unknown) => settle({ ok: false, error }),
  );
}

function subscribe(listener: () => void) {
  changeListeners.add(listener);
  return () => changeListeners.delete(listener);
}

/** 후보 ID별로 진행 중인 요청. */
export function usePendingDecisions(): ReadonlyMap<string, PendingDecision> {
  return useSyncExternalStore(subscribe, () => pending);
}

/** 요청이 끝나면 여행방 ID와 성공·실패를 알린다. 구독 해제 함수를 준다. */
export function onDecisionSettled(
  listener: (tripId: string, outcome: DecisionOutcome) => void,
): () => void {
  settleListeners.add(listener);
  return () => settleListeners.delete(listener);
}
