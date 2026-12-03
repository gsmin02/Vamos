import { fakeFetch, jsonResponse, requestLines } from '@/test-utils/fake-fetch';

jest.mock('expo-secure-store', () => jest.requireActual('@/test-utils/fake-secure-store'));

const BASE_URL = 'https://api.test';
process.env.EXPO_PUBLIC_API_BASE_URL = BASE_URL;

const TOKEN_KEY = 'vamos.device_token';

afterEach(() => {
  jest.restoreAllMocks();
});

type Modules = {
  store: typeof import('expo-secure-store');
  auth: typeof import('@/auth/device-token');
  api: typeof import('@/api/endpoints');
};

/** 메모리에 든 토큰과 보안 저장소가 비어 있는 새 모듈을 읽는다(앱을 새로 켠 것과 같다). */
function launchApp(): Modules {
  let modules: Modules | undefined;
  jest.isolateModules(() => {
    /* eslint-disable @typescript-eslint/no-require-imports -- isolateModules 안에서 새 모듈을 읽는다 */
    modules = {
      store: require('expo-secure-store'),
      auth: require('@/auth/device-token'),
      api: require('@/api/endpoints'),
    };
    /* eslint-enable @typescript-eslint/no-require-imports */
  });
  if (!modules) {
    throw new Error('모듈을 읽지 못함');
  }
  return modules;
}

function deviceRegistered(token: string): Response {
  return jsonResponse(201, { user_id: 'user-1', device_token: token });
}

function unauthorized(): Response {
  return jsonResponse(401, {
    error: { code: 'UNAUTHORIZED', message: '다시 시작해 주세요.', field: null },
  });
}

describe('첫 실행 기기 등록(FR-014, 설계서 16.1)', () => {
  it('저장한 토큰이 없으면 기기를 등록하고 토큰을 보안 저장소에 둔다', async () => {
    const { auth, store } = launchApp();
    const requests = fakeFetch(BASE_URL, { 'POST /v1/devices': [deviceRegistered('token-1')] });

    await expect(auth.getDeviceToken()).resolves.toBe('token-1');

    expect(requestLines(requests)).toEqual(['POST /v1/devices']);
    expect(await store.getItemAsync(TOKEN_KEY)).toBe('token-1');
  });

  it('저장한 토큰이 있으면 다시 등록하지 않고 그 토큰을 쓴다', async () => {
    const { auth, store } = launchApp();
    await store.setItemAsync(TOKEN_KEY, 'saved-token');
    const requests = fakeFetch(BASE_URL);

    await expect(auth.getDeviceToken()).resolves.toBe('saved-token');

    expect(requests).toEqual([]);
  });

  it('여러 요청이 함께 토큰을 찾아도 기기 등록은 한 번만 하고 같은 토큰을 붙인다', async () => {
    const { api } = launchApp();
    const requests = fakeFetch(BASE_URL, {
      'POST /v1/devices': [deviceRegistered('token-1')],
      'GET /v1/trips': [jsonResponse(200, { trips: [] })],
      'GET /v1/regions': [jsonResponse(200, { regions: [] })],
    });

    await Promise.all([api.listTrips(), api.listRegions()]);

    expect(requestLines(requests)).toEqual([
      'POST /v1/devices',
      'GET /v1/trips',
      'GET /v1/regions',
    ]);
    expect(requests[1].headers.authorization).toBe('Bearer token-1');
    expect(requests[2].headers.authorization).toBe('Bearer token-1');
  });

  it('등록에 실패하면 다음 요청에서 다시 등록한다', async () => {
    const { auth } = launchApp();
    const requests = fakeFetch(BASE_URL, {
      'POST /v1/devices': [new TypeError('Network request failed'), deviceRegistered('token-1')],
    });

    await expect(auth.getDeviceToken()).rejects.toMatchObject({ code: 'NETWORK_ERROR' });
    await expect(auth.getDeviceToken()).resolves.toBe('token-1');

    expect(requestLines(requests)).toEqual(['POST /v1/devices', 'POST /v1/devices']);
  });
});

