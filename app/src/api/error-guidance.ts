// 오류 코드별 안내 문구(설계서 12.4, 15). 화면은 서버의 message 대신 이 문구를 보여 준다(D30).
// api.md 3장의 메시지 예를 따르고, 설계서 12.4의 '앱 처리'가 사용자 안내인 코드는 할 일을 덧붙인다.
// 버튼 숨김·입력란 표시·잠금 표시처럼 화면이 직접 하는 처리는 각 화면이 code와 field로 한다.

import { ApiError, type ClientErrorCode, type ErrorCode } from './errors';

const RETRY_LATER = '잠시 후 다시 시도해 주세요.';

const GUIDANCE: Record<ErrorCode | ClientErrorCode, string> = {
  INVALID_URL: '링크를 찾지 못했어요. 장소명을 입력해 주세요.',
  INVALID_INPUT: '입력값을 확인해 주세요.',
  INVALID_CATEGORY: '범주는 1~3개를 골라 주세요.',
  HARD_REASON_REQUIRED: '어려워요를 고르면 사유를 선택해야 해요.',
  INVALID_IMAGE: '이미지는 JPG·PNG 10MB 이하만 올릴 수 있어요.',
  PLACE_NOT_FOUND: '검색 결과가 바뀌었어요. 다시 검색해 주세요.',
  AI_NO_RESULT: 'AI도 찾지 못했어요. 직접 검색해 주세요.',
  // 앱이 토큰을 지우고 다시 등록했는데도 401이면 보여 준다(auth/device-token.ts).
  UNAUTHORIZED: '다시 시작해 주세요.',
  NOT_A_MEMBER: '여행방 멤버만 볼 수 있어요. 방장에게 초대 링크를 요청해 주세요.',
  HOST_ONLY: '방장만 할 수 있어요.',
  NOT_FOUND: '찾을 수 없어요.',
  NICKNAME_TAKEN: '이미 쓰는 닉네임이에요. 다른 닉네임을 입력해 주세요.',
  CANDIDATE_LOCKED: '확정된 후보는 의사를 바꿀 수 없어요.',
  INVALID_STATE: '이미 처리된 항목이에요.',
  INVITE_EXPIRED: '만료된 초대예요. 방장에게 새 초대 링크를 요청해 주세요.',
  RATE_LIMITED: RETRY_LATER,
  INTERNAL_ERROR: RETRY_LATER,
  EXTERNAL_UNAVAILABLE: '지금은 장소를 찾을 수 없어요. 나중에 다시 시도해 주세요.',
  NETWORK_ERROR: '서버에 연결하지 못했어요. 인터넷 연결을 확인해 주세요.',
  UNEXPECTED_RESPONSE: RETRY_LATER,
};

/**
 * 화면에 보여 줄 오류 안내 문구. ApiError가 아닌 오류(앱 내부 오류)는 다시 시도하도록 안내한다.
 * 호출 한도에 걸렸고 Retry-After가 있으면 기다릴 초를 알린다(api.md 3장).
 */
export function errorGuidance(error: unknown): string {
  if (!(error instanceof ApiError)) return RETRY_LATER;
  if (error.code === 'RATE_LIMITED' && error.retryAfter) {
    return `${error.retryAfter}초 뒤에 다시 시도해 주세요.`;
  }
  return GUIDANCE[error.code];
}
