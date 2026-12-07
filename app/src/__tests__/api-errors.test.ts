import { sendRequest } from '@/api/client';
import { getTrip, joinTrip, resolveShare } from '@/api/endpoints';
import { ApiError } from '@/api/errors';
import { getDeviceToken } from '@/auth/device-token';
import { fakeFetch, jsonResponse } from '@/test-utils/fake-fetch';

jest.mock('expo-secure-store', () => jest.requireActual('@/test-utils/fake-secure-store'));
jest.mock('expo-file-system', () => jest.requireActual('@/test-utils/fake-file-system'));

const BASE_URL = 'https://api.test';
process.env.EXPO_PUBLIC_API_BASE_URL = BASE_URL;

beforeAll(async () => {
  fakeFetch(BASE_URL, {
    'POST /v1/devices': [jsonResponse(201, { user_id: 'user-1', device_token: 'device-token-1' })],
  });
  await getDeviceToken();
});

afterEach(() => {
  jest.restoreAllMocks();
});

async function caughtError(request: Promise<unknown>): Promise<ApiError> {
  const error = await request.then(
    () => undefined,
    (reason: unknown) => reason,
  );
  if (!(error instanceof ApiError)) {
    throw new Error(`ApiError가 아님: ${String(error)}`);
  }
  return error;
}

describe('오류 응답 해석(api.md 3장)', () => {
  it('오류 본문의 code, message, field와 HTTP 상태를 담는다', async () => {
    fakeFetch(BASE_URL, {
      'POST /v1/invites/token-1/join': [
        jsonResponse(409, {
          error: { code: 'NICKNAME_TAKEN', message: '이미 쓰는 닉네임이에요.', field: 'nickname' },
        }),
      ],
    });

    const error = await caughtError(joinTrip('token-1', { nickname: '서윤' }));

    expect(error).toMatchObject({
      status: 409,
      code: 'NICKNAME_TAKEN',
      message: '이미 쓰는 닉네임이에요.',
      field: 'nickname',
      retryAfter: null,
    });
  });

  it('입력값 오류가 아니면 field는 null이다', async () => {
    fakeFetch(BASE_URL, {
      'GET /v1/trips/trip-1': [
        jsonResponse(403, {
          error: { code: 'NOT_A_MEMBER', message: '여행방 멤버만 볼 수 있어요.', field: null },
        }),
      ],
    });

    const error = await caughtError(getTrip('trip-1'));

    expect(error).toMatchObject({ status: 403, code: 'NOT_A_MEMBER', field: null });
  });

  it.each([23, {}, undefined])('오류 field가 %j이면 UNEXPECTED_RESPONSE로 본다', async (field) => {
    fakeFetch(BASE_URL, {
      'GET /v1/trips/trip-1': [
        jsonResponse(422, {
          error: { code: 'INVALID_INPUT', message: '입력을 확인해 주세요.', field },
        }),
      ],
    });

    await expect(getTrip('trip-1')).rejects.toMatchObject({
      status: 422,
      code: 'UNEXPECTED_RESPONSE',
      field: null,
    });
  });

  it('429는 Retry-After 헤더의 초를 담는다', async () => {
    fakeFetch(BASE_URL, {
      'POST /v1/shares/share-1/resolve': [
        jsonResponse(
          429,
          { error: { code: 'RATE_LIMITED', message: '잠시 후 다시 시도해 주세요.', field: null } },
          { 'Retry-After': '30' },
        ),
      ],
    });

    const error = await caughtError(resolveShare('share-1'));

    expect(error).toMatchObject({ status: 429, code: 'RATE_LIMITED', retryAfter: 30 });
  });

  it('계약에 없는 오류 코드는 UNEXPECTED_RESPONSE로 본다', async () => {
    fakeFetch(BASE_URL, {
      'GET /v1/trips/trip-1': [
        jsonResponse(418, { error: { code: 'I_AM_A_TEAPOT', message: '주전자', field: null } }),
      ],
    });

    const error = await caughtError(getTrip('trip-1'));

    expect(error).toMatchObject({ status: 418, code: 'UNEXPECTED_RESPONSE', field: null });
  });

  it('JSON이 아닌 오류 응답(프록시의 HTML 등)은 UNEXPECTED_RESPONSE로 본다', async () => {
    fakeFetch(BASE_URL, {
      'GET /v1/trips/trip-1': [
        new Response('<html>Bad Gateway</html>', {
          status: 502,
          headers: { 'Content-Type': 'text/html' },
        }),
      ],
    });

    const error = await caughtError(getTrip('trip-1'));

    expect(error).toMatchObject({ status: 502, code: 'UNEXPECTED_RESPONSE' });
  });

  it('성공 응답의 본문이 JSON이 아니면 UNEXPECTED_RESPONSE로 본다', async () => {
    fakeFetch(BASE_URL, {
      'GET /v1/trips/trip-1': [new Response('not json', { status: 200 })],
    });

    const error = await caughtError(getTrip('trip-1'));

    expect(error).toMatchObject({ status: 200, code: 'UNEXPECTED_RESPONSE' });
  });

  it.each([null, [], 'text', 23, true])(
    '성공 응답 본문 %j가 JSON 객체가 아니면 UNEXPECTED_RESPONSE로 본다',
    async (body) => {
      fakeFetch(BASE_URL, { 'GET /v1/trips/trip-1': [jsonResponse(200, body)] });

      await expect(getTrip('trip-1')).rejects.toMatchObject({
        status: 200,
        code: 'UNEXPECTED_RESPONSE',
      });
    },
  );

  it('서버에 닿지 못하면 상태 없이 NETWORK_ERROR로 본다', async () => {
    fakeFetch(BASE_URL, {
      'GET /v1/trips/trip-1': [new TypeError('Network request failed')],
    });

    const error = await caughtError(getTrip('trip-1'));

    expect(error).toMatchObject({ status: null, code: 'NETWORK_ERROR', field: null });
  });
});

