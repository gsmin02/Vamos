// 닉네임 규칙(api.md 7.9): 앞뒤 공백을 지운 뒤 2~12자. 글자 수는 서버처럼 유니코드 코드 포인트 수다(api.md 1장).

export const NICKNAME_RULE = '닉네임을 2~12자로 입력해 주세요.';

/** Unicode White_Space를 앞뒤에서 지운 닉네임을 검사하고, 규칙에 맞으면 null을 돌려준다. */
export function validateNickname(nickname: string): string | null {
  const length = [...nickname].length;
  return length >= 2 && length <= 12 ? null : NICKNAME_RULE;
}
