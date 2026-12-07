import * as Expo from 'expo';

import { fakeFetch, jsonResponse, requestLines } from '@/test-utils/fake-fetch';
import { createFileSystem } from '@/test-utils/fake-file-system';
import { createSecureStore } from '@/test-utils/fake-secure-store';

const BASE_URL = 'https://api.test';
process.env.EXPO_PUBLIC_API_BASE_URL = BASE_URL;

afterEach(() => {
  process.env.EXPO_PUBLIC_API_BASE_URL = BASE_URL;
  jest.restoreAllMocks();
});

/** 기기의 저장소. 보안 저장소(iOS Keychain)는 앱을 지워도 남고, 앱 파일은 앱과 함께 지워진다. */
type Device = {
  secureStore: ReturnType<typeof createSecureStore>;
  fileSystem: ReturnType<typeof createFileSystem>;
};

type Modules = {
  auth: typeof import('@/auth/device-token');
  api: typeof import('@/api/endpoints');
};

function newDevice(): Device {
  return { secureStore: createSecureStore(), fileSystem: createFileSystem() };
}

/** 앱을 지웠다가 다시 설치한다. 앱 파일은 지워지고 보안 저장소는 남는다. */
function reinstallApp(device: Device): Device {
  return { secureStore: device.secureStore, fileSystem: createFileSystem() };
}

