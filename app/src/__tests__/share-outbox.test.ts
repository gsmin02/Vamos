import { waitFor } from '@testing-library/react-native';
import { File, Paths } from 'expo-file-system';

import { getDeviceToken } from '@/auth/device-token';
import {
  addToOutbox,
  flushOutbox,
  listOutbox,
  startOutboxSync,
  type SendResult,
} from '@/share/outbox';
import { fakeFetch, jsonResponse, type RecordedRequest } from '@/test-utils/fake-fetch';

jest.mock('expo-secure-store', () => jest.requireActual('@/test-utils/fake-secure-store'));
jest.mock('expo-file-system', () => jest.requireActual('@/test-utils/fake-file-system'));

// 기기의 네트워크 연결 변화를 테스트가 직접 알린다.
const mockNetworkListeners = new Set<(event: { isConnected?: boolean }) => void>();
jest.mock('expo-network', () => ({
  addNetworkStateListener(listener: (event: { isConnected?: boolean }) => void) {
    mockNetworkListeners.add(listener);
    return { remove: () => mockNetworkListeners.delete(listener) };
  },
}));

const BASE_URL = 'https://api.test';
process.env.EXPO_PUBLIC_API_BASE_URL = BASE_URL;

const SHARES = 'POST /v1/trips/trip-1/shares';
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

beforeAll(async () => {
  // 기기 등록을 마쳐 둔다. 각 테스트의 요청에는 기기 등록이 끼지 않는다.
  fakeFetch(BASE_URL, {
    'POST /v1/devices': [jsonResponse(201, { user_id: 'user-1', device_token: 'device-token-1' })],
  });
  await getDeviceToken();
});

beforeEach(() => {
  new File(Paths.document, 'vamos.share-outbox.json').writeSync('[]');
});

afterEach(() => {
  jest.restoreAllMocks();
  mockNetworkListeners.clear();
});

function share(overrides: Record<string, unknown> = {}) {
  return {
    share_id: 'share-1',
    trip_id: 'trip-1',
    status: 'RECEIVED',
    source_type: 'INSTAGRAM',
    source_url: 'https://www.instagram.com/p/XXXXXXXX/',
    shared_text: null,
    meta_title: null,
    clues: [],
    fail_reason: null,
    candidate_id: null,
    shared_by: { user_id: 'user-1', nickname: '서윤' },
    created_at: '2026-12-06T10:00:00Z',
    updated_at: '2026-12-06T10:00:00Z',
    duplicate: false,
    ...overrides,
  };
}

function sentBodies(requests: RecordedRequest[]): unknown[] {
  return requests.map((request) => JSON.parse(String(request.body)));
}

function networkReconnected(): void {
  mockNetworkListeners.forEach((listener) => listener({ isConnected: true }));
}

/** 앱을 다시 켠 것처럼 보관함 모듈을 새로 불러온다. 기기의 파일과 보안 저장소는 그대로다. */
function restartApp(): typeof import('@/share/outbox') {
  const fileSystem = jest.requireMock('expo-file-system');
  const secureStore = jest.requireMock('expo-secure-store');
  let outbox!: typeof import('@/share/outbox');
  jest.isolateModules(() => {
    jest.doMock('expo-file-system', () => fileSystem);
    jest.doMock('expo-secure-store', () => secureStore);
    outbox = jest.requireActual('@/share/outbox');
  });
  return outbox;
}

