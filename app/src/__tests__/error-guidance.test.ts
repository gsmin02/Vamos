import { errorGuidance } from '@/api/error-guidance';
import { ApiError, type ClientErrorCode, type ErrorCode } from '@/api/errors';

describe('오류 코드별 안내 문구(설계서 12.4, 15)', () => {
  // api.md 3장의 메시지 예에 설계서 12.4 '앱 처리'의 안내(초대 링크 요청, 다른 닉네임, 방장에게 재요청)를 더했다.
  it.each<[ErrorCode | ClientErrorCode, string]>([
    ['INVALID_URL', '링크를 찾지 못했어요. 장소명을 입력해 주세요.'],
    ['INVALID_INPUT', '입력값을 확인해 주세요.'],
    ['INVALID_CATEGORY', '범주는 1~3개를 골라 주세요.'],
    ['HARD_REASON_REQUIRED', '어려워요를 고르면 사유를 선택해야 해요.'],
    ['INVALID_IMAGE', '이미지는 JPG·PNG 10MB 이하만 올릴 수 있어요.'],
    ['PLACE_NOT_FOUND', '검색 결과가 바뀌었어요. 다시 검색해 주세요.'],
    ['AI_NO_RESULT', 'AI도 찾지 못했어요. 직접 검색해 주세요.'],
    ['UNAUTHORIZED', '다시 시작해 주세요.'],
    ['NOT_A_MEMBER', '여행방 멤버만 볼 수 있어요. 방장에게 초대 링크를 요청해 주세요.'],
    ['HOST_ONLY', '방장만 할 수 있어요.'],
    ['NOT_FOUND', '찾을 수 없어요.'],
    ['NICKNAME_TAKEN', '이미 쓰는 닉네임이에요. 다른 닉네임을 입력해 주세요.'],
    ['CANDIDATE_LOCKED', '확정된 후보는 의사를 바꿀 수 없어요.'],
    ['INVALID_STATE', '이미 처리된 항목이에요.'],
    ['INVITE_EXPIRED', '만료된 초대예요. 방장에게 새 초대 링크를 요청해 주세요.'],
    ['RATE_LIMITED', '잠시 후 다시 시도해 주세요.'],
    ['INTERNAL_ERROR', '잠시 후 다시 시도해 주세요.'],
    ['EXTERNAL_UNAVAILABLE', '지금은 장소를 찾을 수 없어요. 나중에 다시 시도해 주세요.'],
    ['NETWORK_ERROR', '서버에 연결하지 못했어요. 인터넷 연결을 확인해 주세요.'],
    ['UNEXPECTED_RESPONSE', '잠시 후 다시 시도해 주세요.'],
  ])('%s → %s', (code, guidance) => {
    // 서버 message가 아니라 code로 문구를 고른다.
    const error = new ApiError(code, '서버가 보낸 문구', 400);

    expect(errorGuidance(error)).toBe(guidance);
  });

  it('호출 한도에 걸렸고 Retry-After가 있으면 기다릴 초를 안내한다(api.md 3장)', () => {
    const error = new ApiError('RATE_LIMITED', 'limited', 429, null, 30);

    expect(errorGuidance(error)).toBe('30초 뒤에 다시 시도해 주세요.');
  });

  it('ApiError가 아닌 오류는 다시 시도하도록 안내한다', () => {
    expect(errorGuidance(new TypeError('undefined is not a function'))).toBe(
      '잠시 후 다시 시도해 주세요.',
    );
  });
});
