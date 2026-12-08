import { File, Paths } from 'expo-file-system';
import { Stack, useLocalSearchParams } from 'expo-router';
import {
  act,
  fireEvent,
  renderRouter,
  screen,
  testRouter,
  waitFor,
} from 'expo-router/testing-library';
import { userEvent } from '@testing-library/react-native';
import type { SharePayload } from 'expo-sharing';
import { AppState, Text, type AppStateStatus } from 'react-native';

import * as nativeIntent from '@/app/+native-intent';
import ShareScreen from '@/app/share';
import PlaceConfirmScreen from '@/app/shares/[shareId]';
import { getDeviceToken } from '@/auth/device-token';
import { addToOutbox, readOutbox } from '@/share/outbox';
import {
  fakeFetch,
  jsonResponse,
  requestLines,
  type RecordedRequest,
} from '@/test-utils/fake-fetch';
import { items as secureItems } from '@/test-utils/fake-secure-store';

jest.mock('expo-secure-store', () => jest.requireActual('@/test-utils/fake-secure-store'));
jest.mock('expo-file-system', () => jest.requireActual('@/test-utils/fake-file-system'));

// 공유 메뉴로 받은 값. 앱이 지우면 비어 있다.
let mockPayloads: SharePayload[] = [];
jest.mock('expo-sharing', () => ({
  getSharedPayloads: () => mockPayloads,
  clearSharedPayloads: () => {
    mockPayloads = [];
  },
}));

const mockNetworkListeners = new Set<(event: { isConnected?: boolean }) => void>();
jest.mock('expo-network', () => ({
  addNetworkStateListener(listener: (event: { isConnected?: boolean }) => void) {
    mockNetworkListeners.add(listener);
    return { remove: () => mockNetworkListeners.delete(listener) };
  },
}));

const BASE_URL = 'https://api.test';
process.env.EXPO_PUBLIC_API_BASE_URL = BASE_URL;

const TRIPS = 'GET /v1/trips';
const TRIP_ID = '00000000-0000-4000-8000-000000000001';
const SHARE_ID = '00000000-0000-4000-8000-000000000002';
const SHARES = `POST /v1/trips/${TRIP_ID}/shares`;
const LIST_SHARES = `GET /v1/trips/${TRIP_ID}/shares`;
const RESOLVE = `POST /v1/shares/${SHARE_ID}/resolve`;
const CONFIRM = `POST /v1/shares/${SHARE_ID}/confirm`;
const CANDIDATE_ID = '00000000-0000-4000-8000-000000000003';
const SHARE_URL = 'vamos://expo-sharing';
const LINK = 'https://www.instagram.com/p/XXXXXXXX/';
const MAP_TEXT = '[네이버 지도]\n○○커피 해운대점\nhttps://naver.me/xXxXxXxX';

const TRIP = {
  trip_id: TRIP_ID,
  name: '부산 2박 3일',
  region_name: '부산',
  start_date: null,
  end_date: null,
  my_role: 'HOST',
  member_count: 2,
  candidate_count: 0,
  unresolved_count: 0,
  created_at: '2026-12-01T10:00:00Z',
};

const appStateListeners = new Set<(state: AppStateStatus) => void>();
const urlListeners = new Set<(event: { url: string }) => void>();
let initialUrl: string | null;
Object.assign(jest.requireMock<typeof import('expo-linking')>('expo-linking'), {
  getLinkingURL: () => initialUrl,
  addEventListener: (_type: 'url', listener: (event: { url: string }) => void) => {
    urlListeners.add(listener);
    return { remove: () => urlListeners.delete(listener) };
  },
});

beforeAll(async () => {
  fakeFetch(BASE_URL, {
    'POST /v1/devices': [jsonResponse(201, { user_id: 'user-1', device_token: 'device-token-1' })],
  });
  await getDeviceToken();
});

beforeEach(() => {
  mockPayloads = [];
  initialUrl = null;
  AppState.currentState = 'active';
  new File(Paths.document, 'vamos.share-outbox.tmp.json').delete();
  new File(Paths.document, 'vamos.share-outbox.backup.json').delete();
  new File(Paths.document, 'vamos.share-outbox.json').writeSync('[]');
  jest.spyOn(AppState, 'addEventListener').mockImplementation((type, listener) => {
    if (type === 'change') appStateListeners.add(listener);
    return { remove: () => appStateListeners.delete(listener) };
  });
});

afterEach(() => {
  jest.restoreAllMocks();
  mockNetworkListeners.clear();
  appStateListeners.clear();
});

