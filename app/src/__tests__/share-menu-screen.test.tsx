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

import ShareScreen from '@/app/share';
import { getDeviceToken } from '@/auth/device-token';
import { addToOutbox, readOutbox } from '@/share/outbox';
import { fakeFetch, jsonResponse, type RecordedRequest } from '@/test-utils/fake-fetch';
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

beforeAll(async () => {
  fakeFetch(BASE_URL, {
    'POST /v1/devices': [jsonResponse(201, { user_id: 'user-1', device_token: 'device-token-1' })],
  });
  await getDeviceToken();
});

beforeEach(() => {
  mockPayloads = [];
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

/** 앱이 떠 있는 동안 공유 메뉴로 새 값을 받는다. 공유 확장이 본 앱을 다시 활성화한다. */
async function shareFromMenu(...payloads: SharePayload[]) {
  mockPayloads = payloads;
  await act(async () => {
    appStateListeners.forEach((listener) => listener('active'));
  });
}

function ShareDetailStub() {
  const { shareId } = useLocalSearchParams<{ shareId: string }>();
  return <Text>장소 확인 {shareId}</Text>;
}

async function openFromShareMenu(...payloads: SharePayload[]) {
  mockPayloads = payloads;
  await renderRouter(
    {
      _layout: () => <Stack />,
      share: ShareScreen,
      'shares/[shareId]': ShareDetailStub,
    },
    { initialUrl: '/share' },
  );
}

describe('S5 공유 받기: 공유 메뉴로 받은 링크·텍스트', () => {
  it('받은 링크를 채우고, 여행방을 고르면 장소 확인 → 저장으로 끝난다 (NFR-003)', async () => {
    const requests = fakeFetch(BASE_URL, {
      [TRIPS]: [jsonResponse(200, { trips: [TRIP] })],
      [SHARES]: [jsonResponse(201, share())],
    });
    await openFromShareMenu(payload(LINK, 'url'), payload('해운대 ○○커피'));

    expect(screen.getByRole('tab', { name: '링크' })).toBeSelected();
    expect(screen.getByLabelText('링크')).toHaveDisplayValue(LINK);
    expect(mockPayloads).toEqual([]);

    await fireEvent.press(await screen.findByRole('radio', { name: TRIP.name }));
    await fireEvent.press(screen.getByRole('button', { name: '저장' }));

    expect(await screen.findByText('저장했어요')).toBeOnTheScreen();
    expect(shareBodies(requests)).toEqual([
      { client_request_id: expect.any(String), url: LINK, text: '해운대 ○○커피' },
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
    await fireEvent.press(screen.getByRole('button', { name: '저장' }));

    await waitFor(() => expect(shareBodies(requests)).toHaveLength(1));
    expect(shareBodies(requests)).toEqual([
      { client_request_id: expect.any(String), url: null, text: MAP_TEXT },
    ]);
  });

  it('저장한 공유는 S5로 돌아오거나 앱이 다시 활성화돼도 다시 채우지 않는다', async () => {
    const requests = fakeFetch(BASE_URL, {
      [TRIPS]: [jsonResponse(200, { trips: [TRIP] })],
      [SHARES]: [jsonResponse(201, share())],
    });
    await openFromShareMenu(payload(LINK, 'url'));
    await fireEvent.press(await screen.findByRole('radio', { name: TRIP.name }));
    await fireEvent.press(screen.getByRole('button', { name: '저장' }));
    await fireEvent.press(await screen.findByRole('button', { name: '장소 확인하기' }));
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
    expect(readOutbox().items).toMatchObject([{ url: 'hello', rejection: 'INVALID_URL' }]);
  });
});

describe('S5 공유 받기: 임시 보관함 재전송 범위 (D42)', () => {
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
    await fireEvent.press(screen.getByRole('button', { name: '저장' }));

    expect(await screen.findByText('저장했어요')).toBeOnTheScreen();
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

    await fireEvent.press(screen.getByRole('button', { name: '저장' }));
    expect(await screen.findByText('저장했어요')).toBeOnTheScreen();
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
