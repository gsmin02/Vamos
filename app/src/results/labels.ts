// 결과(S9)·확정 목록(S10)에 보여 주는 값 목록(api.md 4장)과 묶음(api.md 9장)의 한국어 이름.

import type { HardReason, HardReasonCount } from '@/api/types';

export const HARD_REASON_LABELS: Record<HardReason, string> = {
  BUDGET: '예산',
  DIET: '식단',
  DISTANCE: '이동·거리',
  SCHEDULE: '일정·시간',
  PREFERENCE: '취향',
  OTHER: '기타',
};

/** 집계 묶음. 화면에 보여 주는 순서도 이 순서다(설계서 10.3). */
export const RESULT_GROUPS = [
  { key: 'agreeable', label: '합의 가능' },
  { key: 'needs_discussion', label: '조율 필요' },
  { key: 'low_interest', label: '관심 낮음' },
] as const;

/** "식단 1 · 예산 1"처럼 사유별 인원을 잇는다. */
export function hardReasonText(reasons: HardReasonCount[]): string {
  return reasons.map(({ reason, count }) => `${HARD_REASON_LABELS[reason]} ${count}`).join(' · ');
}