/** 기기에서 앱을 켠다. 앱 모듈을 새로 읽어 메모리의 토큰은 없고, 저장소는 기기의 것을 그대로 쓴다. */
function launchApp(device: Device): Modules {
  let modules: Modules | undefined;
  jest.isolateModules(() => {
    // 앱 모듈은 다시 읽되 Expo 런타임의 전역 fetch 초기화는 반복하지 않는다.
    jest.doMock('expo', () => Expo);
    jest.doMock('expo-secure-store', () => device.secureStore);
    jest.doMock('expo-file-system', () => device.fileSystem);
    /* eslint-disable @typescript-eslint/no-require-imports -- isolateModules 안에서 새 모듈을 읽는다 */
    modules = {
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

/** 앱을 한 번 켜서 기기를 등록해 둔 기기. 이 등록 요청은 테스트의 요청 기록에 들어가지 않는다. */
async function registeredDevice(token: string): Promise<Device> {
  const device = newDevice();
  fakeFetch(BASE_URL, { 'POST /v1/devices': [deviceRegistered(token)] });
  await launchApp(device).auth.getDeviceToken();
  return device;
}

function unauthorized(): Response {
  return jsonResponse(401, {
    error: { code: 'UNAUTHORIZED', message: '다시 시작해 주세요.', field: null },
  });
}

describe('첫 실행 기기 등록(FR-014, 설계서 16.1)', () => {
  it('공개 인증 모듈에서 보관을 건너뛰는 기기 등록을 노출하지 않는다', () => {
    expect(launchApp(newDevice()).auth).not.toHaveProperty('registerDevice');
  });

  it('저장한 토큰이 없으면 기기를 등록하고 토큰을 보안 저장소에 둔다', async () => {
    const device = newDevice();
    const { auth } = launchApp(device);
    const requests = fakeFetch(BASE_URL, { 'POST /v1/devices': [deviceRegistered('token-1')] });

    await expect(auth.getDeviceToken()).resolves.toBe('token-1');

    expect(requestLines(requests)).toEqual(['POST /v1/devices']);
    expect(requests[0].headers.authorization).toBeUndefined();
    expect([...device.secureStore.items.values()]).toEqual([expect.stringMatching(/:token-1$/)]);
  });

  it('앱을 다시 켜면 저장한 토큰을 쓰고 다시 등록하지 않는다', async () => {
    const device = await registeredDevice('token-1');
    const requests = fakeFetch(BASE_URL);

    await expect(launchApp(device).auth.getDeviceToken()).resolves.toBe('token-1');

    expect(requests).toEqual([]);
  });

  it('앱을 지우고 다시 설치하면 보안 저장소에 남은 토큰을 버리고 새로 등록한다(설계서 13.2)', async () => {
    const device = reinstallApp(await registeredDevice('previous-token'));
    const requests = fakeFetch(BASE_URL, { 'POST /v1/devices': [deviceRegistered('new-token')] });

    await expect(launchApp(device).auth.getDeviceToken()).resolves.toBe('new-token');
    // 다시 설치한 뒤에는 일반 재시작과 같다.
    await expect(launchApp(device).auth.getDeviceToken()).resolves.toBe('new-token');

    expect(requestLines(requests)).toEqual(['POST /v1/devices']);
    expect([...device.secureStore.items.values()]).toEqual([expect.stringMatching(/:new-token$/)]);
  });

  it('iOS Keychain 상수가 있으면 이 기기에서 잠금 해제된 동안만 읽도록 토큰을 저장한다', async () => {
    const device = newDevice();
    Object.assign(device.secureStore, { WHEN_UNLOCKED_THIS_DEVICE_ONLY: 6 });
    const save = jest.spyOn(device.secureStore, 'setItemAsync');
    fakeFetch(BASE_URL, { 'POST /v1/devices': [deviceRegistered('token-1')] });

    await launchApp(device).auth.getDeviceToken();

    expect(save).toHaveBeenCalledWith(expect.any(String), expect.stringMatching(/:token-1$/), {
      keychainAccessible: 6,
    });
  });

  it('여러 요청이 함께 토큰을 찾아도 기기 등록은 한 번만 하고 같은 토큰을 붙인다', async () => {
    const { api } = launchApp(newDevice());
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
    const { auth } = launchApp(newDevice());
    const requests = fakeFetch(BASE_URL, {
      'POST /v1/devices': [new TypeError('Network request failed'), deviceRegistered('token-1')],
    });

    await expect(auth.getDeviceToken()).rejects.toMatchObject({ code: 'NETWORK_ERROR' });
    await expect(auth.getDeviceToken()).resolves.toBe('token-1');

    expect(requestLines(requests)).toEqual(['POST /v1/devices', 'POST /v1/devices']);
  });

  it.each([{}, { device_token: '' }, { device_token: '  ' }, { device_token: 23 }])(
    '잘못된 등록 응답 %j의 토큰은 보관하지 않고 다음 요청에서 다시 등록한다',
    async (body) => {
      const device = newDevice();
      const { auth } = launchApp(device);
      const requests = fakeFetch(BASE_URL, {
        'POST /v1/devices': [jsonResponse(201, body), deviceRegistered('new-token')],
      });

      await expect(auth.getDeviceToken()).rejects.toMatchObject({
        status: 201,
        code: 'UNEXPECTED_RESPONSE',
      });
      expect(device.secureStore.items.size).toBe(0);
      await expect(auth.getDeviceToken()).resolves.toBe('new-token');
      expect(requestLines(requests)).toEqual(['POST /v1/devices', 'POST /v1/devices']);
    },
  );

  it('서버를 바꾸면 별도 토큰을 쓰고 재설치 전까지 서버마다 계정을 유지한다', async () => {
    const device = await registeredDevice('token-a');
    const { api } = launchApp(device);
    await expect(launchApp(device).auth.getDeviceToken()).resolves.toBe('token-a');

    const serverB = 'https://other.test';
    process.env.EXPO_PUBLIC_API_BASE_URL = serverB;
    const requestsB = fakeFetch(serverB, {
      'POST /v1/devices': [deviceRegistered('token-b')],
      'GET /v1/trips': [jsonResponse(200, { trips: [] })],
    });

    await api.listTrips();
    expect(requestLines(requestsB)).toEqual(['POST /v1/devices', 'GET /v1/trips']);
    expect(requestsB[1].headers.authorization).toBe('Bearer token-b');

    process.env.EXPO_PUBLIC_API_BASE_URL = BASE_URL + '/';
    const requestsA = fakeFetch(BASE_URL, { 'GET /v1/trips': [jsonResponse(200, { trips: [] })] });
    await api.listTrips();
    expect(requestLines(requestsA)).toEqual(['GET /v1/trips']);
    expect(requestsA[0].headers.authorization).toBe('Bearer token-a');

    const reinstalled = reinstallApp(device);
    fakeFetch(BASE_URL, { 'POST /v1/devices': [deviceRegistered('new-a')] });
    await expect(launchApp(reinstalled).auth.getDeviceToken()).resolves.toBe('new-a');

    process.env.EXPO_PUBLIC_API_BASE_URL = serverB;
    fakeFetch(serverB, { 'POST /v1/devices': [deviceRegistered('new-b')] });
    await expect(launchApp(reinstalled).auth.getDeviceToken()).resolves.toBe('new-b');
  });
});

describe('예외: 401 재등록(설계서 12.4, api.md 2장)', () => {
  it('503 UNAUTHORIZED를 받으면 계정을 보존하고 여행방 생성을 다시 보내지 않는다', async () => {
    const device = await registeredDevice('saved-token');
    const { api, auth } = launchApp(device);
    const requests = fakeFetch(BASE_URL, {
      'POST /v1/trips': [
        jsonResponse(503, {
          error: { code: 'UNAUTHORIZED', message: '다시 시작해 주세요.', field: null },
        }),
        jsonResponse(201, {}),
      ],
      'POST /v1/devices': [deviceRegistered('replacement-token')],
    });

    await expect(
      api.createTrip({
        name: '부산 여행',
        region_code: 'BUSAN',
        region_name: '부산',
        start_date: '2026-12-20',
        end_date: '2026-12-22',
        nickname: '서윤',
      }),
    ).rejects.toMatchObject({ status: 503, code: 'UNAUTHORIZED' });

    expect(requestLines(requests)).toEqual(['POST /v1/trips']);
    await expect(auth.getDeviceToken()).resolves.toBe('saved-token');
    await expect(launchApp(device).auth.getDeviceToken()).resolves.toBe('saved-token');
  });

  it('401이면 토큰을 지우고 다시 등록한 뒤 같은 요청을 새 토큰으로 한 번 더 보낸다', async () => {
    const device = await registeredDevice('old-token');
    const { api } = launchApp(device);
    const requests = fakeFetch(BASE_URL, {
      'GET /v1/trips': [unauthorized(), jsonResponse(200, { trips: [] })],
      'POST /v1/devices': [deviceRegistered('new-token')],
    });

    await expect(api.listTrips()).resolves.toEqual({ trips: [] });

    expect(requestLines(requests)).toEqual(['GET /v1/trips', 'POST /v1/devices', 'GET /v1/trips']);
    expect(requests[0].headers.authorization).toBe('Bearer old-token');
    expect(requests[2].headers.authorization).toBe('Bearer new-token');
    expect([...device.secureStore.items.values()]).toEqual([expect.stringMatching(/:new-token$/)]);
  });

  it('다시 등록에 실패해도 지운 토큰은 쓰지 않고 다음 요청이 다시 등록한다', async () => {
    const device = await registeredDevice('old-token');
    const { api } = launchApp(device);
    const requests = fakeFetch(BASE_URL, {
      'GET /v1/trips': [unauthorized(), jsonResponse(200, { trips: [] })],
      'POST /v1/devices': [new TypeError('Network request failed'), deviceRegistered('new-token')],
    });

    await expect(api.listTrips()).rejects.toMatchObject({ code: 'NETWORK_ERROR' });
    expect(device.secureStore.items.size).toBe(0);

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
    const { api } = launchApp(await registeredDevice('old-token'));
    const requests = fakeFetch(BASE_URL, {
      'GET /v1/trips': [unauthorized(), unauthorized()],
      'POST /v1/devices': [deviceRegistered('new-token')],
    });

    await expect(api.listTrips()).rejects.toMatchObject({ code: 'UNAUTHORIZED', status: 401 });

    expect(requestLines(requests)).toEqual(['GET /v1/trips', 'POST /v1/devices', 'GET /v1/trips']);
  });

  it('동시에 받은 401은 등록 한 번으로 묶고 두 요청 모두 새 토큰으로 다시 보낸다', async () => {
    const { api } = launchApp(await registeredDevice('old-token'));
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
    const device = await registeredDevice('old-token');
    const { api } = launchApp(device);
    const requests = fakeFetch(BASE_URL, {
      'GET /v1/trips/trip-1': [
        jsonResponse(403, {
          error: { code: 'NOT_A_MEMBER', message: '여행방 멤버만 볼 수 있어요.', field: null },
        }),
      ],
    });

    await expect(api.getTrip('trip-1')).rejects.toMatchObject({ code: 'NOT_A_MEMBER' });

    expect(requestLines(requests)).toEqual(['GET /v1/trips/trip-1']);
    expect([...device.secureStore.items.values()]).toEqual([expect.stringMatching(/:old-token$/)]);
  });
});
