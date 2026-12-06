// 서버와 같은 규칙으로 입력을 고른다(api.md 1장): 앞뒤 공백을 지운 뒤 유니코드 코드 포인트 수로 센다.

import { trimTripText } from '@/trips/create-trip-validation';

export const QUERY_MAX = 100;

export function codePointLength(value: string): number {
  return [...value].length;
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
