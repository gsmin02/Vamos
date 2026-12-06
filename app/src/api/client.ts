import { apiBaseUrl } from './config';
import { ApiError, errorFromResponse, unexpectedResponse } from './errors';

export type HttpMethod = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';

export type RequestOptions = {
  /** JSON으로 보낼 본문. undefined인 필드는 빠지고, null인 필드는 null로 간다(JSON.stringify). */
  json?: unknown;
  /** multipart/form-data로 보낼 본문. 경계 문자열이 든 Content-Type은 fetch가 정한다. */
  form?: FormData;
  /** 쿼리 문자열. 배열은 같은 이름으로 여러 번 붙이고, undefined인 항목은 뺀다. */
  query?: Record<string, string | readonly string[] | undefined>;
  /** 기기 토큰. 있으면 Authorization: Bearer 헤더로 보낸다(api.md 2장). */
  token?: string;
  /** 기기 인증을 시작할 때 선택한 서버 주소. */
  baseUrl?: string;
  /** 저장할 토큰처럼 응답에서 바로 사용하는 값과 HTTP 상태에 대한 검사. */
  validateBody?: (body: Record<string, unknown>, status: number) => boolean;
};

/** 바모스 서버에 요청하고 JSON 응답 본문을 돌려준다. 실패하면 ApiError를 던진다. */
export async function sendRequest<T>(
  method: HttpMethod,
  path: string,
  options: RequestOptions = {},
): Promise<T> {
  const response = await exchange(method, path, options);
  const body = parseJson(response.text);
  if (!response.ok) {
    throw errorFromResponse(response.status, body, response.retryAfter);
  }
  if (!isJsonObject(body) || options.validateBody?.(body, response.status) === false) {
    throw unexpectedResponse(response.status);
  }
  return body as T;
}

type ReceivedResponse = { status: number; ok: boolean; retryAfter: string | null; text: string };

async function exchange(
  method: HttpMethod,
  path: string,
  options: RequestOptions,
): Promise<ReceivedResponse> {
  try {
    const response = await fetch(
      (options.baseUrl ?? apiBaseUrl()) + path + queryString(options.query),
      {
        method,
        headers: requestHeaders(options),
        body:
          options.form ?? (options.json === undefined ? undefined : JSON.stringify(options.json)),
      },
    );
    return {
      status: response.status,
      ok: response.ok,
      retryAfter: response.headers.get('Retry-After'),
      text: await response.text(),
    };
  } catch {
    throw new ApiError('NETWORK_ERROR', '서버에 연결하지 못함', null);
  }
}

function requestHeaders(options: RequestOptions): Record<string, string> {
  const headers: Record<string, string> = {};
  if (options.json !== undefined) {
    headers['Content-Type'] = 'application/json';
  }
  if (options.token !== undefined) {
    headers.Authorization = `Bearer ${options.token}`;
  }
  return headers;
}

function queryString(query: RequestOptions['query'] = {}): string {
  const pairs = Object.entries(query).flatMap(([name, value]) => {
    const values = typeof value === 'string' ? [value] : (value ?? []);
    return values.map((item) => `${encodeURIComponent(name)}=${encodeURIComponent(item)}`);
  });
  return pairs.length > 0 ? `?${pairs.join('&')}` : '';
}

function parseJson(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return undefined;
  }
}

function isJsonObject(body: unknown): body is Record<string, unknown> {
  return typeof body === 'object' && body !== null && !Array.isArray(body);
}
