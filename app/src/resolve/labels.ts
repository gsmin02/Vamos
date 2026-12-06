// 장소 확인(S6)과 미확인 목록에 보여 주는 값 목록(api.md 4장)의 한국어 이름.

import type { Category, Clue, FailReason, ShareStatus, SourceType } from '@/api/types';

/** 범주 이름. 표시 순서도 이 순서다(api.md 4장). */
export const CATEGORY_LABELS: Record<Category, string> = {
  FOOD: '맛집',
  CAFE: '카페·디저트',
  SIGHT: '관광·산책',
  CULTURE: '체험·문화',
  SHOP: '쇼핑',
  STAY: '숙소',
  ETC: '기타',
};

export const CATEGORIES = Object.keys(CATEGORY_LABELS) as Category[];

/** 어디서 온 공유 항목인지. "{이름}에서 찾았어요"처럼 쓴다. */
export const SOURCE_LABELS: Record<SourceType, string> = {
  INSTAGRAM: '인스타그램 링크',
  NAVER_BLOG: '네이버 블로그 링크',
  NAVER_MAP: '네이버 지도 링크',
  KAKAO_MAP: '카카오맵 링크',
  SCREENSHOT: '스크린샷',
  OTHER: '공유한 내용',
};

/** 미확인 목록의 상태 이름. 확정 전 상태만 나온다(D18). */
export const UNRESOLVED_STATUS_LABELS = {
  RECEIVED: '확인 전',
  NEEDS_CONFIRMATION: '장소 선택 전',
  NEEDS_INPUT: '장소를 찾지 못함',
} satisfies Partial<Record<ShareStatus, string>>;

/** 해석이 NEEDS_INPUT으로 끝난 이유(api.md 4장). */
export const FAIL_REASON_LABELS: Record<FailReason, string> = {
  METADATA_UNAVAILABLE: '링크 내용을 읽지 못했어요.',
  NO_CLUE: '장소 단서를 찾지 못했어요.',
  NO_RESULT: '검색 결과가 없어요.',
  EXTERNAL_TIMEOUT: '장소 검색이 제때 끝나지 않았어요.',
};

/** 단서 하나를 "○○커피 · 해운대점 · 부산"처럼 잇는다. 없는 값은 뺀다. */
export function clueText(clue: Clue): string {
  return [clue.name, clue.branch, clue.region].filter(Boolean).join(' · ');
}
