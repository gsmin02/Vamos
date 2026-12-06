import { File, Paths } from 'expo-file-system';
import { useLocalSearchParams } from 'expo-router';
import { fireEvent, renderRouter, screen, waitFor } from 'expo-router/testing-library';
import { Text } from 'react-native';

import ShareScreen from '@/app/share';
import { getDeviceToken } from '@/auth/device-token';
import { listOutbox } from '@/share/outbox';
import {
  fakeFetch,
  jsonResponse,
  requestLines,
  type RecordedRequest,
} from '@/test-utils/fake-fetch';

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

const TRIPS = 'GET /v1/trips';
const SHARES = 'POST /v1/trips/trip-1/shares';
const LINK = 'https://www.instagram.com/p/XXXXXXXX/';
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

const TRIP = {
  trip_id: 'trip-1',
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
    source_url: LINK,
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

function shareBodies(requests: RecordedRequest[]): unknown[] {
  return requests
    .filter((request) => `${request.method} ${request.path}` === SHARES)
    .map((request) => JSON.parse(String(request.body)));
}

/** 이어지는 화면(S6 장소 확인)의 자리 */
function ShareDetailStub() {
  const { shareId } = useLocalSearchParams<{ shareId: string }>();
  return <Text>장소 확인 {shareId}</Text>;
}

/** 이어지는 화면(S8 후보 상세)의 자리 */
function CandidateDetailStub() {
  const { candidateId } = useLocalSearchParams<{ candidateId: string }>();
  return <Text>후보 상세 {candidateId}</Text>;
}

async function renderShareScreen(initialUrl = '/share?tripId=trip-1') {
  await renderRouter(
    {
      share: ShareScreen,
      'shares/[shareId]': ShareDetailStub,
      'candidates/[candidateId]': CandidateDetailStub,
    },
    { initialUrl },
  );
  await screen.findByRole('radio', { name: '부산 2박 3일' });
}

describe('S5 공유 받기: 붙여넣기 등록', () => {
  it('붙여넣은 링크를 url로 저장 요청한다', async () => {
    const requests = fakeFetch(BASE_URL, {
      [TRIPS]: [jsonResponse(200, { trips: [TRIP] })],
      [SHARES]: [jsonResponse(201, share())],
    });
    await renderShareScreen();

    await fireEvent.changeText(screen.getByLabelText('링크'), `  ${LINK}  `);
    await fireEvent.press(screen.getByRole('button', { name: '저장' }));

    await waitFor(() => expect(shareBodies(requests)).toHaveLength(1));
    expect(shareBodies(requests)).toEqual([
      { client_request_id: expect.stringMatching(UUID), url: LINK, text: null },
    ]);
    expect(requests[0].headers.authorization).toBe('Bearer device-token-1');
  });

  it('장소명 탭에서 입력한 장소명을 text로 저장 요청한다', async () => {
    const requests = fakeFetch(BASE_URL, {
      [TRIPS]: [jsonResponse(200, { trips: [TRIP] })],
      [SHARES]: [jsonResponse(201, share({ source_type: 'OTHER', source_url: null }))],
    });
    await renderShareScreen();

    await fireEvent.press(screen.getByRole('tab', { name: '장소명' }));
    await fireEvent.changeText(screen.getByLabelText('장소명'), '○○커피 해운대점');
    await fireEvent.press(screen.getByRole('button', { name: '저장' }));

    await waitFor(() => expect(shareBodies(requests)).toHaveLength(1));
    expect(shareBodies(requests)).toEqual([
      { client_request_id: expect.stringMatching(UUID), url: null, text: '○○커피 해운대점' },
    ]);
  });

  it('여행방을 고르고 입력해야 저장할 수 있다', async () => {
    fakeFetch(BASE_URL, { [TRIPS]: [jsonResponse(200, { trips: [TRIP] })] });
    await renderShareScreen('/share');

    const save = screen.getByRole('button', { name: '저장' });
    await fireEvent.changeText(screen.getByLabelText('링크'), LINK);
    expect(save).toBeDisabled();

    await fireEvent.press(screen.getByRole('radio', { name: '부산 2박 3일' }));
    expect(screen.getByRole('radio', { name: '부산 2박 3일' })).toBeChecked();
    expect(save).toBeEnabled();

    await fireEvent.changeText(screen.getByLabelText('링크'), '   ');
    expect(save).toBeDisabled();
  });

  it('서버에 닿지 못하면 보관 중으로 보여 주고, 네트워크가 돌아오면 같은 요청 ID로 다시 보낸다', async () => {
    const requests = fakeFetch(BASE_URL, {
      [TRIPS]: [jsonResponse(200, { trips: [TRIP] })],
      [SHARES]: [new TypeError('Network request failed'), jsonResponse(200, share())],
    });
    await renderShareScreen();

    await fireEvent.changeText(screen.getByLabelText('링크'), LINK);
    await fireEvent.press(screen.getByRole('button', { name: '저장' }));

    expect(await screen.findByText('연결되면 자동으로 저장할게요.')).toBeOnTheScreen();
    expect(screen.getByText(LINK)).toBeOnTheScreen();
    expect(listOutbox()).toHaveLength(1);

    mockNetworkListeners.forEach((listener) => listener({ isConnected: true }));

    await waitFor(() => expect(screen.queryByText('연결되면 자동으로 저장할게요.')).toBeNull());
    expect(screen.getByText('저장했어요')).toBeOnTheScreen();
    const [first, retried] = shareBodies(requests);
    expect(retried).toEqual(first);
    expect(listOutbox()).toEqual([]);
  });

  it('앱을 다시 켜서 화면을 열면 보관함에 남은 요청을 보낸다', async () => {
    // 지난번 실행에서 보내지 못한 요청이 보관함 파일에 남아 있다.
    const saved = { client_request_id: 'request-1', trip_id: 'trip-1', url: LINK, text: null };
    new File(Paths.document, 'vamos.share-outbox.json').writeSync(JSON.stringify([saved]));
    const requests = fakeFetch(BASE_URL, {
      [TRIPS]: [jsonResponse(200, { trips: [TRIP] })],
      [SHARES]: [jsonResponse(200, share())],
    });

    await renderShareScreen();

    await waitFor(() => expect(listOutbox()).toEqual([]));
    expect(shareBodies(requests)).toEqual([
      { client_request_id: 'request-1', url: LINK, text: null },
    ]);
    expect(requestLines(requests)).toContain(TRIPS);
  });
});

describe('S5 공유 받기: 링크가 아닌 입력', () => {
  it('INVALID_URL이면 장소명 검색을 안내하고, 입력한 글자를 장소명으로 옮겨 저장할 수 있다 (TC-11)', async () => {
    const requests = fakeFetch(BASE_URL, {
      [TRIPS]: [jsonResponse(200, { trips: [TRIP] })],
      [SHARES]: [
        jsonResponse(400, {
          error: { code: 'INVALID_URL', message: '링크가 아님', field: 'url' },
        }),
        jsonResponse(201, share({ source_type: 'OTHER', source_url: null })),
      ],
    });
    await renderShareScreen();

    await fireEvent.changeText(screen.getByLabelText('링크'), 'hello');
    await fireEvent.press(screen.getByRole('button', { name: '저장' }));

    expect(await screen.findByRole('alert')).toHaveTextContent(
      '링크를 찾지 못했어요. 장소명을 입력해 주세요.',
    );
    expect(screen.getByRole('tab', { name: '장소명' })).toBeSelected();
    expect(screen.getByLabelText('장소명')).toHaveDisplayValue('hello');
    expect(listOutbox()).toEqual([]);

    await fireEvent.press(screen.getByRole('button', { name: '저장' }));

    await waitFor(() => expect(shareBodies(requests)).toHaveLength(2));
    const [rejected, retried] = shareBodies(requests) as Record<string, unknown>[];
    expect(rejected).toMatchObject({ url: 'hello', text: null });
    expect(retried).toMatchObject({ url: null, text: 'hello' });
    // 다른 요청이므로 보관함 항목도, 요청 ID도 새로 만든다.
    expect(retried.client_request_id).not.toBe(rejected.client_request_id);
  });
});

describe('S5 공유 받기: 저장 완료', () => {
  it('저장되면 저장 완료를 보여 주고 S6 장소 확인으로 이어진다 (US-01)', async () => {
    fakeFetch(BASE_URL, {
      [TRIPS]: [jsonResponse(200, { trips: [TRIP] })],
      [SHARES]: [jsonResponse(201, share())],
    });
    await renderShareScreen();

    await fireEvent.changeText(screen.getByLabelText('링크'), LINK);
    await fireEvent.press(screen.getByRole('button', { name: '저장' }));

    expect(await screen.findByText('저장했어요')).toBeOnTheScreen();
    expect(screen.getByLabelText('링크')).toHaveDisplayValue('');

    await fireEvent.press(screen.getByRole('button', { name: '장소 확인하기' }));

    expect(screen).toHavePathname('/shares/share-1');
    expect(screen.getByText('장소 확인 share-1')).toBeOnTheScreen();
  });
});

describe('S5 공유 받기: 이미 후보가 된 링크', () => {
  it('응답 항목이 CONFIRMED면 "이미 후보에 있어요"와 함께 S8 후보 상세로 안내한다 (15 데이터 오류)', async () => {
    fakeFetch(BASE_URL, {
      [TRIPS]: [jsonResponse(200, { trips: [TRIP] })],
      [SHARES]: [
        jsonResponse(
          200,
          share({ status: 'CONFIRMED', candidate_id: 'candidate-1', duplicate: true }),
        ),
      ],
    });
    await renderShareScreen();

    await fireEvent.changeText(screen.getByLabelText('링크'), LINK);
    await fireEvent.press(screen.getByRole('button', { name: '저장' }));

    expect(await screen.findByText('이미 후보에 있어요')).toBeOnTheScreen();
    expect(screen.queryByText('저장했어요')).toBeNull();
    expect(screen.queryByRole('button', { name: '장소 확인하기' })).toBeNull();

    await fireEvent.press(screen.getByRole('button', { name: '후보 보기' }));

    expect(screen).toHavePathname('/candidates/candidate-1');
    expect(screen.getByText('후보 상세 candidate-1')).toBeOnTheScreen();
  });

  it('같은 링크라도 아직 확정 전이면(duplicate: true) 기존 항목으로 장소 확인을 이어 간다', async () => {
    fakeFetch(BASE_URL, {
      [TRIPS]: [jsonResponse(200, { trips: [TRIP] })],
      [SHARES]: [jsonResponse(200, share({ status: 'NEEDS_INPUT', duplicate: true }))],
    });
    await renderShareScreen();

    await fireEvent.changeText(screen.getByLabelText('링크'), LINK);
    await fireEvent.press(screen.getByRole('button', { name: '저장' }));
    await fireEvent.press(await screen.findByRole('button', { name: '장소 확인하기' }));

    expect(screen).toHavePathname('/shares/share-1');
  });
});
