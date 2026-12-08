// 진행 중인 방장 확정·확정 취소 요청(api.md 7.21)을 후보마다 추적한다.
// 화면이 포커스를 잃거나 다시 만들어져도 요청이 끝날 때까지 같은 후보로 다시 보내지 않도록
// 화면 밖(모듈)에 둔다.

import { useSyncExternalStore } from 'react';

import { confirmCandidate, unconfirmCandidate } from '@/api/endpoints';
import { ApiError, type ClientErrorCode, type ErrorCode } from '@/api/errors';

export type DecisionAction = 'confirm' | 'unconfirm';

type PendingDecision = { tripId: string; action: DecisionAction };
type DecisionOutcome = { ok: true } | { ok: false; error: unknown };

// 서버가 요청을 거절해 화면의 역할·후보 상태가 서버와 어긋났을 수 있다는 뜻의 오류(api.md 3장).
// 연결 실패나 서버 오류는 상태가 바뀌지 않았으므로 다시 읽지 않는다.
const STALE_STATE_CODES: ReadonlySet<ErrorCode | ClientErrorCode> = new Set([
  'NOT_A_MEMBER',
  'HOST_ONLY',
  'NOT_FOUND',
  'INVALID_STATE',
]);

/** 요청이 끝난 뒤 화면이 목록을 다시 읽어야 하는지. 성공했거나 서버 상태와 어긋났을 때만 그렇다. */
export function needsReload(outcome: DecisionOutcome): boolean {
  return (
    outcome.ok || (outcome.error instanceof ApiError && STALE_STATE_CODES.has(outcome.error.code))
  );
}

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
