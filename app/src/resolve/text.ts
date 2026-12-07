// 서버와 같은 규칙으로 입력을 고른다(api.md 1장): 앞뒤 공백을 지운 뒤 유니코드 코드 포인트 수로 센다.

import { trimTripText } from '@/trips/create-trip-validation';

export const QUERY_MAX = 100;
export const REASON_MAX = 200;

export function codePointLength(value: string): number {
  return [...value].length;
}

const LABEL_MAX = 40;

/** 버튼 접근성 이름에 넣을 항목 이름. 공유 텍스트는 2000자까지라 스크린 리더가 읽을 만큼만 남긴다. */
export function shortLabel(value: string): string {
  const chars = [...value];
  return chars.length > LABEL_MAX ? `${chars.slice(0, LABEL_MAX).join('')}…` : value;
}

/** 검색어(1~100자, D23). 맞으면 보낼 값, 아니면 안내 문구를 준다. */
export function checkQuery(input: string): { query: string } | { error: string } {
  const query = trimTripText(input);
  if (query === '') return { error: '검색어를 입력해 주세요.' };
  if (codePointLength(query) > QUERY_MAX) {
    return { error: `검색어는 ${QUERY_MAX}자 이하로 입력해 주세요.` };
  }
  return { query };
}

/** 추천 이유(0~200자). 비어 있으면 null로 보낸다(api.md 7.15). length는 서버가 셀 글자 수다. */
export function checkReason(
  input: string,
): { reason: string | null; length: number } | { error: string; length: number } {
  const reason = trimTripText(input);
  const length = codePointLength(reason);
  if (length > REASON_MAX) {
    return { error: `추천 이유는 ${REASON_MAX}자 이하로 입력해 주세요.`, length };
  }
  return { reason: reason === '' ? null : reason, length };
}
