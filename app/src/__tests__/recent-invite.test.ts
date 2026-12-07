import * as Expo from 'expo';

import { fakeFetch, jsonResponse, requestLines } from '@/test-utils/fake-fetch';
import { createFileSystem } from '@/test-utils/fake-file-system';
import { createSecureStore } from '@/test-utils/fake-secure-store';

const BASE_URL = 'https://api.test';
process.env.EXPO_PUBLIC_API_BASE_URL = BASE_URL;

const TRIP_ID = 'b89bfa96-cf56-44bc-99fa-1364b859042a';
const invite = { url: 'https://api.test/i/fake-token', expires_at: '2099-12-31T10:00:00Z' };
const expired = { url: 'https://api.test/i/old-token', expires_at: '2025-01-01T00:00:00Z' };

/** 기기의 저장소. 보안 저장소(iOS Keychain)는 앱을 지워도 남고, 앱 파일은 앱과 함께 지워진다. */
type Device = {
  secureStore: ReturnType<typeof createSecureStore> & { WHEN_UNLOCKED_THIS_DEVICE_ONLY?: number };
  fileSystem: ReturnType<typeof createFileSystem>;
};

function newDevice(): Device {
  return { secureStore: createSecureStore(), fileSystem: createFileSystem() };
}

/** 기기에서 앱을 켠다. 앱 모듈을 새로 읽어 메모리의 링크는 없고, 저장소는 기기의 것을 그대로 쓴다. */
function launchApp(device: Device): typeof import('@/trips/recent-invite') {
  let module: typeof import('@/trips/recent-invite') | undefined;
  jest.isolateModules(() => {
    jest.doMock('expo', () => Expo);
    jest.doMock('expo-secure-store', () => device.secureStore);
    jest.doMock('expo-file-system', () => device.fileSystem);
    // eslint-disable-next-line @typescript-eslint/no-require-imports -- isolateModules 안에서 새 모듈을 읽는다
    module = require('@/trips/recent-invite');
  });
  if (!module) {
    throw new Error('모듈을 읽지 못함');
  }
  return module;
}

