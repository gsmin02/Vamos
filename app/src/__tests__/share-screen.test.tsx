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
import { AppState, Text } from 'react-native';

import HomeScreen from '@/app/index';
import ShareScreen from '@/app/share';
import { getDeviceToken } from '@/auth/device-token';
import { addToOutbox, readOutbox } from '@/share/outbox';
import {
  fakeFetch,
  jsonResponse,
  requestLines,
  type RecordedRequest,
} from '@/test-utils/fake-fetch';
import { colors } from '@/theme/tokens';

jest.mock('expo-secure-store', () => jest.requireActual('@/test-utils/fake-secure-store'));
jest.mock('expo-file-system', () => jest.requireActual('@/test-utils/fake-file-system'));
// 공유 메뉴로 받은 값은 없다. 공유 메뉴 수신은 share-menu-screen.test.tsx에서 확인한다.
jest.mock('expo-sharing', () => ({ getSharedPayloads: () => [], clearSharedPayloads() {} }));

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
const TRIP_ID = '00000000-0000-4000-8000-000000000001';
const SHARE_ID = '00000000-0000-4000-8000-000000000002';
const OTHER_TRIP_ID = '00000000-0000-4000-8000-000000000003';
const OTHER_SHARE_ID = '00000000-0000-4000-8000-000000000004';
const CANDIDATE_ID = '00000000-0000-4000-8000-000000000005';
const SHARES = `POST /v1/trips/${TRIP_ID}/shares`;
const LINK = 'https://www.instagram.com/p/XXXXXXXX/';
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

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

beforeAll(async () => {
  // 기기 등록을 마쳐 둔다. 각 테스트의 요청에는 기기 등록이 끼지 않는다.
  fakeFetch(BASE_URL, {
    'POST /v1/devices': [jsonResponse(201, { user_id: 'user-1', device_token: 'device-token-1' })],
  });
  await getDeviceToken();
});

