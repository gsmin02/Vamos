// 닉네임 규칙(api.md 7.9): 앞뒤 공백을 지운 뒤 2~12자. 글자 수는 서버처럼 유니코드 코드 포인트 수다(api.md 1장).
// 서버 Nickname처럼 제어 문자(U+0000~U+001F, U+007F)는 받지 않는다.

export const NICKNAME_RULE = '닉네임을 2~12자로 입력해 주세요.';
export const NICKNAME_CHARACTER_RULE = '닉네임에 쓸 수 없는 문자가 있어요.';

/** 앞뒤 공백을 지운 닉네임의 글자 수가 2~12자인지 본다. */
export function hasNicknameLength(nickname: string): boolean {
  const length = [...nickname].length;
  return length >= 2 && length <= 12;
}

/** Unicode White_Space를 앞뒤에서 지운 닉네임을 검사하고, 규칙에 맞으면 null을 돌려준다. */
export function validateNickname(nickname: string): string | null {
  if (!hasNicknameLength(nickname)) return NICKNAME_RULE;
  return /[\u0000-\u001f\u007f]/.test(nickname) ? NICKNAME_CHARACTER_RULE : null;
}
