// 결과(S9)·확정 목록(S10)에 보여 주는 값 목록(api.md 4장)과 묶음(api.md 9장)의 한국어 이름.

import type { HardReason, HardReasonCount, SourceType } from '@/api/types';

/** 확정 목록의 원문 링크 이름. "{이름} 원문 열기"처럼 쓴다. */
export const SOURCE_NAMES: Record<SourceType, string> = {
  INSTAGRAM: '인스타그램',
  NAVER_BLOG: '네이버 블로그',
  NAVER_MAP: '네이버 지도',
  KAKAO_MAP: '카카오맵',
  SCREENSHOT: '스크린샷',
  OTHER: '웹 페이지',
};

/** 앱 밖에서 열어도 되는 링크인지. http·https만 연다(javascript: 등 다른 스킴은 열지 않는다). */
export function isSafeLink(url: string | null): url is string {
  return url !== null && /^https?:\/\/\S+$/i.test(url);
}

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
