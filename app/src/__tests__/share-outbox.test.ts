import { waitFor } from '@testing-library/react-native';
import { File, Paths } from 'expo-file-system';

import { getDeviceToken } from '@/auth/device-token';
import {
  addToOutbox,
  flushOutbox,
  keepReceived,
  readOutbox,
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

const TRIP_ID = '00000000-0000-4000-8000-000000000001';
const SHARE_ID = '00000000-0000-4000-8000-000000000002';
const SHARES = `POST /v1/trips/${TRIP_ID}/shares`;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

beforeAll(async () => {
  // 기기 등록을 마쳐 둔다. 각 테스트의 요청에는 기기 등록이 끼지 않는다.
  fakeFetch(BASE_URL, {
    'POST /v1/devices': [jsonResponse(201, { user_id: 'user-1', device_token: 'device-token-1' })],
  });
  await getDeviceToken();
});

beforeEach(() => {
  new File(Paths.document, 'vamos.share-outbox.tmp.json').delete();
  new File(Paths.document, 'vamos.share-outbox.backup.json').delete();
  new File(Paths.document, 'vamos.share-outbox.json').writeSync('[]');
});

afterEach(() => {
  jest.restoreAllMocks();
  mockNetworkListeners.clear();
});

function share(overrides: Record<string, unknown> = {}) {
  return {
    share_id: SHARE_ID,
    trip_id: TRIP_ID,
    status: 'RECEIVED',
    source_type: 'INSTAGRAM',
    source_url: 'https://www.instagram.com/p/XXXXXXXX/',
    shared_text: null,
    meta_title: null,
    clues: [],
    fail_reason: null,
    candidate_id: null,
    shared_by: { user_id: '00000000-0000-4000-8000-000000000006', nickname: '서윤' },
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

    const item = addToOutbox(TRIP_ID, { url: 'https://www.instagram.com/p/XXXXXXXX/' });

    expect(item.client_request_id).toMatch(UUID);
    expect(readOutbox().items).toEqual([item]);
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
    expect(readOutbox().items).toEqual([]);
  });

  it('여행방을 정하지 않은 받은 공유는 보내지 않고, 여행방을 정해 보관하면 그 요청 ID로 보낸다', async () => {
    const requests = fakeFetch(BASE_URL, { [SHARES]: [jsonResponse(201, share())] });
    const received = keepReceived({ url: 'https://naver.me/xXxXxXxX', text: null });

    expect(received).toEqual({
      client_request_id: expect.stringMatching(UUID),
      trip_id: null,
      url: 'https://naver.me/xXxXxXxX',
      text: null,
    });
    await expect(flushOutbox()).resolves.toEqual([]);
    expect(readOutbox().items).toEqual([received]);

    const item = addToOutbox(
      TRIP_ID,
      { url: 'https://naver.me/xXxXxXxX' },
      received.client_request_id,
    );
    expect(item).toMatchObject({ client_request_id: received.client_request_id, trip_id: TRIP_ID });
    expect(readOutbox().items).toEqual([item]);
    await flushOutbox();
    expect(sentBodies(requests)).toEqual([
      {
        client_request_id: received.client_request_id,
        url: 'https://naver.me/xXxXxXxX',
        text: null,
      },
    ]);
    expect(readOutbox().items).toEqual([]);
  });

  it('같은 받은 값을 다시 받으면(지우기 실패·보관 직후 종료) 여행방 없는 항목을 하나만 둔다', () => {
    const first = keepReceived({ url: 'https://naver.me/xXxXxXxX', text: '○○커피' });

    expect(keepReceived({ url: 'https://naver.me/xXxXxXxX', text: '○○커피' })).toEqual(first);
    expect(keepReceived({ url: 'https://naver.me/xXxXxXxX', text: null })).not.toEqual(first);
    expect(readOutbox().items).toHaveLength(2);
  });

  it('서버에 닿지 못하면 보관함에 남고, 앱을 다시 켜도 남아 있다가 같은 요청 ID로 저장된다', async () => {
    fakeFetch(BASE_URL, { [SHARES]: [new TypeError('Network request failed')] });
    const item = addToOutbox(TRIP_ID, { text: '○○커피 해운대점' });

    const [result] = await flushOutbox();
    expect(result).toMatchObject({ outcome: 'kept', item });

    const restarted = restartApp();
    expect(restarted.readOutbox).not.toBe(readOutbox);
    expect(restarted.readOutbox().items).toEqual([item]);

    const requests = fakeFetch(BASE_URL, { [SHARES]: [jsonResponse(201, share())] });
    await expect(restarted.flushOutbox()).resolves.toMatchObject([{ outcome: 'saved' }]);
    expect(sentBodies(requests)).toEqual([
      { client_request_id: item.client_request_id, url: null, text: '○○커피 해운대점' },
    ]);
    expect(restarted.readOutbox().items).toEqual([]);
  });

  it('응답을 잃은 요청을 네트워크가 돌아오면 같은 client_request_id로 다시 보낸다 (D22)', async () => {
    // 서버는 첫 요청을 저장했지만 앱은 응답을 받지 못했다. 다시 보내면 서버는 처음 만든 항목을 200으로 돌려준다.
    const requests = fakeFetch(BASE_URL, {
      [SHARES]: [new TypeError('Network request failed'), jsonResponse(200, share())],
    });
    const item = addToOutbox(TRIP_ID, { url: 'https://www.instagram.com/p/XXXXXXXX/' });
    const received: SendResult[] = [];

    const sync = startOutboxSync(
      (result) => received.push(result),
      () => undefined,
    );
    await waitFor(() => expect(received).toHaveLength(1));
    expect(received[0]).toMatchObject({ outcome: 'kept', item });
    expect(readOutbox().items).toEqual([item]);

    networkReconnected();
    await waitFor(() => expect(received).toHaveLength(2));
    sync.stop();

    expect(received[1]).toMatchObject({ outcome: 'saved', item, share: share() });
    const [first, retried] = sentBodies(requests) as { client_request_id: string }[];
    expect(retried).toEqual(first);
    expect(retried.client_request_id).toBe(item.client_request_id);
    expect(readOutbox().items).toEqual([]);
  });

  it('연결이 끊겼다는 알림에는 보내지 않고, 감시를 멈춘 뒤에는 연결돼도 보내지 않는다', async () => {
    const requests = fakeFetch(BASE_URL, {});
    const sync = startOutboxSync(
      () => undefined,
      () => undefined,
    );
    await flushOutbox();

    mockNetworkListeners.forEach((listener) => listener({ isConnected: false }));
    sync.stop();
    networkReconnected();
    addToOutbox(TRIP_ID, { text: '○○커피' });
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
    const item = addToOutbox(TRIP_ID, { text: '○○커피' });

    await expect(flushOutbox()).resolves.toMatchObject([{ outcome: 'kept', item }]);
    expect(readOutbox().items).toEqual([item]);
  });

  it.each([
    [200, {}],
    [201, {}],
    [202, share()],
    [201, share({ share_id: 'wrong-id' })],
    [200, share({ status: 'CONFIRMED', candidate_id: null })],
    [201, share({ status: 'CONFIRMED', candidate_id: undefined })],
    [503, { error: { code: 'NOT_FOUND', message: '오류', field: null } }],
  ])('계약 밖의 HTTP %i 응답은 같은 요청 ID로 재시도한다', async (status, body) => {
    const requests = fakeFetch(BASE_URL, { [SHARES]: [jsonResponse(status, body)] });
    const item = addToOutbox(TRIP_ID, { text: '○○커피' });

    await expect(flushOutbox()).resolves.toMatchObject([{ outcome: 'kept', item }]);
    const restarted = restartApp();
    const retried = fakeFetch(BASE_URL, { [SHARES]: [jsonResponse(200, share())] });
    await expect(restarted.flushOutbox()).resolves.toMatchObject([{ outcome: 'saved', item }]);
    expect(sentBodies([...requests, ...retried])).toEqual([
      { client_request_id: item.client_request_id, url: null, text: '○○커피' },
      { client_request_id: item.client_request_id, url: null, text: '○○커피' },
    ]);
  });

  it('보관함 쓰기 도중 파일이 잘려도 다시 실행하면 마지막 정상 요청을 보낸다', async () => {
    const first = addToOutbox(TRIP_ID, { text: '먼저 넣은 장소' });
    const write = File.prototype.writeSync;
    const failedWrite = jest.spyOn(File.prototype, 'writeSync').mockImplementation(function (
      this: File,
    ) {
      write.call(this, '[');
      throw new Error('disk full');
    });
    expect(() => addToOutbox(TRIP_ID, { text: '새 장소' })).toThrow();
    failedWrite.mockRestore();

    const restarted = restartApp();
    const requests = fakeFetch(BASE_URL, { [SHARES]: [jsonResponse(201, share())] });
    await expect(restarted.flushOutbox()).resolves.toMatchObject([
      { outcome: 'saved', item: first },
    ]);
    expect(sentBodies(requests)).toEqual([
      { client_request_id: first.client_request_id, url: null, text: '먼저 넣은 장소' },
    ]);
  });

  it('마지막 스냅샷이 손상되면 직전 정상본의 UUID를 복구한다', () => {
    const first = addToOutbox(TRIP_ID, { text: '먼저 넣은 장소' });
    addToOutbox(TRIP_ID, { text: '다음 장소' });
    new File(Paths.document, 'vamos.share-outbox.json').writeSync('{');

    expect(restartApp().readOutbox()).toEqual({ items: [first], issue: 'damaged' });
  });

  it('경로에 넣을 수 없는 여행방 ID는 보내지 않고 NOT_FOUND 거절로 보관해 다시 보내지 않는다', async () => {
    const requests = fakeFetch(BASE_URL);
    const item = addToOutbox('..', { text: '○○커피' });

    const [result] = await flushOutbox();

    expect(result).toMatchObject({ outcome: 'rejected', item, error: { code: 'NOT_FOUND' } });
    expect(readOutbox().items).toEqual([{ ...item, rejection: 'NOT_FOUND' }]);
    await expect(flushOutbox()).resolves.toEqual([]);
    expect(requests).toHaveLength(0);
  });

  it('서버가 거절한 요청(INVALID_URL)은 재시작 후에도 수정 대기에 보관하고 전송하지 않는다', async () => {
    fakeFetch(BASE_URL, {
      [SHARES]: [
        jsonResponse(400, {
          error: { code: 'INVALID_URL', message: '링크 아님', field: 'url' },
        }),
      ],
    });
    const item = addToOutbox(TRIP_ID, { url: 'hello' });

    const [result] = await flushOutbox();

    expect(result).toMatchObject({ outcome: 'rejected', item, error: { code: 'INVALID_URL' } });
    const restarted = restartApp();
    expect(restarted.readOutbox().items).toEqual([{ ...item, rejection: 'INVALID_URL' }]);
    const requests = fakeFetch(BASE_URL);
    await expect(restarted.flushOutbox()).resolves.toEqual([]);
    expect(requests).toHaveLength(0);
  });

  it('동시에 보내도 같은 항목을 두 번 보내지 않는다', async () => {
    const requests = fakeFetch(BASE_URL, { [SHARES]: [jsonResponse(201, share())] });
    addToOutbox(TRIP_ID, { text: '○○커피' });

    const [first, second] = await Promise.all([flushOutbox(), flushOutbox()]);

    expect(requests).toHaveLength(1);
    expect(first).toMatchObject([{ outcome: 'saved' }]);
    expect(second).toEqual([]);
  });

  it('전송 중에 여러 번 보내기를 요청해도 진행 중인 전송이 끝난 뒤 한 번만 다시 보낸다', async () => {
    const first = Promise.withResolvers<Response>();
    const offline = () => new TypeError('Network request failed');
    const requests = fakeFetch(BASE_URL, { [SHARES]: [first.promise, offline(), offline()] });
    const item = addToOutbox(TRIP_ID, { text: '○○커피' });
    const earlier = jest.fn();
    const latest = jest.fn();

    const running = flushOutbox();
    await waitFor(() => expect(requests).toHaveLength(1));
    const queued = [flushOutbox(earlier), flushOutbox(earlier), flushOutbox(latest)];
    first.reject(offline());
    await running;
    const [a, b, c] = await Promise.all(queued);

    // 뒤에 몰린 요청 세 번은 마지막 요청의 콜백으로 한 번만 보낸다.
    expect(requests).toHaveLength(2);
    expect(a).toBe(c);
    expect(b).toBe(c);
    expect(c).toMatchObject([{ outcome: 'kept', item }]);
    expect(earlier).not.toHaveBeenCalled();
    expect(latest).toHaveBeenCalledTimes(1);
  });
});
