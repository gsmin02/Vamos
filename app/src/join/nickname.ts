// 닉네임 규칙(api.md 7.9): 앞뒤 공백을 지운 뒤 2~12자. 글자 수는 서버처럼 유니코드 코드 포인트 수다(api.md 1장).

export const NICKNAME_RULE = '닉네임을 2~12자로 입력해 주세요.';

/** 규칙에 맞으면 null, 어기면 입력란에 보여 줄 안내 문구. trim한 값을 넘긴다. */
export function validateNickname(nickname: string): string | null {
  const length = [...nickname].length;
  return length >= 2 && length <= 12 ? null : NICKNAME_RULE;
}