describe('공유 저장 임시 보관함', () => {
  it('보내기 전에 기기에 보관하고, 서버가 저장하면 보관함에서 뺀다', async () => {
    const requests = fakeFetch(BASE_URL, { [SHARES]: [jsonResponse(201, share())] });

    const item = addToOutbox('trip-1', { url: 'https://www.instagram.com/p/XXXXXXXX/' });

    expect(item.client_request_id).toMatch(UUID);
    expect(listOutbox()).toEqual([item]);
    expect(requests).toHaveLength(0);

    const results = await flushOutbox();

    expect(results).toEqual([{ outcome: 'saved', item, share: share() }]);
    expect(sentBodies(requests)).toEqual([
      {
        client_request_id: item.client_request_id,
        url: 'https://www.instagram.com/p/XXXXXXXX/',
        text: null,
      },
    ]);
    expect(listOutbox()).toEqual([]);
  });

  it('서버에 닿지 못하면 보관함에 남고, 앱을 다시 켜도 남아 있다가 같은 요청 ID로 저장된다', async () => {
    fakeFetch(BASE_URL, { [SHARES]: [new TypeError('Network request failed')] });
    const item = addToOutbox('trip-1', { text: '○○커피 해운대점' });

    const [result] = await flushOutbox();
    expect(result).toMatchObject({ outcome: 'kept', item });

    const restarted = restartApp();
    expect(restarted.listOutbox).not.toBe(listOutbox);
    expect(restarted.listOutbox()).toEqual([item]);

    const requests = fakeFetch(BASE_URL, { [SHARES]: [jsonResponse(201, share())] });
    await expect(restarted.flushOutbox()).resolves.toMatchObject([{ outcome: 'saved' }]);
    expect(sentBodies(requests)).toEqual([
      { client_request_id: item.client_request_id, url: null, text: '○○커피 해운대점' },
    ]);
    expect(restarted.listOutbox()).toEqual([]);
  });

  it('응답을 잃은 요청을 네트워크가 돌아오면 같은 client_request_id로 다시 보낸다 (D22)', async () => {
    // 서버는 첫 요청을 저장했지만 앱은 응답을 받지 못했다. 다시 보내면 서버는 처음 만든 항목을 200으로 돌려준다.
    const requests = fakeFetch(BASE_URL, {
      [SHARES]: [new TypeError('Network request failed'), jsonResponse(200, share())],
    });
    const item = addToOutbox('trip-1', { url: 'https://www.instagram.com/p/XXXXXXXX/' });
    const received: SendResult[][] = [];

    const stop = startOutboxSync((results) => received.push(results));
    await waitFor(() => expect(received).toHaveLength(1));
    expect(received[0]).toMatchObject([{ outcome: 'kept', item }]);
    expect(listOutbox()).toEqual([item]);

    networkReconnected();
    await waitFor(() => expect(received).toHaveLength(2));
    stop();

    expect(received[1]).toMatchObject([{ outcome: 'saved', item, share: share() }]);
    const [first, retried] = sentBodies(requests) as { client_request_id: string }[];
    expect(retried).toEqual(first);
    expect(retried.client_request_id).toBe(item.client_request_id);
    expect(listOutbox()).toEqual([]);
  });

  it('연결이 끊겼다는 알림에는 보내지 않고, 감시를 멈춘 뒤에는 연결돼도 보내지 않는다', async () => {
    const requests = fakeFetch(BASE_URL, {});
    const stop = startOutboxSync(() => undefined);
    await flushOutbox();

    mockNetworkListeners.forEach((listener) => listener({ isConnected: false }));
    stop();
    networkReconnected();
    addToOutbox('trip-1', { text: '○○커피' });
    await flushOutbox();

    // 마지막 flushOutbox() 한 번만 요청을 보냈다.
    expect(requests).toHaveLength(1);
  });

  it('일시 오류(500)는 보관함에 남긴다', async () => {
    fakeFetch(BASE_URL, {
      [SHARES]: [
        jsonResponse(500, { error: { code: 'INTERNAL_ERROR', message: '오류', field: null } }),
      ],
    });
    const item = addToOutbox('trip-1', { text: '○○커피' });

    await expect(flushOutbox()).resolves.toMatchObject([{ outcome: 'kept', item }]);
    expect(listOutbox()).toEqual([item]);
  });

  it('서버가 거절한 요청(INVALID_URL)은 보관함에서 빼고 오류를 알린다', async () => {
    fakeFetch(BASE_URL, {
      [SHARES]: [
        jsonResponse(400, {
          error: { code: 'INVALID_URL', message: '링크 아님', field: 'url' },
        }),
      ],
    });
    const item = addToOutbox('trip-1', { url: 'hello' });

    const [result] = await flushOutbox();

    expect(result).toMatchObject({ outcome: 'rejected', item, error: { code: 'INVALID_URL' } });
    expect(listOutbox()).toEqual([]);
  });

  it('동시에 보내도 같은 항목을 두 번 보내지 않는다', async () => {
    const requests = fakeFetch(BASE_URL, { [SHARES]: [jsonResponse(201, share())] });
    addToOutbox('trip-1', { text: '○○커피' });

    const [first, second] = await Promise.all([flushOutbox(), flushOutbox()]);

    expect(requests).toHaveLength(1);
    expect(first).toMatchObject([{ outcome: 'saved' }]);
    expect(second).toEqual([]);
  });
});
