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
