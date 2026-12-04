// 오류 응답(api.md 3장)을 해석한 결과. 앱은 code로 처리 방법을 정한다.

const ERROR_CODES = [
  'INVALID_URL',
  'INVALID_INPUT',
  'INVALID_CATEGORY',
  'HARD_REASON_REQUIRED',
  'INVALID_IMAGE',
  'PLACE_NOT_FOUND',
  'AI_NO_RESULT',
  'UNAUTHORIZED',
  'NOT_A_MEMBER',
  'HOST_ONLY',
  'NOT_FOUND',
  'NICKNAME_TAKEN',
  'CANDIDATE_LOCKED',
  'INVALID_STATE',
  'INVITE_EXPIRED',
  'RATE_LIMITED',
  'INTERNAL_ERROR',
  'EXTERNAL_UNAVAILABLE',
] as const;

/** api.md 3장의 오류 코드 */
export type ErrorCode = (typeof ERROR_CODES)[number];

/**
 * 서버의 오류 본문이 없을 때 앱이 붙이는 코드.
 * NETWORK_ERROR는 서버에 닿지 못한 경우, UNEXPECTED_RESPONSE는 응답이 계약 형식이 아닌 경우(프록시 오류 페이지 등)다.
 */
export type ClientErrorCode = 'NETWORK_ERROR' | 'UNEXPECTED_RESPONSE';

export class ApiError extends Error {
  readonly code: ErrorCode | ClientErrorCode;
  /** HTTP 상태. 서버에 닿지 못했으면 null이다. */
  readonly status: number | null;
  /** 입력값 오류일 때 문제가 된 요청 필드 이름 */
  readonly field: string | null;
  /** 429 응답의 Retry-After(초) */
  readonly retryAfter: number | null;

  constructor(
    code: ErrorCode | ClientErrorCode,
    message: string,
    status: number | null,
    field: string | null = null,
    retryAfter: number | null = null,
  ) {
    super(message);
    this.name = 'ApiError';
    this.code = code;
    this.status = status;
    this.field = field;
    this.retryAfter = retryAfter;
  }
}

type ErrorBody = { error: { code: ErrorCode; message: string; field: string | null } };

/** 성공하지 못한 응답을 ApiError로 바꾼다. body는 JSON으로 읽은 본문이고, 읽지 못했으면 undefined다. */
export function errorFromResponse(
  status: number,
  body: unknown,
  retryAfterHeader: string | null,
): ApiError {
  if (!isErrorBody(body)) {
    return unexpectedResponse(status);
  }
  const { code, message, field } = body.error;
  return new ApiError(code, message, status, field, parseRetryAfter(retryAfterHeader));
}

export function unexpectedResponse(status: number): ApiError {
  return new ApiError('UNEXPECTED_RESPONSE', `계약 형식이 아닌 응답(HTTP ${status})`, status);
}

function isErrorBody(body: unknown): body is ErrorBody {
  const error = (body as Partial<ErrorBody> | null | undefined)?.error;
  return (
    typeof error?.message === 'string' &&
    ERROR_CODES.includes(error.code) &&
    (typeof error.field === 'string' || error.field === null)
  );
}

function parseRetryAfter(header: string | null): number | null {
  return header !== null && /^\d+$/.test(header) ? Number(header) : null;
}