function share(overrides: Record<string, unknown> = {}) {
  return {
    share_id: SHARE_ID,
    trip_id: TRIP_ID,
    status: 'RECEIVED',
    source_type: 'INSTAGRAM',
    source_url: LINK,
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

function shareBodies(requests: RecordedRequest[], line = SHARES): unknown[] {
  return requests
    .filter((request) => `${request.method} ${request.path}` === line)
    .map((request) => JSON.parse(String(request.body)));
}

function payload(value: string, shareType: SharePayload['shareType'] = 'text'): SharePayload {
  return { value, shareType, mimeType: 'text/plain' };
}

function changeAppState(state: AppStateStatus) {
  AppState.currentState = state;
  appStateListeners.forEach((listener) => listener(state));
}

/** 앱이 떠 있는 동안 공유 메뉴로 새 값을 받는다. 공유 확장이 본 앱을 다시 활성화한다. */
async function shareFromMenu(...payloads: SharePayload[]) {
  mockPayloads = payloads;
  await act(async () => {
    changeAppState('active');
  });
}

function ShareDetailStub() {
  const { shareId } = useLocalSearchParams<{ shareId: string }>();
  return <Text>장소 확인 {shareId}</Text>;
}

async function openFromShareMenu(...payloads: SharePayload[]) {
  await openShare(ShareDetailStub, payloads);
}

async function openShare(detail: typeof ShareDetailStub, payloads: SharePayload[]) {
  mockPayloads = payloads;
  initialUrl = SHARE_URL;
  await renderRouter(
    {
      '+native-intent': nativeIntent,
      _layout: () => <Stack />,
      index: () => <Text>여행방 목록</Text>,
      share: ShareScreen,
      'shares/[shareId]': detail,
      'candidates/[candidateId]': () => <Text>후보 상세</Text>,
    },
    { initialUrl: null },
  );
}

const PLACE = {
  provider: 'KAKAO',
  provider_place_id: '1',
  name: '○○커피 해운대점',
  address: '부산 해운대구 ○○동 1',
  road_address: '부산 해운대구 ○○로 1',
  lat: 35.158,
  lng: 129.16,
  category_group_code: 'CE7',
  category_hint: ['CAFE'],
  place_url: 'https://place.map.kakao.com/1',
};

const RESOLVED = {
  share_id: SHARE_ID,
  status: 'NEEDS_CONFIRMATION',
  source_type: 'INSTAGRAM',
  query: PLACE.name,
  clues: [],
  suggestions: [PLACE],
  fail_reason: null,
};

describe('S5 공유 받기: 공유 메뉴로 받은 링크·텍스트', () => {
  it('저장 카드로 연 S6에서 확정하고 돌아오면 카드가 후보 보기로 바뀐다', async () => {
    fakeFetch(BASE_URL, {
      [TRIPS]: [jsonResponse(200, { trips: [TRIP] })],
      [SHARES]: [jsonResponse(201, share())],
      [RESOLVE]: [jsonResponse(200, RESOLVED)],
      [CONFIRM]: [
        jsonResponse(201, { candidate_id: CANDIDATE_ID, merged: false, source_count: 1 }),
      ],
      [LIST_SHARES]: [
        jsonResponse(200, { shares: [share({ status: 'CONFIRMED', candidate_id: CANDIDATE_ID })] }),
      ],
    });
    await openShare(PlaceConfirmScreen, []);
    await fireEvent.press(await screen.findByRole('radio', { name: TRIP.name }));
    await fireEvent.changeText(screen.getByLabelText('링크'), LINK);
    await fireEvent.press(screen.getByRole('button', { name: '저장' }));
    await fireEvent.press(await screen.findByRole('button', { name: '장소 확인하기' }));
    await fireEvent.press(await screen.findByRole('radio', { name: PLACE.name }));
    await fireEvent.press(screen.getByRole('button', { name: '이 장소로 저장' }));
    await fireEvent.press(await screen.findByRole('button', { name: '완료' }));

    expect(await screen.findByRole('button', { name: '후보 보기' })).toBeOnTheScreen();
  });

  it('돌아온 뒤 공유 상태를 읽지 못하면 장소 확인하기를 막고 다시 불러올 수 있다', async () => {
    fakeFetch(BASE_URL, {
      [TRIPS]: [jsonResponse(200, { trips: [TRIP] })],
      [SHARES]: [jsonResponse(201, share())],
      [LIST_SHARES]: [
        new TypeError('offline'),
        jsonResponse(200, { shares: [share({ status: 'CONFIRMED', candidate_id: CANDIDATE_ID })] }),
      ],
    });
    await openFromShareMenu(payload(LINK, 'url'));
    await fireEvent.press(await screen.findByRole('radio', { name: TRIP.name }));
    await fireEvent.press(screen.getByRole('button', { name: '장소 확인' }));
    await screen.findByText(`장소 확인 ${SHARE_ID}`);
    await testRouter.back();

    const retry = await screen.findByRole('button', { name: '공유 상태 다시 불러오기' });
    expect(screen.getByRole('button', { name: '장소 확인하기' })).toBeDisabled();
    await fireEvent.press(retry);
    expect(await screen.findByRole('button', { name: '후보 보기' })).toBeOnTheScreen();
  });

  it.each(['완료', '뒤로 가기'])(
    '여행방 선택 → 장소 확인 → S6 저장으로 이어지고 %s 후 후보를 연다 (NFR-003)',
    async (leave) => {
      const requests = fakeFetch(BASE_URL, {
        [TRIPS]: [jsonResponse(200, { trips: [TRIP] })],
        [SHARES]: [jsonResponse(201, share())],
        [RESOLVE]: [jsonResponse(200, RESOLVED)],
        [CONFIRM]: [
          jsonResponse(201, { candidate_id: CANDIDATE_ID, merged: false, source_count: 1 }),
        ],
        [LIST_SHARES]: [
          jsonResponse(200, {
            shares: [share({ status: 'CONFIRMED', candidate_id: CANDIDATE_ID })],
          }),
        ],
      });
      await openShare(PlaceConfirmScreen, [payload(LINK, 'url'), payload('해운대 ○○커피')]);

      expect(screen.getByRole('tab', { name: '링크' })).toBeSelected();
      expect(screen.getByLabelText('링크')).toHaveDisplayValue(LINK);
      expect(mockPayloads).toEqual([]);

      await fireEvent.press(await screen.findByRole('radio', { name: TRIP.name }));
      await fireEvent.press(screen.getByRole('button', { name: '장소 확인' }));
      await fireEvent.press(await screen.findByRole('radio', { name: PLACE.name }));
      await fireEvent.press(screen.getByRole('button', { name: '이 장소로 저장' }));

      const done = await screen.findByRole('button', { name: '완료' });
      expect(requestLines(requests)).toEqual([TRIPS, SHARES, RESOLVE, CONFIRM]);
      expect(shareBodies(requests)).toEqual([
        { client_request_id: expect.any(String), url: LINK, text: '해운대 ○○커피' },
      ]);
      expect(readOutbox().items).toEqual([]);
      if (leave === '완료') await fireEvent.press(done);
      else await testRouter.back();

      expect(screen).toHavePathname('/share');
      await fireEvent.press(await screen.findByRole('button', { name: '후보 보기' }));
      expect(screen).toHavePathname(`/candidates/${CANDIDATE_ID}`);
      expect(requestLines(requests)).toEqual([TRIPS, SHARES, RESOLVE, CONFIRM, LIST_SHARES]);
    },
  );

  it('S6 해석 응답이 오지 않으면 8초 뒤 직접 검색 화면으로 넘어간다 (NFR-001)', async () => {
    jest.useFakeTimers();
    try {
      fakeFetch(BASE_URL, {
        [TRIPS]: [jsonResponse(200, { trips: [TRIP] })],
        [SHARES]: [jsonResponse(201, share())],
      });
      const fetch = jest.mocked(globalThis.fetch);
      const base = fetch.getMockImplementation()!;
      // 해석 요청만 응답하지 않는다. 앱이 요청을 멈추면 실패한다.
      fetch.mockImplementation((input, init) =>
        String(input).endsWith('/resolve')
          ? new Promise((_resolve, reject) => {
              init?.signal?.addEventListener('abort', () => reject(new Error('aborted')));
            })
          : base(input, init),
      );
      await openShare(PlaceConfirmScreen, [payload(LINK, 'url')]);
      await fireEvent.press(await screen.findByRole('radio', { name: TRIP.name }));
      await fireEvent.press(screen.getByRole('button', { name: '장소 확인' }));
      expect(await screen.findByLabelText('장소를 찾는 중')).toBeOnTheScreen();

      await act(async () => {
        await jest.advanceTimersByTimeAsync(7999);
      });
      expect(screen.getByLabelText('장소를 찾는 중')).toBeOnTheScreen();
      await act(async () => {
        await jest.advanceTimersByTimeAsync(1);
      });

      expect(screen.getByRole('alert')).toHaveTextContent(
        '서버에 연결하지 못했어요. 인터넷 연결을 확인해 주세요.',
      );
      expect(
        screen.getByText('장소 이름으로 다시 검색하거나 나중에 확인할 수 있어요.'),
      ).toBeOnTheScreen();
      expect(screen.getByRole('button', { name: '다시 시도' })).toBeEnabled();
      expect(screen.getByLabelText('검색어')).toBeOnTheScreen();
      expect(screen.getByRole('button', { name: '나중에' })).toBeEnabled();
    } finally {
      jest.useRealTimers();
    }
  });

  it('포커스를 유지한 S5가 네이티브 공유 URL을 받고 앱 복귀와 겹쳐도 다시 채우지 않는다', async () => {
    fakeFetch(BASE_URL, { [TRIPS]: [jsonResponse(200, { trips: [TRIP] })] });
    await openFromShareMenu(payload(LINK, 'url'));
    await fireEvent.press(await screen.findByRole('radio', { name: TRIP.name }));
    const next = 'https://naver.me/next';

    mockPayloads = [payload(next, 'url')];
    await act(async () => urlListeners.forEach((listener) => listener({ url: SHARE_URL })));
    expect(screen).toHavePathname('/share');
    expect(screen.getByLabelText('링크')).toHaveDisplayValue(next);
    expect(mockPayloads).toEqual([]);
    await fireEvent.changeText(screen.getByLabelText('링크'), '편집 중');
    await act(async () => {
      changeAppState('active');
      urlListeners.forEach((listener) => listener({ url: SHARE_URL }));
    });
    expect(screen.getByLabelText('링크')).toHaveDisplayValue('편집 중');
    expect(screen.getByRole('radio', { name: TRIP.name })).toBeChecked();
  });

  it('오프라인에서 받은 공유는 기기 보관함에 남아 앱을 다시 켜도 같은 요청 ID로 저장된다 (NFR-002)', async () => {
    fakeFetch(BASE_URL, { [TRIPS]: [new TypeError('offline')] });
    await openFromShareMenu(payload(LINK, 'url'));

    expect(await screen.findByRole('alert')).toHaveTextContent(
      '서버에 연결하지 못했어요. 인터넷 연결을 확인해 주세요.',
    );
    expect(screen.getByLabelText('링크')).toHaveDisplayValue(LINK);
    expect(screen.getByRole('button', { name: '장소 확인' })).toBeDisabled();
    expect(mockPayloads).toEqual([]);
    const [kept] = readOutbox().items;
    expect(kept).toEqual({
      client_request_id: expect.any(String),
      trip_id: null,
      url: LINK,
      text: null,
    });

    // S5의 화면 상태(입력)를 잃은 뒤 연결이 돌아왔다. 받은 값은 기기 보관함에만 남아 있다.
    await testRouter.replace('/');
    const requests = fakeFetch(BASE_URL, {
      [TRIPS]: [jsonResponse(200, { trips: [TRIP] })],
      [SHARES]: [jsonResponse(201, share())],
    });
    await testRouter.push('/share');
    expect(screen.getByLabelText('링크')).toHaveDisplayValue('');
    expect(screen.getByText('여행방을 고르지 않은 공유')).toBeOnTheScreen();
    expect(screen.getByText(LINK)).toBeOnTheScreen();

    await fireEvent.press(screen.getByRole('button', { name: `${LINK} 이어서 쓰기` }));
    expect(screen.getByLabelText('링크')).toHaveDisplayValue(LINK);
    expect(screen.queryByText('여행방을 고르지 않은 공유')).toBeNull();
    await fireEvent.press(await screen.findByRole('radio', { name: TRIP.name }));
    await fireEvent.press(screen.getByRole('button', { name: '장소 확인' }));

    await screen.findByText(`장소 확인 ${SHARE_ID}`);
    expect(shareBodies(requests)).toEqual([
      { client_request_id: kept.client_request_id, url: LINK, text: null },
    ]);
    expect(readOutbox().items).toEqual([]);
  });

  it('받은 값을 보관함에 넣지 못하면 첫 동기화가 끝나도 보관함 오류 안내를 남긴다 (D48)', async () => {
    fakeFetch(BASE_URL, { [TRIPS]: [jsonResponse(200, { trips: [TRIP] })] });
    const write = jest.spyOn(File.prototype, 'writeSync').mockImplementationOnce(() => {
      throw new Error('disk full');
    });
    await openFromShareMenu(payload(LINK, 'url'));
    await screen.findByRole('radio', { name: TRIP.name });
    write.mockRestore();

    expect(screen.getByLabelText('링크')).toHaveDisplayValue(LINK);
    expect(mockPayloads).toHaveLength(1);
    expect(readOutbox().items).toEqual([]);
    expect(
      screen.getByText('보관함 파일을 읽거나 저장하지 못했어요. 다시 시도해 주세요.'),
    ).toBeOnTheScreen();

    // OS 저장소가 비면 남긴 값의 기록도 지운다. 다음 테스트가 같은 값을 새로 받게 한다.
    await shareFromMenu();
  });

  it('보관하지 못한 받은 값을 저장하면 OS 저장소에서도 지워 다시 받지 않는다 (D48)', async () => {
    const requests = fakeFetch(BASE_URL, {
      [TRIPS]: [jsonResponse(200, { trips: [TRIP] })],
      [SHARES]: [jsonResponse(201, share())],
    });
    const write = jest.spyOn(File.prototype, 'writeSync').mockImplementationOnce(() => {
      throw new Error('disk full');
    });
    await openFromShareMenu(payload(LINK, 'url'));
    await fireEvent.press(await screen.findByRole('radio', { name: TRIP.name }));
    write.mockRestore();
    await fireEvent.press(screen.getByRole('button', { name: '장소 확인' }));

    await screen.findByText(`장소 확인 ${SHARE_ID}`);
    expect(shareBodies(requests)).toHaveLength(1);
    expect(mockPayloads).toEqual([]);
    expect(
      screen.queryByText('보관함 파일을 읽거나 저장하지 못했어요. 다시 시도해 주세요.'),
    ).toBeNull();
  });

  it('받은 값을 채운 입력을 지우면 카드로 다시 보여 지울 수 있다', async () => {
    fakeFetch(BASE_URL, { [TRIPS]: [new TypeError('offline')] });
    await openFromShareMenu(payload(LINK, 'url'));
    await screen.findByRole('alert');
    expect(screen.queryByText('여행방을 고르지 않은 공유')).toBeNull();

    await fireEvent.changeText(screen.getByLabelText('링크'), '');

    expect(screen.getByText('여행방을 고르지 않은 공유')).toBeOnTheScreen();
    await fireEvent.press(screen.getByRole('button', { name: `${LINK} 삭제` }));
    expect(readOutbox().items).toEqual([]);
  });

  it('여행방을 고르지 않은 공유는 지울 수 있고, 새로 받은 공유에 밀려도 남는다', async () => {
    fakeFetch(BASE_URL, { [TRIPS]: [new TypeError('offline')] });
    await openFromShareMenu(payload(LINK, 'url'));
    await screen.findByRole('alert');

    await shareFromMenu(payload('새 카페'));

    expect(screen.getByLabelText('장소명')).toHaveDisplayValue('새 카페');
    expect(readOutbox().items).toMatchObject([
      { trip_id: null, url: LINK },
      { trip_id: null, text: '새 카페' },
    ]);
    expect(screen.getByRole('button', { name: `${LINK} 이어서 쓰기` })).toBeDisabled();
    await fireEvent.press(screen.getByRole('button', { name: `${LINK} 삭제` }));
    expect(screen.queryByText('여행방을 고르지 않은 공유')).toBeNull();
    expect(readOutbox().items).toMatchObject([{ trip_id: null, text: '새 카페' }]);
  });

  it('콜드 스타트 S5에서 여행방 목록으로 나갈 수 있다', async () => {
    fakeFetch(BASE_URL, { [TRIPS]: [jsonResponse(200, { trips: [TRIP] })] });
    await openFromShareMenu(payload(LINK, 'url'));

    await fireEvent.press(screen.getByRole('button', { name: '여행방 목록으로' }));
    expect(screen).toHavePathname('/');
  });

  it('거절된 링크를 수정해 저장해도 함께 받은 텍스트를 다시 보낸다', async () => {
    const clue = '○○커피 해운대점';
    const nextId = '00000000-0000-4000-8000-000000000009';
    const next = { ...TRIP, trip_id: nextId, name: '새 여행방' };
    const nextShares = `POST /v1/trips/${nextId}/shares`;
    const requests = fakeFetch(BASE_URL, {
      [TRIPS]: [jsonResponse(200, { trips: [TRIP, next] })],
      [SHARES]: [jsonResponse(403, { error: { code: 'NOT_A_MEMBER', message: '', field: null } })],
      [nextShares]: [jsonResponse(201, share({ trip_id: nextId }))],
    });
    await openFromShareMenu(payload(LINK, 'url'), payload(clue));
    await fireEvent.press(await screen.findByRole('radio', { name: TRIP.name }));
    await fireEvent.press(screen.getByRole('button', { name: /^(장소 확인|저장)$/ }));
    await fireEvent.press(await screen.findByRole('button', { name: `${LINK} 수정하기` }));
    await fireEvent.press(screen.getByRole('radio', { name: next.name }));
    await fireEvent.press(screen.getByRole('button', { name: /^(장소 확인|저장)$/ }));

    expect(shareBodies(requests, nextShares)).toEqual([
      { client_request_id: expect.any(String), url: LINK, text: clue },
    ]);
  });

  it('링크와 함께 받은 글을 보여 주고, 지우면 링크만 보낸다', async () => {
    const clue = '해운대 ○○커피';
    const other = 'https://naver.me/other';
    const requests = fakeFetch(BASE_URL, {
      [TRIPS]: [jsonResponse(200, { trips: [TRIP] })],
      [SHARES]: [jsonResponse(201, share({ source_url: other }))],
    });
    await openFromShareMenu(payload(LINK, 'url'), payload(clue));
    await fireEvent.press(await screen.findByRole('radio', { name: TRIP.name }));

    expect(screen.getByText('함께 받은 글')).toBeOnTheScreen();
    expect(screen.getByText(clue)).toBeOnTheScreen();
    await fireEvent.changeText(screen.getByLabelText('링크'), other);
    await fireEvent.press(screen.getByRole('button', { name: '함께 받은 글 지우기' }));
    expect(screen.queryByText(clue)).toBeNull();
    await fireEvent.press(screen.getByRole('button', { name: '장소 확인' }));

    await screen.findByText(`장소 확인 ${SHARE_ID}`);
    expect(shareBodies(requests)).toEqual([
      { client_request_id: expect.any(String), url: other, text: null },
    ]);
  });

  it('글 속 링크는 서버가 찾도록 받은 글 전체를 text로 보낸다', async () => {
    const requests = fakeFetch(BASE_URL, {
      [TRIPS]: [jsonResponse(200, { trips: [TRIP] })],
      [SHARES]: [jsonResponse(201, share({ source_type: 'NAVER_MAP' }))],
    });
    await openFromShareMenu(payload(MAP_TEXT));

    expect(screen.getByRole('tab', { name: '링크' })).toBeSelected();
    expect(screen.getByLabelText('링크')).toHaveDisplayValue(MAP_TEXT);
    await fireEvent.press(await screen.findByRole('radio', { name: TRIP.name }));
    await fireEvent.press(screen.getByRole('button', { name: '장소 확인' }));

    await screen.findByText(`장소 확인 ${SHARE_ID}`);
    expect(shareBodies(requests)).toEqual([
      { client_request_id: expect.any(String), url: null, text: MAP_TEXT },
    ]);
  });

  it.each([
    [LINK, '링크'],
    [` ${LINK}\n`, '링크'],
    ['web+https://naver.me/next', '장소명'],
    ['https://', '장소명'],
  ])('공유 텍스트 %s는 %s 탭에 표시하고 text로 보낸다', async (value, tab) => {
    const requests = fakeFetch(BASE_URL, {
      [TRIPS]: [jsonResponse(200, { trips: [TRIP] })],
      [SHARES]: [jsonResponse(201, share())],
    });
    await openFromShareMenu(payload(value));

    expect(screen.getByRole('tab', { name: tab })).toBeSelected();
    if (tab === '장소명')
      expect(screen.getByRole('alert')).toHaveTextContent(/링크를 찾지 못했어요/);
    await fireEvent.press(await screen.findByRole('radio', { name: TRIP.name }));
    await fireEvent.press(screen.getByRole('button', { name: '장소 확인' }));
    await waitFor(() =>
      expect(shareBodies(requests)).toEqual([
        { client_request_id: expect.any(String), url: null, text: value },
      ]),
    );
  });

  it('공유 메뉴로 시작한 링크가 INVALID_URL로 열려도 고쳐 저장하면 바로 S6으로 이어 간다', async () => {
    const requests = fakeFetch(BASE_URL, {
      [TRIPS]: [jsonResponse(200, { trips: [TRIP] })],
      [SHARES]: [
        jsonResponse(400, { error: { code: 'INVALID_URL', message: '링크가 아님', field: 'url' } }),
        jsonResponse(201, share()),
      ],
    });
    await openFromShareMenu(payload('hello', 'url'));
    await fireEvent.press(await screen.findByRole('radio', { name: TRIP.name }));
    await fireEvent.press(screen.getByRole('button', { name: '장소 확인' }));
    expect(await screen.findByRole('tab', { name: '장소명' })).toBeSelected();

    await fireEvent.changeText(screen.getByLabelText('장소명'), '○○커피 해운대점');
    await fireEvent.press(screen.getByRole('button', { name: '장소 확인' }));

    await screen.findByText(`장소 확인 ${SHARE_ID}`);
    expect(shareBodies(requests)).toEqual([
      { client_request_id: expect.any(String), url: 'hello', text: null },
      { client_request_id: expect.any(String), url: null, text: '○○커피 해운대점' },
    ]);
  });

  it('받은 글을 고쳐 링크 탭에 hello를 넣으면 붙여넣기처럼 url로 보낸다 (TC-11)', async () => {
    const requests = fakeFetch(BASE_URL, {
      [TRIPS]: [jsonResponse(200, { trips: [TRIP] })],
      [SHARES]: [
        jsonResponse(400, { error: { code: 'INVALID_URL', message: '링크가 아님', field: 'url' } }),
      ],
    });
    await openFromShareMenu(payload(MAP_TEXT));
    await fireEvent.press(await screen.findByRole('radio', { name: TRIP.name }));
    await fireEvent.changeText(screen.getByLabelText('링크'), 'hello');
    await fireEvent.press(screen.getByRole('button', { name: '장소 확인' }));

    expect(await screen.findByRole('tab', { name: '장소명' })).toBeSelected();
    expect(shareBodies(requests)).toEqual([
      { client_request_id: expect.any(String), url: 'hello', text: null },
    ]);
  });

  it.each(['새 공유', '다른 화면'])(
    '%s 이후 늦은 서버 저장 응답으로 S6을 열지 않는다',
    async (interruption) => {
      const response = Promise.withResolvers<Response>();
      const requests = fakeFetch(BASE_URL, {
        [TRIPS]: [jsonResponse(200, { trips: [TRIP] })],
        [SHARES]: [response.promise],
      });
      await openFromShareMenu(payload(LINK, 'url'));
      await fireEvent.press(await screen.findByRole('radio', { name: TRIP.name }));
      await fireEvent.press(screen.getByRole('button', { name: '장소 확인' }));
      await waitFor(() => expect(shareBodies(requests)).toHaveLength(1));
      expect(readOutbox().items).toHaveLength(1);

      if (interruption === '새 공유') await shareFromMenu(payload('새 카페'));
      else await testRouter.push('/');
      await act(async () => response.resolve(jsonResponse(201, share())));

      // 새로 받은 공유는 여행방을 고를 때까지 보내지 않고 기기 보관함에 둔다(D48).
      expect(readOutbox().items).toMatchObject(
        interruption === '새 공유' ? [{ trip_id: null, text: '새 카페' }] : [],
      );
      if (interruption === '새 공유') {
        expect(screen).toHavePathname('/share');
        expect(screen.getByLabelText('장소명')).toHaveDisplayValue('새 카페');
      } else {
        expect(screen).toHavePathname('/');
        await testRouter.back('/share');
      }
      expect(screen.getByRole('button', { name: '장소 확인하기' })).toBeOnTheScreen();
    },
  );

  it('저장한 공유는 S5로 돌아오거나 앱이 다시 활성화돼도 다시 채우지 않는다', async () => {
    const requests = fakeFetch(BASE_URL, {
      [TRIPS]: [jsonResponse(200, { trips: [TRIP] })],
      [SHARES]: [jsonResponse(201, share())],
      [LIST_SHARES]: [jsonResponse(200, { shares: [share()] })],
    });
    await openFromShareMenu(payload(LINK, 'url'));
    await fireEvent.press(await screen.findByRole('radio', { name: TRIP.name }));
    await fireEvent.press(screen.getByRole('button', { name: '장소 확인' }));
    await screen.findByText(`장소 확인 ${SHARE_ID}`);
    expect(screen).toHavePathname(`/shares/${SHARE_ID}`);

    await testRouter.back();
    await shareFromMenu();

    expect(screen).toHavePathname('/share');
    expect(screen.getByLabelText('링크')).toHaveDisplayValue('');
    expect(shareBodies(requests)).toHaveLength(1);
  });

  it('S5에 있는 동안 새로 공유하면 새 값으로 바꾸고 여행방 선택은 유지한다', async () => {
    fakeFetch(BASE_URL, { [TRIPS]: [jsonResponse(200, { trips: [TRIP] })] });
    await openFromShareMenu();
    await fireEvent.press(await screen.findByRole('radio', { name: TRIP.name }));
    await fireEvent.changeText(screen.getByLabelText('링크'), '쓰던 링크');

    await shareFromMenu(payload(LINK, 'url'));

    expect(screen.getByLabelText('링크')).toHaveDisplayValue(LINK);
    expect(screen.getByRole('radio', { name: TRIP.name })).toBeChecked();
  });

  it('앞서 저장한 요청의 늦은 거절이 새로 받은 공유를 덮어쓰지 않는다', async () => {
    const rejected = Promise.withResolvers<Response>();
    const requests = fakeFetch(BASE_URL, { [TRIPS]: [jsonResponse(200, { trips: [TRIP] })] });
    const fetch = jest.mocked(globalThis.fetch);
    const base = fetch.getMockImplementation()!;
    // 요청은 기록하고, 공유 저장 응답만 테스트가 늦게 보낸다.
    fetch.mockImplementation(async (input, init) => {
      const response = await base(input, init);
      return String(input).endsWith('/shares') ? rejected.promise : response;
    });
    await openFromShareMenu();
    await fireEvent.press(await screen.findByRole('radio', { name: TRIP.name }));
    await fireEvent.changeText(screen.getByLabelText('링크'), 'hello');
    await fireEvent.press(screen.getByRole('button', { name: '저장' }));
    await waitFor(() => expect(shareBodies(requests)).toHaveLength(1));

    await shareFromMenu(payload(LINK, 'url'));
    await act(async () => {
      rejected.resolve(
        jsonResponse(400, { error: { code: 'INVALID_URL', message: '링크가 아님', field: 'url' } }),
      );
    });

    expect(await screen.findByRole('button', { name: 'hello 수정하기' })).toBeOnTheScreen();
    expect(screen.getByRole('tab', { name: '링크' })).toBeSelected();
    expect(screen.getByLabelText('링크')).toHaveDisplayValue(LINK);
    expect(readOutbox().items).toMatchObject([
      { url: 'hello', rejection: 'INVALID_URL' },
      { trip_id: null, url: LINK },
    ]);
  });
});

describe('S5 공유 받기: 임시 보관함 재전송 범위 (D42)', () => {
  it('백그라운드에서는 진행 중 응답만 반영하고 재연결에도 새 전송을 시작하지 않는다', async () => {
    const response = Promise.withResolvers<Response>();
    const requests = fakeFetch(BASE_URL, {
      [TRIPS]: [jsonResponse(200, { trips: [TRIP] })],
      [SHARES]: [response.promise, jsonResponse(201, share())],
    });
    const first = addToOutbox(TRIP_ID, { url: LINK });
    const second = addToOutbox(TRIP_ID, { url: 'https://naver.me/next' });
    await openFromShareMenu();
    await waitFor(() => expect(shareBodies(requests)).toHaveLength(1));
    expect(readOutbox().items).toEqual([first, second]);

    await act(async () => {
      changeAppState('background');
      mockNetworkListeners.forEach((listener) => listener({ isConnected: true }));
      response.resolve(jsonResponse(201, share()));
    });

    expect(readOutbox().items).toEqual([second]);
    expect(shareBodies(requests)).toHaveLength(1);
    await shareFromMenu();
    await waitFor(() => expect(readOutbox().items).toEqual([]));
    expect(shareBodies(requests)).toHaveLength(2);
  });

  it('S5가 보이는 동안 앱이 다시 활성화되면 남은 요청을 보낸다', async () => {
    const requests = fakeFetch(BASE_URL, {
      [TRIPS]: [jsonResponse(200, { trips: [TRIP] })],
      [SHARES]: [new TypeError('offline'), jsonResponse(201, share())],
    });
    addToOutbox(TRIP_ID, { url: LINK });
    await openFromShareMenu();
    expect(await screen.findByText('연결되면 자동으로 저장할게요.')).toBeOnTheScreen();

    await shareFromMenu();

    expect(await screen.findByText('저장했어요')).toBeOnTheScreen();
    const [first, retried] = shareBodies(requests);
    expect(retried).toEqual(first);
    expect(readOutbox().items).toEqual([]);
  });

  it('S5 밖에서는 앱이 다시 활성화돼도 보내지 않고, S5로 돌아오면 보낸다', async () => {
    const requests = fakeFetch(BASE_URL, {
      [TRIPS]: [jsonResponse(200, { trips: [TRIP] })],
      [SHARES]: [jsonResponse(201, share())],
    });
    await renderRouter(
      {
        _layout: () => <Stack />,
        index: () => <Text>여행방 목록</Text>,
        share: ShareScreen,
      },
      { initialUrl: '/' },
    );
    await testRouter.push('/share');
    await screen.findByRole('radio', { name: TRIP.name });
    await testRouter.back('/');
    addToOutbox(TRIP_ID, { url: LINK });

    await shareFromMenu();
    expect(shareBodies(requests)).toHaveLength(0);

    await testRouter.push('/share');
    await waitFor(() => expect(shareBodies(requests)).toHaveLength(1));
  });
});

describe('S5 공유 받기: 링크 없이 받은 텍스트', () => {
  const PLACE_TEXT = '해운대 ○○커피 꼭 가 보자\nwww.example.com';

  it('"링크를 찾지 못했어요"와 함께 받은 글을 장소명으로 채우고 바로 저장한다 (US-01)', async () => {
    const requests = fakeFetch(BASE_URL, {
      [TRIPS]: [jsonResponse(200, { trips: [TRIP] })],
      [SHARES]: [jsonResponse(201, share({ source_type: 'OTHER', source_url: null }))],
    });
    await openFromShareMenu(payload(PLACE_TEXT));

    expect(await screen.findByRole('alert')).toHaveTextContent(
      '링크를 찾지 못했어요. 장소명으로 검색할게요.',
    );
    expect(screen.getByRole('tab', { name: '장소명' })).toBeSelected();
    expect(screen.getByLabelText('장소명')).toHaveDisplayValue(PLACE_TEXT);

    await fireEvent.press(await screen.findByRole('radio', { name: TRIP.name }));
    await fireEvent.press(screen.getByRole('button', { name: '장소 확인' }));

    expect(await screen.findByText(`장소 확인 ${SHARE_ID}`)).toBeOnTheScreen();
    expect(screen.queryByText(/링크를 찾지 못했어요/)).toBeNull();
    expect(shareBodies(requests)).toEqual([
      { client_request_id: expect.any(String), url: null, text: PLACE_TEXT },
    ]);
  });

  it('링크 탭으로 바꾸면 안내를 숨기고, 다음에 받은 링크는 링크 탭에 채운다', async () => {
    fakeFetch(BASE_URL, { [TRIPS]: [jsonResponse(200, { trips: [TRIP] })] });
    await openFromShareMenu(payload('○○커피'));
    expect(await screen.findByRole('alert')).toHaveTextContent(/링크를 찾지 못했어요/);

    await fireEvent.press(screen.getByRole('tab', { name: '링크' }));
    expect(screen.queryByRole('alert')).toBeNull();

    await fireEvent.press(screen.getByRole('tab', { name: '장소명' }));
    await shareFromMenu(payload(LINK, 'url'));
    expect(screen.queryByRole('alert')).toBeNull();
    expect(screen.getByRole('tab', { name: '링크' })).toBeSelected();
    expect(screen.getByLabelText('링크')).toHaveDisplayValue(LINK);
  });
});

describe('S5 공유 받기: 여행방이 없을 때', () => {
  const NEW_TRIP_ID = '00000000-0000-4000-8000-000000000007';
  const NEW_SHARES = `POST /v1/trips/${NEW_TRIP_ID}/shares`;
  const REGIONS = 'GET /v1/regions';
  const CREATE_TRIP = 'POST /v1/trips';
  const INVITE_URL = 'https://api.test/i/fake-token';
  const created = {
    trip: {
      trip_id: NEW_TRIP_ID,
      name: '부산 여행',
      region_code: 'BUSAN',
      region_name: '부산',
      start_date: null,
      end_date: null,
      my_role: 'HOST',
      members: [
        {
          user_id: 'user-1',
          nickname: '서윤',
          role: 'HOST',
          joined_at: '2026-12-07T10:00:00Z',
        },
      ],
      candidate_count: 0,
      confirmed_count: 0,
      unresolved_count: 0,
      created_at: '2026-12-07T10:00:00Z',
    },
    invite: { token: 'fake-token', url: INVITE_URL, expires_at: '2099-12-31T10:00:00Z' },
  };

  async function createTripInShare(nickname = ' 서윤 ') {
    await fireEvent.changeText(await screen.findByLabelText('여행방 이름'), '부산 여행');
    await fireEvent.press(await screen.findByRole('radio', { name: '부산' }));
    await fireEvent.changeText(screen.getByLabelText('내 닉네임'), nickname);
    // 생성 응답을 기다리지 않는다. 응답 전에 화면이 바뀌는 경우를 테스트가 만든다.
    await userEvent.press(screen.getByRole('button', { name: '만들기' }));
  }

  function savedInvites(): unknown[] {
    return [...secureItems.values()].filter((value) => value.includes(INVITE_URL));
  }

  beforeEach(() => {
    [...secureItems.keys()]
      .filter((key) => key.startsWith('vamos.trip_invite.'))
      .forEach((key) => secureItems.delete(key));
  });

  it('받은 공유를 잃지 않고 같은 흐름에서 여행방을 만든 뒤 바로 저장한다 (US-01)', async () => {
    const requests = fakeFetch(BASE_URL, {
      [TRIPS]: [jsonResponse(200, { trips: [] })],
      [REGIONS]: [jsonResponse(200, { regions: [{ code: 'BUSAN', name: '부산' }] })],
      [CREATE_TRIP]: [jsonResponse(201, created)],
      [NEW_SHARES]: [jsonResponse(201, share({ trip_id: NEW_TRIP_ID }))],
    });
    await openFromShareMenu(payload(LINK, 'url'));

    expect(await screen.findByText('공유를 담을 여행방을 먼저 만들어 주세요.')).toBeOnTheScreen();
    expect(screen.getByText(LINK)).toBeOnTheScreen();
    await createTripInShare();

    const newTrip = await screen.findByRole('radio', { name: '부산 여행' });
    expect(newTrip).toBeChecked();
    expect(screen.getByLabelText('링크')).toHaveDisplayValue(LINK);
    expect(screen).toHavePathname('/share');
    expect(shareBodies(requests, CREATE_TRIP)).toEqual([
      {
        name: '부산 여행',
        nickname: '서윤',
        region_name: '부산',
        region_code: 'BUSAN',
        start_date: null,
        end_date: null,
      },
    ]);
    // 방장이 나중에 초대 화면을 다시 열 수 있게 초대 링크를 저장한다(D38).
    expect(savedInvites()).toHaveLength(1);

    await fireEvent.press(screen.getByRole('button', { name: '장소 확인' }));
    expect(await screen.findByText(`장소 확인 ${SHARE_ID}`)).toBeOnTheScreen();
    expect(shareBodies(requests, NEW_SHARES)).toEqual([
      { client_request_id: expect.any(String), url: LINK, text: null },
    ]);
  });

  it('닉네임은 앞뒤 공백을 지우고 2~12자여야 만든다 (D38)', async () => {
    const requests = fakeFetch(BASE_URL, {
      [TRIPS]: [jsonResponse(200, { trips: [] })],
      [REGIONS]: [jsonResponse(200, { regions: [{ code: 'BUSAN', name: '부산' }] })],
    });
    await openFromShareMenu(payload(LINK, 'url'));

    await createTripInShare('\u0085빛 ');

    expect(screen.getByText('닉네임을 2~12자로 입력해 주세요.')).toBeOnTheScreen();
    expect(shareBodies(requests, CREATE_TRIP)).toHaveLength(0);
  });

  it('여행방을 만드는 동안 새로 공유하면 새로 받은 값으로 이어 간다', async () => {
    const response = Promise.withResolvers<Response>();
    fakeFetch(BASE_URL, {
      [TRIPS]: [jsonResponse(200, { trips: [] })],
      [REGIONS]: [jsonResponse(200, { regions: [{ code: 'BUSAN', name: '부산' }] })],
    });
    const fetch = jest.mocked(globalThis.fetch);
    const base = fetch.getMockImplementation()!;
    fetch.mockImplementation(async (input, init) => {
      const recorded = await base(input, init);
      return init?.method === 'POST' && String(input).endsWith('/v1/trips')
        ? response.promise
        : recorded;
    });
    await openFromShareMenu(payload(LINK, 'url'));
    await createTripInShare();

    await shareFromMenu(payload('○○커피 해운대점'));
    await act(async () => response.resolve(jsonResponse(201, created)));

    expect(await screen.findByRole('radio', { name: '부산 여행' })).toBeChecked();
    expect(screen.getByLabelText('장소명')).toHaveDisplayValue('○○커피 해운대점');
  });

  it('여행방 생성 응답 전에 S5를 떠나면 초대 링크만 저장하고 화면을 바꾸지 않는다', async () => {
    const response = Promise.withResolvers<Response>();
    fakeFetch(BASE_URL, {
      [TRIPS]: [jsonResponse(200, { trips: [] })],
      [REGIONS]: [jsonResponse(200, { regions: [{ code: 'BUSAN', name: '부산' }] })],
    });
    const fetch = jest.mocked(globalThis.fetch);
    const base = fetch.getMockImplementation()!;
    fetch.mockImplementation(async (input, init) => {
      const recorded = await base(input, init);
      return init?.method === 'POST' && String(input).endsWith('/v1/trips')
        ? response.promise
        : recorded;
    });
    mockPayloads = [payload(LINK, 'url')];
    await renderRouter({
      _layout: () => <Stack />,
      index: () => <Text>여행방 목록</Text>,
      share: ShareScreen,
    });
    await testRouter.push('/share');
    await createTripInShare();
    await testRouter.back('/');

    await act(async () => response.resolve(jsonResponse(201, created)));

    expect(screen).toHavePathname('/');
    expect(screen.getByText('여행방 목록')).toBeOnTheScreen();
    await waitFor(() => expect(savedInvites()).toHaveLength(1));
  });
});