describe('예외: 401 재등록(설계서 12.4, api.md 2장)', () => {
  it('401이면 토큰을 지우고 다시 등록한 뒤 같은 요청을 새 토큰으로 한 번 더 보낸다', async () => {
    const { api, store } = launchApp();
    await store.setItemAsync(TOKEN_KEY, 'old-token');
    const requests = fakeFetch(BASE_URL, {
      'GET /v1/trips': [unauthorized(), jsonResponse(200, { trips: [] })],
      'POST /v1/devices': [deviceRegistered('new-token')],
    });

    await expect(api.listTrips()).resolves.toEqual({ trips: [] });

    expect(requestLines(requests)).toEqual(['GET /v1/trips', 'POST /v1/devices', 'GET /v1/trips']);
    expect(requests[0].headers.authorization).toBe('Bearer old-token');
    expect(requests[2].headers.authorization).toBe('Bearer new-token');
    expect(await store.getItemAsync(TOKEN_KEY)).toBe('new-token');
  });

  it('다시 등록에 실패해도 지운 토큰은 쓰지 않고 다음 요청이 다시 등록한다', async () => {
    const { api, store } = launchApp();
    await store.setItemAsync(TOKEN_KEY, 'old-token');
    const requests = fakeFetch(BASE_URL, {
      'GET /v1/trips': [unauthorized(), jsonResponse(200, { trips: [] })],
      'POST /v1/devices': [new TypeError('Network request failed'), deviceRegistered('new-token')],
    });

    await expect(api.listTrips()).rejects.toMatchObject({ code: 'NETWORK_ERROR' });
    expect(await store.getItemAsync(TOKEN_KEY)).toBeNull();

    await expect(api.listTrips()).resolves.toEqual({ trips: [] });
    expect(requestLines(requests)).toEqual([
      'GET /v1/trips',
      'POST /v1/devices',
      'POST /v1/devices',
      'GET /v1/trips',
    ]);
    expect(requests[3].headers.authorization).toBe('Bearer new-token');
  });

  it('새 토큰도 401이면 더 등록하지 않고 UNAUTHORIZED를 던진다', async () => {
    const { api, store } = launchApp();
    await store.setItemAsync(TOKEN_KEY, 'old-token');
    const requests = fakeFetch(BASE_URL, {
      'GET /v1/trips': [unauthorized(), unauthorized()],
      'POST /v1/devices': [deviceRegistered('new-token')],
    });

    await expect(api.listTrips()).rejects.toMatchObject({ code: 'UNAUTHORIZED', status: 401 });

    expect(requestLines(requests)).toEqual(['GET /v1/trips', 'POST /v1/devices', 'GET /v1/trips']);
  });

  it('동시에 받은 401은 등록 한 번으로 묶고 두 요청 모두 새 토큰으로 다시 보낸다', async () => {
    const { api, store } = launchApp();
    await store.setItemAsync(TOKEN_KEY, 'old-token');
    const requests = fakeFetch(BASE_URL, {
      'GET /v1/trips': [unauthorized(), jsonResponse(200, { trips: [] })],
      'GET /v1/regions': [unauthorized(), jsonResponse(200, { regions: [] })],
      'POST /v1/devices': [deviceRegistered('new-token')],
    });

    await expect(Promise.all([api.listTrips(), api.listRegions()])).resolves.toEqual([
      { trips: [] },
      { regions: [] },
    ]);

    const lines = requestLines(requests);
    const registration = lines.indexOf('POST /v1/devices');
    const tokens = requests.map((request) => request.headers.authorization);
    expect(lines.filter((line) => line === 'POST /v1/devices')).toHaveLength(1);
    expect(tokens.slice(0, registration)).toEqual(['Bearer old-token', 'Bearer old-token']);
    expect(tokens.slice(registration + 1)).toEqual(['Bearer new-token', 'Bearer new-token']);
  });

  it('401이 아닌 오류는 다시 등록하지 않는다', async () => {
    const { api, store } = launchApp();
    await store.setItemAsync(TOKEN_KEY, 'old-token');
    const requests = fakeFetch(BASE_URL, {
      'GET /v1/trips/trip-1': [
        jsonResponse(403, {
          error: { code: 'NOT_A_MEMBER', message: '여행방 멤버만 볼 수 있어요.', field: null },
        }),
      ],
    });

    await expect(api.getTrip('trip-1')).rejects.toMatchObject({ code: 'NOT_A_MEMBER' });

    expect(requestLines(requests)).toEqual(['GET /v1/trips/trip-1']);
    expect(await store.getItemAsync(TOKEN_KEY)).toBe('old-token');
  });
});
