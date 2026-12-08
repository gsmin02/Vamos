import type { CreateTripRequest } from '@/api/types';

type TripField = Exclude<keyof CreateTripRequest, 'region_code'>;
export type TripFieldErrors = Partial<Record<TripField, string>>;

// Match S-03: Pydantic string constraints use Unicode White_Space.
export function trimTripText(value: string): string {
  return value.replace(/^\p{White_Space}+|\p{White_Space}+$/gu, '');
}

// Python str.strip() also treats U+001C through U+001F as whitespace.
export function trimTripDate(value: string): string | null {
  return (
    value.replace(/^[\p{White_Space}\u001c-\u001f]+|[\p{White_Space}\u001c-\u001f]+$/gu, '') || null
  );
}

function isCalendarDate(value: string): boolean {
  if (!/^(?!0000)\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const date = new Date(`${value}T00:00:00Z`);
  return !Number.isNaN(date.getTime()) && date.toISOString().slice(0, 10) === value;
}

// 서버 TripName·Nickname처럼 제어 문자(U+0000~U+001F, U+007F)는 받지 않는다(api.md 7.5).
const CONTROL_CHARS = /[\u0000-\u001f\u007f]/;

export function validateTrip(input: CreateTripRequest): TripFieldErrors {
  const errors: TripFieldErrors = {};
  const nameLength = [...input.name].length;
  if (nameLength < 1 || nameLength > 30) {
    errors.name = '여행방 이름을 1~30자로 입력해 주세요.';
  } else if (CONTROL_CHARS.test(input.name)) {
    errors.name = '여행방 이름에 쓸 수 없는 문자가 있어요.';
  }
  const nicknameLength = [...input.nickname].length;
  if (nicknameLength < 2 || nicknameLength > 12) {
    errors.nickname = '닉네임을 2~12자로 입력해 주세요.';
  } else if (CONTROL_CHARS.test(input.nickname)) {
    errors.nickname = '닉네임에 쓸 수 없는 문자가 있어요.';
  }
  const regionLength = [...input.region_name].length;
  if (regionLength < 1 || regionLength > 30) {
    errors.region_name = input.region_name
      ? '지역 이름을 1~30자로 입력해 주세요.'
      : '지역을 선택하거나 이름을 입력해 주세요.';
  } else if (CONTROL_CHARS.test(input.region_name)) {
    errors.region_name = '지역 이름에 쓸 수 없는 문자가 있어요.';
  }
  if (input.start_date && !isCalendarDate(input.start_date)) {
    errors.start_date = '시작일을 YYYY-MM-DD 형식의 실제 날짜로 입력해 주세요.';
  }
  if (input.end_date && !isCalendarDate(input.end_date)) {
    errors.end_date = '종료일을 YYYY-MM-DD 형식의 실제 날짜로 입력해 주세요.';
  } else if (
    input.start_date &&
    input.end_date &&
    !errors.start_date &&
    input.start_date > input.end_date
  ) {
    errors.end_date = '종료일은 시작일과 같거나 이후여야 해요.';
  }
  return errors;
}

export function tripFieldFromApi(field: string | null): TripField | null {
  switch (field) {
    case 'region_code':
      return 'region_name';
    case 'name':
    case 'nickname':
    case 'region_name':
    case 'start_date':
    case 'end_date':
      return field;
    default:
      return null;
  }
}