describe('요청 경계', () => {
  it('본문을 JSON으로 바꾸지 못하면 보내지 않고 NETWORK_ERROR가 아닌 원래 오류를 던진다', async () => {
    const requests = fakeFetch(BASE_URL);

    await expect(sendRequest('POST', '/v1/trips', { json: { count: BigInt(1) } })).rejects.toThrow(
      TypeError,
    );
    expect(requests).toHaveLength(0);
  });

  /** 받은 signal이 중단되면 실패하는 fetch. 응답은 오지 않는다. */
  function hangingFetch() {
    return jest.spyOn(globalThis, 'fetch').mockImplementation(
      (_input, init) =>
        new Promise((_resolve, reject) => {
          init?.signal?.addEventListener('abort', () => reject(new Error('aborted')));
        }),
    );
  }

  it('timeoutMs가 지나도 응답이 없으면 요청을 중단하고 NETWORK_ERROR로 본다', async () => {
    jest.useFakeTimers();
    try {
      hangingFetch();
      const request = caughtError(sendRequest('GET', '/health', { timeoutMs: 5000 }));

      await jest.advanceTimersByTimeAsync(5000);

      expect(await request).toMatchObject({ code: 'NETWORK_ERROR', status: null });
    } finally {
      jest.useRealTimers();
    }
  });

  it('호출자가 signal을 중단하면 요청을 멈추고 NETWORK_ERROR로 본다', async () => {
    hangingFetch();
    const controller = new AbortController();
    const request = caughtError(sendRequest('GET', '/health', { signal: controller.signal }));

    controller.abort();

    expect(await request).toMatchObject({ code: 'NETWORK_ERROR' });
  });

  // setTimeout은 0 이하·NaN을 0으로, 2^31-1을 넘는 값(Infinity 포함)을 1로 바꿔 바로 멈춘다.
  it.each([0, -1, NaN, Infinity, 2 ** 31])(
    'timeoutMs가 %p이면 앱의 오류라 보내지 않고 NETWORK_ERROR가 아닌 RangeError를 던진다',
    async (timeoutMs) => {
      const requests = fakeFetch(BASE_URL, { 'GET /health': [jsonResponse(200, {})] });

      await expect(sendRequest('GET', '/health', { timeoutMs })).rejects.toThrow(RangeError);
      expect(requests).toHaveLength(0);
    },
  );

  it('timeoutMs는 setTimeout이 받는 가장 큰 값(2^31-1)까지 쓴다', async () => {
    fakeFetch(BASE_URL, { 'GET /health': [jsonResponse(200, { status: 'ok' })] });

    await expect(sendRequest('GET', '/health', { timeoutMs: 2 ** 31 - 1 })).resolves.toEqual({
      status: 'ok',
    });
  });

  it('제한 시간 안에 온 응답은 그대로 받는다', async () => {
    fakeFetch(BASE_URL, { 'GET /health': [jsonResponse(200, { status: 'ok' })] });

    await expect(sendRequest('GET', '/health', { timeoutMs: 5000 })).resolves.toEqual({
      status: 'ok',
    });
  });
});