/** 앱을 켜고 최근 초대 링크 모듈과 같은 실행의 API 모듈을 함께 돌려준다. */
function launchAppWithApi(device: Device): {
  invites: typeof import('@/trips/recent-invite');
  api: typeof import('@/api/endpoints');
} {
  let modules: ReturnType<typeof launchAppWithApi> | undefined;
  jest.isolateModules(() => {
    jest.doMock('expo', () => Expo);
    jest.doMock('expo-secure-store', () => device.secureStore);
    jest.doMock('expo-file-system', () => device.fileSystem);
    /* eslint-disable @typescript-eslint/no-require-imports -- isolateModules 안에서 새 모듈을 읽는다 */
    modules = { invites: require('@/trips/recent-invite'), api: require('@/api/endpoints') };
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

afterEach(() => jest.restoreAllMocks());

describe('최근 초대 링크 보관', () => {
  it('설치 표식을 붙여 저장하고 앱을 다시 켜도 읽는다', async () => {
    const device = newDevice();
    await launchApp(device).saveRecentInvite(TRIP_ID, invite);

    expect([...device.secureStore.items.values()]).toEqual([
      expect.stringMatching(/^[0-9a-f-]{36}:\{/),
    ]);
    await expect(launchApp(device).loadRecentInvite(TRIP_ID)).resolves.toEqual({
      invite,
      storageError: false,
    });
  });

  it('앱을 지우고 다시 설치하면 이전 설치의 링크를 지우고 없는 것으로 본다(설계서 13.2)', async () => {
    const device = newDevice();
    await launchApp(device).saveRecentInvite(TRIP_ID, invite);
    const reinstalled = { secureStore: device.secureStore, fileSystem: createFileSystem() };

    await expect(launchApp(reinstalled).loadRecentInvite(TRIP_ID)).resolves.toEqual({
      invite: null,
      storageError: false,
    });
    expect(device.secureStore.items.size).toBe(0);
  });

  it('만료된 링크는 만료 안내를 위해 돌려주되 보안 저장소에서 지운다', async () => {
    const device = newDevice();
    const app = launchApp(device);
    await app.saveRecentInvite(TRIP_ID, expired);

    await expect(app.loadRecentInvite(TRIP_ID)).resolves.toEqual({
      invite: expired,
      storageError: false,
    });
    expect(device.secureStore.items.size).toBe(0);
    await expect(app.loadRecentInvite(TRIP_ID)).resolves.toEqual({
      invite: null,
      storageError: false,
    });
  });

  it('저장에 실패해 메모리에만 둔 링크도 만료되면 지운다', async () => {
    const device = newDevice();
    // 앱 모듈은 읽을 때 저장소 함수를 복사하므로 앱을 켜기 전에 바꾼다.
    jest
      .spyOn(device.secureStore, 'setItemAsync')
      .mockRejectedValueOnce(new Error('storage unavailable'));
    const app = launchApp(device);
    await expect(app.saveRecentInvite(TRIP_ID, expired)).resolves.toBe(false);

    await expect(app.loadRecentInvite(TRIP_ID)).resolves.toEqual({
      invite: expired,
      storageError: false,
    });
    await expect(app.loadRecentInvite(TRIP_ID)).resolves.toEqual({
      invite: null,
      storageError: false,
    });
  });

  it('잊은 여행방의 링크를 보안 저장소와 메모리에서 지운다', async () => {
    const device = newDevice();
    const app = launchApp(device);
    await app.saveRecentInvite(TRIP_ID, invite);

    await app.forgetRecentInvite(TRIP_ID);

    expect(device.secureStore.items.size).toBe(0);
    await expect(app.loadRecentInvite(TRIP_ID)).resolves.toEqual({
      invite: null,
      storageError: false,
    });
  });
});

describe('401 재등록 뒤 이전 신원의 링크(D30)', () => {
  /** 기기를 등록하고 여행방 링크를 저장한 뒤, 다음 요청이 401을 받아 기기를 다시 등록한 실행. */
  async function reregisteredAfterSaving(device: Device, failSave = false) {
    if (failSave) {
      // 앱 모듈은 읽을 때 저장소 함수를 복사하므로 앱을 켜기 전에 바꾼다. 기기 토큰은 저장한다.
      const { setItemAsync } = device.secureStore;
      jest
        .spyOn(device.secureStore, 'setItemAsync')
        .mockImplementation(async (key, value) =>
          key.startsWith('vamos.trip_invite.')
            ? Promise.reject(new Error('storage unavailable'))
            : setItemAsync(key, value),
        );
    }
    const app = launchAppWithApi(device);
    const requests = fakeFetch(BASE_URL, {
      'POST /v1/devices': [deviceRegistered('old-token'), deviceRegistered('new-token')],
      'GET /v1/trips': [
        jsonResponse(200, { trips: [] }),
        unauthorized(),
        jsonResponse(200, { trips: [] }),
      ],
    });
    await app.api.listTrips();
    await expect(app.invites.saveRecentInvite(TRIP_ID, invite)).resolves.toBe(!failSave);
    await app.api.listTrips();
    expect(requestLines(requests)).toEqual([
      'POST /v1/devices',
      'GET /v1/trips',
      'GET /v1/trips',
      'POST /v1/devices',
      'GET /v1/trips',
    ]);
    return app;
  }

  function storedInvites(device: Device): string[] {
    return [...device.secureStore.items.keys()].filter((key) =>
      key.startsWith('vamos.trip_invite.'),
    );
  }

  it('다시 등록하면 이전 신원이 저장한 링크를 열기 전에 보안 저장소에서 지운다', async () => {
    const device = newDevice();
    await reregisteredAfterSaving(device);

    expect(storedInvites(device)).toEqual([]);
  });

  it('다시 등록한 뒤에는 이전 신원의 링크를 없는 것으로 본다', async () => {
    const device = newDevice();
    const { invites } = await reregisteredAfterSaving(device);

    await expect(invites.loadRecentInvite(TRIP_ID)).resolves.toEqual({
      invite: null,
      storageError: false,
    });
    await expect(launchApp(device).loadRecentInvite(TRIP_ID)).resolves.toEqual({
      invite: null,
      storageError: false,
    });
  });

  it('저장에 실패해 메모리에만 둔 이전 신원의 링크도 다시 등록한 뒤에는 쓰지 않는다', async () => {
    const device = newDevice();
    const { invites } = await reregisteredAfterSaving(device, true);

    await expect(invites.loadRecentInvite(TRIP_ID)).resolves.toEqual({
      invite: null,
      storageError: false,
    });
  });

  it('다시 등록한 뒤 새 신원으로 저장한 링크는 앱을 다시 켜도 읽는다', async () => {
    const device = newDevice();
    const { invites } = await reregisteredAfterSaving(device);
    const next = { url: 'https://api.test/i/next-token', expires_at: '2099-12-31T10:00:00Z' };
    await invites.saveRecentInvite(TRIP_ID, next);

    await expect(launchApp(device).loadRecentInvite(TRIP_ID)).resolves.toEqual({
      invite: next,
      storageError: false,
    });
  });
});

describe('iOS Keychain 접근 범위', () => {
  it('상수가 있으면 이 기기에서 잠금 해제된 동안만 읽도록 저장해 백업으로 옮기지 않는다', async () => {
    const device = newDevice();
    device.secureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY = 6;
    const save = jest.spyOn(device.secureStore, 'setItemAsync');

    await launchApp(device).saveRecentInvite(TRIP_ID, invite);

    expect(save).toHaveBeenCalledWith(expect.any(String), expect.any(String), {
      keychainAccessible: 6,
    });
  });

  it('상수가 없는 환경에서는 옵션 없이 저장한다', async () => {
    const device = newDevice();
    const save = jest.spyOn(device.secureStore, 'setItemAsync');

    await launchApp(device).saveRecentInvite(TRIP_ID, invite);

    expect((save.mock.calls[0] as unknown[])[2]).toBeUndefined();
  });
});