beforeEach(() => {
  AppState.currentState = 'active';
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

type Fiber = { memoizedProps?: { onPress?: unknown }; return: Fiber | null };

/** 화면을 다시 그리기 전에 같은 렌더의 onPress를 두 번 부른다. 한 프레임 안에 들어온 연타다. */
async function pressTwiceInOneFrame(element: { unstable_fiber: unknown }) {
  let fiber = element.unstable_fiber as Fiber | null;
  while (fiber && typeof fiber.memoizedProps?.onPress !== 'function') fiber = fiber.return;
  const onPress = fiber?.memoizedProps?.onPress as () => void;
  await act(() => {
    onPress();
    onPress();
  });
}

async function renderShareScreen(initialUrl = `/share?tripId=${TRIP_ID}`) {
  await renderRouter(
    {
      _layout: () => <Stack />,
      share: ShareScreen,
      'shares/[shareId]': ShareDetailStub,
      'candidates/[candidateId]': CandidateDetailStub,
    },
    { initialUrl },
  );
  await screen.findByRole('radio', { name: '부산 2박 3일' });
}

describe('S5 공유 받기: 붙여넣기 등록', () => {
  it('앱 시작 화면의 공유 추가 버튼에서 S5를 연다', async () => {
    fakeFetch(BASE_URL, {
      [TRIPS]: [jsonResponse(200, { trips: [TRIP] }), jsonResponse(200, { trips: [TRIP] })],
    });
    await renderRouter({ index: HomeScreen, share: ShareScreen });

    expect(await screen.findByText(TRIP.name)).toBeOnTheScreen();
    await fireEvent.press(screen.getByRole('link', { name: '공유 추가' }));

    expect(screen).toHavePathname('/share');
    expect(await screen.findByRole('radio', { name: TRIP.name })).toBeOnTheScreen();
  });

  it.each(['', '[', '{}', 'null'])(
    '손상된 보관함(%p)을 안내하고 저장을 다시 할 수 있다',
    async (body) => {
      new File(Paths.document, 'vamos.share-outbox.json').writeSync(body);
      fakeFetch(BASE_URL, {
        [TRIPS]: [jsonResponse(200, { trips: [TRIP] })],
        [SHARES]: [jsonResponse(201, share())],
      });
      await renderShareScreen();
      expect(await screen.findByRole('alert')).toHaveTextContent(/보관함 파일이 손상됐어요/);

      await fireEvent.changeText(screen.getByLabelText('링크'), LINK);
      await fireEvent.press(screen.getByRole('button', { name: '저장' }));
      expect(await screen.findByText('저장했어요')).toBeOnTheScreen();
    },
  );

  it.each(['textSync', 'writeSync'] as const)(
    '파일 I/O 실패(%s) 후에도 입력을 유지하고 저장을 재시도한다',
    async (method) => {
      const requests = fakeFetch(BASE_URL, {
        [TRIPS]: [jsonResponse(200, { trips: [TRIP] })],
        [SHARES]: [jsonResponse(201, share())],
      });
      await renderShareScreen();
      await fireEvent.changeText(screen.getByLabelText('링크'), LINK);
      const failed = jest.spyOn(File.prototype, method).mockImplementation(() => {
        throw new Error('I/O failed');
      });
      await fireEvent.press(screen.getByRole('button', { name: '저장' }));
      expect(await screen.findByRole('alert')).toHaveTextContent(
        /보관함 파일을 읽거나 저장하지 못했어요/,
      );
      expect(screen.getByLabelText('링크')).toHaveDisplayValue(LINK);
      expect(shareBodies(requests)).toHaveLength(0);

      failed.mockRestore();
      await fireEvent.press(screen.getByRole('button', { name: '저장' }));
      expect(await screen.findByText('저장했어요')).toBeOnTheScreen();
      expect(screen.getByLabelText('링크')).toHaveDisplayValue('');
    },
  );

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

  it('고른 탭은 기본 색 면으로 표시해 고르지 않은 탭과 구분한다', async () => {
    fakeFetch(BASE_URL, { [TRIPS]: [jsonResponse(200, { trips: [TRIP] })] });
    await renderShareScreen();
    const selectedTab = { backgroundColor: colors.primary };

    expect(screen.getByRole('tab', { name: '링크' })).toHaveStyle(selectedTab);
    expect(screen.getByRole('tab', { name: '장소명' })).not.toHaveStyle(selectedTab);

    await fireEvent.press(screen.getByRole('tab', { name: '장소명' }));

    expect(screen.getByRole('tab', { name: '장소명' })).toHaveStyle(selectedTab);
    expect(screen.getByRole('tab', { name: '링크' })).not.toHaveStyle(selectedTab);
  });

  it('한 프레임 안에 저장을 두 번 눌러도 요청은 하나만 보관하고 보낸다', async () => {
    const requests = fakeFetch(BASE_URL, {
      [TRIPS]: [jsonResponse(200, { trips: [TRIP] })],
      [SHARES]: [jsonResponse(201, share({ source_type: 'OTHER', source_url: null }))],
    });
    await renderShareScreen();
    await fireEvent.press(screen.getByRole('tab', { name: '장소명' }));
    await fireEvent.changeText(screen.getByLabelText('장소명'), '○○커피 해운대점');

    await pressTwiceInOneFrame(screen.getByRole('button', { name: '저장' }));

    expect(await screen.findByText('저장했어요')).toBeOnTheScreen();
    expect(shareBodies(requests)).toHaveLength(1);
    expect(readOutbox().items).toEqual([]);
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

  it('주소의 여행방이 내 여행방 목록에 없으면 고르지 않은 상태로 시작한다', async () => {
    fakeFetch(BASE_URL, { [TRIPS]: [jsonResponse(200, { trips: [TRIP] })] });
    await renderShareScreen(`/share?tripId=${OTHER_TRIP_ID}`);

    await fireEvent.changeText(screen.getByLabelText('링크'), LINK);
    expect(screen.getByRole('radio', { name: TRIP.name })).not.toBeChecked();
    expect(screen.getByRole('button', { name: '저장' })).toBeDisabled();
  });

  it('여행방 목록을 읽는 동안에는 주소의 여행방으로 저장하지 않고, 멤버임을 확인하면 저장한다', async () => {
    const trips = Promise.withResolvers<Response>();
    const requests = fakeFetch(BASE_URL, {
      [TRIPS]: [trips.promise],
      [SHARES]: [jsonResponse(201, share())],
    });
    await renderRouter(
      { _layout: () => <Stack />, share: ShareScreen, 'shares/[shareId]': ShareDetailStub },
      { initialUrl: `/share?tripId=${TRIP_ID}` },
    );
    expect(screen.getByLabelText('여행방 불러오는 중')).toBeOnTheScreen();

    await fireEvent.changeText(screen.getByLabelText('링크'), LINK);
    const save = screen.getByRole('button', { name: '저장' });
    expect(save).toBeDisabled();
    await pressTwiceInOneFrame(save);
    expect(shareBodies(requests)).toEqual([]);
    expect(readOutbox().items).toEqual([]);

    await act(() => trips.resolve(jsonResponse(200, { trips: [TRIP] })));
    expect(await screen.findByRole('radio', { name: TRIP.name })).toBeChecked();
    expect(screen.getByRole('button', { name: '저장' })).toBeEnabled();
    await fireEvent.press(screen.getByRole('button', { name: '저장' }));
    await waitFor(() => expect(shareBodies(requests)).toHaveLength(1));
  });

  it('여행방 목록을 읽지 못하면 주소의 여행방으로 보관해 둔다 (D39)', async () => {
    fakeFetch(BASE_URL, {
      [TRIPS]: [new TypeError('offline')],
      [SHARES]: [new TypeError('Network request failed')],
    });
    await renderRouter(
      { _layout: () => <Stack />, share: ShareScreen },
      { initialUrl: `/share?tripId=${TRIP_ID}` },
    );
    await screen.findByRole('button', { name: '다시 시도' });

    await fireEvent.changeText(screen.getByLabelText('링크'), LINK);
    expect(screen.getByRole('button', { name: '저장' })).toBeEnabled();
    await fireEvent.press(screen.getByRole('button', { name: '저장' }));

    expect(await screen.findByText('연결되면 자동으로 저장할게요.')).toBeOnTheScreen();
    expect(readOutbox().items).toEqual([expect.objectContaining({ trip_id: TRIP_ID, url: LINK })]);
  });

  it('주소에 여행방이 여러 개면 미리 고르지 않는다', async () => {
    fakeFetch(BASE_URL, { [TRIPS]: [new TypeError('offline')] });
    await renderRouter(
      { _layout: () => <Stack />, share: ShareScreen },
      { initialUrl: `/share?tripId=${TRIP_ID}&tripId=${OTHER_TRIP_ID}` },
    );
    await screen.findByRole('button', { name: '다시 시도' });

    await fireEvent.changeText(screen.getByLabelText('링크'), LINK);
    expect(screen.getByRole('button', { name: '저장' })).toBeDisabled();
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
    expect(readOutbox().items).toHaveLength(1);

    mockNetworkListeners.forEach((listener) => listener({ isConnected: true }));

    await waitFor(() => expect(screen.queryByText('연결되면 자동으로 저장할게요.')).toBeNull());
    expect(screen.getByText('저장했어요')).toBeOnTheScreen();
    const [first, retried] = shareBodies(requests);
    expect(retried).toEqual(first);
    expect(readOutbox().items).toEqual([]);
  });

  it('앱을 다시 켜서 화면을 열면 보관함에 남은 요청을 보낸다', async () => {
    // 지난번 실행에서 보내지 못한 요청이 보관함 파일에 남아 있다.
    const saved = { client_request_id: 'request-1', trip_id: TRIP_ID, url: LINK, text: null };
    new File(Paths.document, 'vamos.share-outbox.json').writeSync(JSON.stringify([saved]));
    const requests = fakeFetch(BASE_URL, {
      [TRIPS]: [jsonResponse(200, { trips: [TRIP] })],
      [SHARES]: [jsonResponse(200, share())],
    });

    await renderShareScreen();

    await waitFor(() => expect(readOutbox().items).toEqual([]));
    expect(shareBodies(requests)).toEqual([
      { client_request_id: 'request-1', url: LINK, text: null },
    ]);
    expect(requestLines(requests)).toContain(TRIPS);
  });
});

describe('S5 공유 받기: 링크가 아닌 입력', () => {
  it('복수 거절을 다시 열어 수정할 수 있고 재전송 결과는 작성 중인 입력과 여행방을 유지한다', async () => {
    const otherTrip = { ...TRIP, trip_id: OTHER_TRIP_ID, name: '다른 여행' };
    const rejected = jsonResponse(400, {
      error: { code: 'INVALID_URL', message: '링크가 아님', field: 'url' },
    });
    const requests = fakeFetch(BASE_URL, {
      [TRIPS]: [jsonResponse(200, { trips: [TRIP, otherTrip] })],
      [SHARES]: [new TypeError('offline'), new TypeError('offline'), rejected, rejected.clone()],
    });
    addToOutbox(TRIP_ID, { url: '첫 링크' });
    addToOutbox(TRIP_ID, { url: '둘째 링크' });
    await renderShareScreen();
    await waitFor(() => expect(shareBodies(requests)).toHaveLength(2));
    await fireEvent.press(screen.getByRole('radio', { name: otherTrip.name }));
    await fireEvent.changeText(screen.getByLabelText('링크'), '작성 중인 링크');
    mockNetworkListeners.forEach((listener) => listener({ isConnected: true }));

    const first = await screen.findByRole('button', { name: '첫 링크 수정하기' });
    const second = await screen.findByRole('button', { name: '둘째 링크 수정하기' });
    expect(screen.getByLabelText('링크')).toHaveDisplayValue('작성 중인 링크');
    expect(screen.getByRole('radio', { name: otherTrip.name })).toBeChecked();
    expect(first).toBeDisabled();
    expect(second).toBeDisabled();

    await fireEvent.changeText(screen.getByLabelText('링크'), '');
    await fireEvent.press(first);
    expect(screen.getByLabelText('장소명')).toHaveDisplayValue('첫 링크');
    await fireEvent.press(screen.getByRole('button', { name: '수정 취소' }));
    await fireEvent.press(screen.getByRole('button', { name: '둘째 링크 수정하기' }));
    expect(screen.getByLabelText('장소명')).toHaveDisplayValue('둘째 링크');
  });

  it('거절된 요청은 보관함에서 삭제할 수 있다', async () => {
    const requests = fakeFetch(BASE_URL, {
      [TRIPS]: [jsonResponse(200, { trips: [TRIP] })],
      [SHARES]: [jsonResponse(404, { error: { code: 'NOT_FOUND', message: '없음', field: null } })],
    });
    addToOutbox(TRIP_ID, { url: LINK });
    await renderShareScreen();

    await fireEvent.press(await screen.findByRole('button', { name: `${LINK} 삭제` }));

    expect(screen.queryByRole('button', { name: `${LINK} 수정하기` })).toBeNull();
    expect(readOutbox().items).toEqual([]);
    expect(shareBodies(requests)).toHaveLength(1);
  });

  it('긴 거절 항목은 수정하기·삭제 버튼의 접근성 이름에서 40자로 줄인다', async () => {
    const long = '해운대 바다가 보이는 카페 '.repeat(20);
    fakeFetch(BASE_URL, {
      [TRIPS]: [jsonResponse(200, { trips: [TRIP] })],
      [SHARES]: [
        jsonResponse(422, { error: { code: 'INVALID_INPUT', message: '', field: 'text' } }),
      ],
    });
    addToOutbox(TRIP_ID, { text: long });
    await renderShareScreen();

    const short = `${[...long].slice(0, 40).join('')}…`;
    expect(await screen.findByRole('button', { name: `${short} 수정하기` })).toBeOnTheScreen();
    expect(screen.getByRole('button', { name: `${short} 삭제` })).toBeOnTheScreen();
  });

  it('링크 탭에 붙여넣은 공백 든 장소명은 링크 없이도 text로 보낸다 (D42)', async () => {
    const requests = fakeFetch(BASE_URL, {
      [TRIPS]: [jsonResponse(200, { trips: [TRIP] })],
      [SHARES]: [jsonResponse(201, share({ source_type: 'OTHER', source_url: null }))],
    });
    await renderShareScreen();

    await fireEvent.changeText(screen.getByLabelText('링크'), '○○커피 해운대점');
    await fireEvent.press(screen.getByRole('button', { name: '저장' }));

    expect(await screen.findByText('저장했어요')).toBeOnTheScreen();
    expect(shareBodies(requests)).toEqual([
      { client_request_id: expect.stringMatching(UUID), url: null, text: '○○커피 해운대점' },
    ]);
  });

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
    expect(readOutbox().items).toMatchObject([{ rejection: 'INVALID_URL', url: 'hello' }]);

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
  it('뒤 요청이 전송 중이어도 먼저 도착한 후보 보기를 제공하고 두 결과를 유지한다', async () => {
    fakeFetch(BASE_URL, { [TRIPS]: [jsonResponse(200, { trips: [TRIP] })] });
    const confirmed = jsonResponse(200, share({ status: 'CONFIRMED', candidate_id: CANDIDATE_ID }));
    let finishSecond!: (response: Response) => void;
    const second = new Promise<Response>((resolve) => {
      finishSecond = resolve;
    });
    const fetch = globalThis.fetch;
    const tripFetch = (fetch as jest.MockedFunction<typeof fetch>).getMockImplementation()!;
    jest
      .mocked(fetch)
      .mockImplementationOnce(tripFetch)
      .mockResolvedValueOnce(confirmed)
      .mockReturnValueOnce(second);
    addToOutbox(TRIP_ID, { url: LINK });
    addToOutbox(TRIP_ID, { text: '다른 장소' });
    await renderShareScreen();

    expect(await screen.findByRole('button', { name: '후보 보기' })).toBeOnTheScreen();
    expect(screen.queryByText('저장했어요')).toBeNull();
    finishSecond(jsonResponse(201, share({ source_url: null, shared_text: '다른 장소' })));
    expect(await screen.findByText('저장했어요')).toBeOnTheScreen();
    expect(screen.getByRole('button', { name: '후보 보기' })).toBeOnTheScreen();
  });

  it('S6에 있는 동안 연결을 감시하지 않고 S5로 돌아오면 대기 요청을 보낸다', async () => {
    const requests = fakeFetch(BASE_URL, {
      [TRIPS]: [jsonResponse(200, { trips: [TRIP] })],
      [SHARES]: [
        jsonResponse(201, share()),
        jsonResponse(201, share({ share_id: OTHER_SHARE_ID })),
      ],
    });
    await renderShareScreen();
    await fireEvent.changeText(screen.getByLabelText('링크'), LINK);
    await fireEvent.press(screen.getByRole('button', { name: '저장' }));
    await fireEvent.press(await screen.findByRole('button', { name: '장소 확인하기' }));
    expect(screen).toHavePathname(`/shares/${SHARE_ID}`);
    expect(mockNetworkListeners.size).toBe(0);
    addToOutbox(TRIP_ID, { text: '다른 장소' });
    mockNetworkListeners.forEach((listener) => listener({ isConnected: true }));
    expect(shareBodies(requests)).toHaveLength(1);

    await testRouter.back();
    expect(screen).toHavePathname('/share');
    await waitFor(() => expect(shareBodies(requests)).toHaveLength(2));
    expect(mockNetworkListeners.size).toBe(1);
  });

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

    expect(screen).toHavePathname(`/shares/${SHARE_ID}`);
    expect(screen.getByText(`장소 확인 ${SHARE_ID}`)).toBeOnTheScreen();
  });

  it('저장 결과가 여러 개면 가장 최근 것의 장소 확인하기만 주요 버튼으로 강조한다', async () => {
    fakeFetch(BASE_URL, {
      [TRIPS]: [jsonResponse(200, { trips: [TRIP] })],
      [SHARES]: [
        jsonResponse(201, share()),
        jsonResponse(
          201,
          share({ share_id: OTHER_SHARE_ID, source_url: null, shared_text: '새 장소' }),
        ),
      ],
    });
    await renderShareScreen();
    await fireEvent.changeText(screen.getByLabelText('링크'), LINK);
    await fireEvent.press(screen.getByRole('button', { name: '저장' }));
    expect(await screen.findByRole('button', { name: '장소 확인하기' })).toHaveStyle({
      backgroundColor: colors.primary,
    });

    await fireEvent.press(screen.getByRole('tab', { name: '장소명' }));
    await fireEvent.changeText(screen.getByLabelText('장소명'), '새 장소');
    await fireEvent.press(screen.getByRole('button', { name: '저장' }));
    expect(await screen.findAllByText('저장했어요')).toHaveLength(2);

    const [older, latest] = screen.getAllByRole('button', { name: '장소 확인하기' });
    expect(older).toHaveStyle({ backgroundColor: colors.surface });
    expect(latest).toHaveStyle({ backgroundColor: colors.primary });
  });
});

describe('S5 공유 받기: 버린 공유 항목', () => {
  const LIST_SHARES = `GET /v1/trips/${TRIP_ID}/shares`;

  it('재전송 응답이 이미 버린 항목이면 장소 확인 대신 버렸다고 알린다', async () => {
    fakeFetch(BASE_URL, {
      [TRIPS]: [jsonResponse(200, { trips: [TRIP] })],
      [SHARES]: [jsonResponse(200, share({ status: 'DISCARDED' }))],
    });
    await renderShareScreen();

    await fireEvent.changeText(screen.getByLabelText('링크'), LINK);
    await fireEvent.press(screen.getByRole('button', { name: '저장' }));

    expect(await screen.findByText('버린 공유 항목이에요')).toBeOnTheScreen();
    expect(screen.queryByText('저장했어요')).toBeNull();
    expect(screen.queryByRole('button', { name: '장소 확인하기' })).toBeNull();
  });

  it('S6에서 돌아왔을 때 목록에 없는 항목은 버린 것으로 바꿔 장소 확인하기를 없앤다', async () => {
    fakeFetch(BASE_URL, {
      [TRIPS]: [jsonResponse(200, { trips: [TRIP] })],
      [SHARES]: [jsonResponse(201, share())],
      [LIST_SHARES]: [jsonResponse(200, { shares: [] })],
    });
    await renderShareScreen();
    await fireEvent.changeText(screen.getByLabelText('링크'), LINK);
    await fireEvent.press(screen.getByRole('button', { name: '저장' }));
    await fireEvent.press(await screen.findByRole('button', { name: '장소 확인하기' }));
    expect(screen).toHavePathname(`/shares/${SHARE_ID}`);

    await testRouter.back();

    expect(await screen.findByText('버린 공유 항목이에요')).toBeOnTheScreen();
    expect(screen.queryByRole('button', { name: '장소 확인하기' })).toBeNull();
  });

  it('목록을 다시 읽는 사이 새로 저장한 공유는 늦게 온 목록에 없어도 버린 것으로 바꾸지 않는다', async () => {
    const list = Promise.withResolvers<Response>();
    fakeFetch(BASE_URL, {
      [TRIPS]: [jsonResponse(200, { trips: [TRIP] })],
      [SHARES]: [
        jsonResponse(201, share()),
        jsonResponse(
          201,
          share({ share_id: OTHER_SHARE_ID, source_url: null, shared_text: '새 장소' }),
        ),
      ],
      [LIST_SHARES]: [list.promise],
    });
    await renderShareScreen();
    await fireEvent.changeText(screen.getByLabelText('링크'), LINK);
    await fireEvent.press(screen.getByRole('button', { name: '저장' }));
    await fireEvent.press(await screen.findByRole('button', { name: '장소 확인하기' }));
    await testRouter.back();

    // 목록 응답이 늦는 사이 다른 공유를 저장한다.
    await fireEvent.press(screen.getByRole('tab', { name: '장소명' }));
    await fireEvent.changeText(screen.getByLabelText('장소명'), '새 장소');
    await fireEvent.press(screen.getByRole('button', { name: '저장' }));
    expect(await screen.findAllByText('저장했어요')).toHaveLength(2);

    // 목록은 새 공유를 저장하기 전에 읽은 것이라 새 공유가 빠져 있다.
    await act(() => list.resolve(jsonResponse(200, { shares: [share()] })));

    await waitFor(() =>
      screen
        .getAllByRole('button', { name: '장소 확인하기' })
        .forEach((button) => expect(button).toBeEnabled()),
    );
    expect(screen.queryByText('버린 공유 항목이에요')).toBeNull();
    expect(screen.getAllByText('저장했어요')).toHaveLength(2);
    expect(screen.getAllByRole('button', { name: '장소 확인하기' })).toHaveLength(2);
  });
});

describe('S5 공유 받기: 이미 후보가 된 링크', () => {
  it('응답 항목이 CONFIRMED면 "이미 후보에 있어요"와 함께 S8 후보 상세로 안내한다 (15 데이터 오류)', async () => {
    fakeFetch(BASE_URL, {
      [TRIPS]: [jsonResponse(200, { trips: [TRIP] })],
      [SHARES]: [
        jsonResponse(
          200,
          share({ status: 'CONFIRMED', candidate_id: CANDIDATE_ID, duplicate: true }),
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

    expect(screen).toHavePathname(`/candidates/${CANDIDATE_ID}`);
    expect(screen.getByText(`후보 상세 ${CANDIDATE_ID}`)).toBeOnTheScreen();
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

    expect(screen).toHavePathname(`/shares/${SHARE_ID}`);
  });
});
