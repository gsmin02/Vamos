import {
  confirmCandidate,
  confirmShare,
  createComment,
  createShare,
  createTrip,
  discardShare,
  getCandidate,
  getDecisions,
  getHealth,
  getResults,
  getTrip,
  joinTrip,
  listCandidates,
  listComments,
  listRegions,
  listShares,
  listTrips,
  reissueInvite,
  resolveShare,
  saveVote,
  searchShare,
  unconfirmCandidate,
  updateCandidate,
  uploadScreenshot,
} from '@/api/endpoints';
import type { Trip } from '@/api/types';
import { getDeviceToken } from '@/auth/device-token';
import { fakeFetch, jsonResponse, requestLines } from '@/test-utils/fake-fetch';

jest.mock('expo-secure-store', () => jest.requireActual('@/test-utils/fake-secure-store'));
jest.mock('expo-file-system', () => jest.requireActual('@/test-utils/fake-file-system'));

const BASE_URL = 'https://api.test';
process.env.EXPO_PUBLIC_API_BASE_URL = BASE_URL;

beforeAll(async () => {
  // 첫 실행 기기 등록을 마쳐 둔다. 각 테스트의 요청에는 기기 등록이 끼지 않는다.
  fakeFetch(BASE_URL, {
    'POST /v1/devices': [jsonResponse(201, { user_id: 'user-1', device_token: 'device-token-1' })],
  });
  await getDeviceToken();
});

afterEach(() => {
  jest.restoreAllMocks();
});

const FORM_DATA = 'multipart/form-data';

/** PNG 파일의 첫 8바이트(파일 서명) */
const PNG_BYTES = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a];

/** 파일 이름이 있는 이미지 Blob. 앱에서는 expo-file-system의 File이 이 자리에 온다. */
function screenshot(name: string, type: string): Blob & { name: string } {
  return Object.assign(new Blob([new Uint8Array(PNG_BYTES)], { type }), { name });
}

type EndpointCase = {
  name: string;
  call: () => Promise<unknown>;
  line: string;
  /** 보낸 JSON 본문. undefined면 본문이 없고, FORM_DATA면 multipart 본문이다. */
  body?: unknown;
  /** api.md 2장의 권한이 '없음'이라 기기 토큰을 붙이지 않는 엔드포인트 */
  public?: true;
};

// POST /v1/devices는 토큰 보관과 함께 device-token.test.ts에서 확인한다.
// GET /i/{invite_token}의 HTML 응답은 브라우저가 처리한다.
const ENDPOINTS: EndpointCase[] = [
  { name: 'getHealth', call: () => getHealth(), line: 'GET /health', public: true },
  { name: 'listRegions', call: () => listRegions(), line: 'GET /v1/regions' },
  {
    name: 'createTrip',
    call: () =>
      createTrip({
        name: '부산 2박 3일',
        region_code: 'BUSAN',
        region_name: '부산',
        start_date: '2026-12-20',
        end_date: '2026-12-22',
        nickname: '서윤',
      }),
    line: 'POST /v1/trips',
    body: {
      name: '부산 2박 3일',
      region_code: 'BUSAN',
      region_name: '부산',
      start_date: '2026-12-20',
      end_date: '2026-12-22',
      nickname: '서윤',
    },
  },
  { name: 'listTrips', call: () => listTrips(), line: 'GET /v1/trips' },
  { name: 'getTrip', call: () => getTrip('trip-1'), line: 'GET /v1/trips/trip-1' },
  {
    name: 'reissueInvite',
    call: () => reissueInvite('trip-1'),
    line: 'POST /v1/trips/trip-1/invite',
  },
  {
    name: 'joinTrip',
    call: () => joinTrip('q3ZkP0_-token', { nickname: '민준' }),
    line: 'POST /v1/invites/q3ZkP0_-token/join',
    body: { nickname: '민준' },
  },
  {
    name: 'createShare',
    call: () =>
      createShare('trip-1', {
        client_request_id: '0f8e2a54-3f0b-4b8e-9b7a-2d4f1e6c8a90',
        url: 'https://www.instagram.com/p/XXXXXXXX/',
        text: null,
      }),
    line: 'POST /v1/trips/trip-1/shares',
    body: {
      client_request_id: '0f8e2a54-3f0b-4b8e-9b7a-2d4f1e6c8a90',
      url: 'https://www.instagram.com/p/XXXXXXXX/',
      text: null,
    },
  },
  { name: 'listShares', call: () => listShares('trip-1'), line: 'GET /v1/trips/trip-1/shares' },
  {
    name: 'discardShare',
    call: () => discardShare('share-1'),
    line: 'POST /v1/shares/share-1/discard',
  },
  {
    name: 'resolveShare',
    call: () => resolveShare('share-1'),
    line: 'POST /v1/shares/share-1/resolve',
  },
  {
    name: 'searchShare',
    call: () => searchShare('share-1', { query: '○○커피 해운대점' }),
    line: 'POST /v1/shares/share-1/search',
    body: { query: '○○커피 해운대점' },
  },
  {
    name: 'confirmShare',
    call: () =>
      confirmShare('share-1', {
        provider: 'KAKAO',
        provider_place_id: '12345678',
        query: '○○커피 해운대점',
        categories: ['CAFE'],
        reason: '바다 보이는 루프탑',
      }),
    line: 'POST /v1/shares/share-1/confirm',
    body: {
      provider: 'KAKAO',
      provider_place_id: '12345678',
      query: '○○커피 해운대점',
      categories: ['CAFE'],
      reason: '바다 보이는 루프탑',
    },
  },
  {
    name: 'listCandidates',
    call: () => listCandidates('trip-1'),
    line: 'GET /v1/trips/trip-1/candidates',
  },
  {
    name: 'getCandidate',
    call: () => getCandidate('candidate-1'),
    line: 'GET /v1/candidates/candidate-1',
  },
  {
    name: 'updateCandidate',
    call: () => updateCandidate('candidate-1', { categories: ['CAFE', 'SHOP'] }),
    line: 'PATCH /v1/candidates/candidate-1',
    body: { categories: ['CAFE', 'SHOP'] },
  },
  {
    name: 'saveVote',
    call: () =>
      saveVote('candidate-1', { choice: 'HARD', hard_reason: 'DIET', memo: '회는 못 먹어요' }),
    line: 'PUT /v1/candidates/candidate-1/vote',
    body: { choice: 'HARD', hard_reason: 'DIET', memo: '회는 못 먹어요' },
  },
  { name: 'getResults', call: () => getResults('trip-1'), line: 'GET /v1/trips/trip-1/results' },
  {
    name: 'confirmCandidate',
    call: () => confirmCandidate('candidate-1'),
    line: 'POST /v1/candidates/candidate-1/confirm',
  },
  {
    name: 'unconfirmCandidate',
    call: () => unconfirmCandidate('candidate-1'),
    line: 'DELETE /v1/candidates/candidate-1/confirm',
  },
  {
    name: 'getDecisions',
    call: () => getDecisions('trip-1'),
    line: 'GET /v1/trips/trip-1/decisions',
  },
  {
    name: 'uploadScreenshot',
    call: () => uploadScreenshot('trip-1', screenshot('screenshot.jpg', 'image/jpeg')),
    line: 'POST /v1/trips/trip-1/screenshots',
    body: FORM_DATA,
  },
  {
    name: 'createComment',
    call: () => createComment('candidate-1', { body: '오픈 시간 맞춰 가요' }),
    line: 'POST /v1/candidates/candidate-1/comments',
    body: { body: '오픈 시간 맞춰 가요' },
  },
  {
    name: 'listComments',
    call: () => listComments('candidate-1'),
    line: 'GET /v1/candidates/candidate-1/comments',
  },
];

describe('API 엔드포인트 함수', () => {
  it.each(ENDPOINTS)('$name → $line', async ({ call, line, body, public: isPublic }) => {
    const requests = fakeFetch(BASE_URL, { [line]: [jsonResponse(200, {})] });

    await call();

    expect(requestLines(requests)).toEqual([line]);
    expect(requests[0].headers.authorization).toBe(isPublic ? undefined : 'Bearer device-token-1');
    const sent = requests[0].body;
    if (body === undefined) {
      expect(sent).toBeUndefined();
    } else if (body === FORM_DATA) {
      expect(sent).toBeInstanceOf(FormData);
    } else {
      expect(JSON.parse(String(sent))).toEqual(body);
    }
  });

  it('응답 본문을 그대로 돌려준다', async () => {
    const trip: Trip = {
      trip_id: 'trip-1',
      name: '부산 2박 3일',
      region_code: 'BUSAN',
      region_name: '부산',
      start_date: '2026-12-20',
      end_date: '2026-12-22',
      my_role: 'HOST',
      members: [
        { user_id: 'user-1', nickname: '서윤', role: 'HOST', joined_at: '2026-12-01T10:00:00Z' },
      ],
      candidate_count: 3,
      confirmed_count: 1,
      unresolved_count: 1,
      created_at: '2026-12-01T10:00:00Z',
    };
    fakeFetch(BASE_URL, { 'GET /v1/trips/trip-1': [jsonResponse(200, trip)] });

    await expect(getTrip('trip-1')).resolves.toEqual(trip);
  });

  it('JSON 본문을 보낼 때만 Content-Type: application/json을 붙인다', async () => {
    const requests = fakeFetch(BASE_URL, {
      'POST /v1/trips/trip-1/shares': [jsonResponse(201, {})],
      'GET /v1/trips/trip-1': [jsonResponse(200, {})],
    });

    await createShare('trip-1', { client_request_id: 'request-1', text: '○○커피 해운대점' });
    await getTrip('trip-1');

    expect(requests[0].headers['content-type']).toBe('application/json');
    expect(requests[1].headers['content-type']).toBeUndefined();
  });

  it('경로에 넣는 값은 인코딩해 다른 경로로 새지 않게 한다', async () => {
    const requests = fakeFetch(BASE_URL, {
      'POST /v1/invites/a%2Fb%3Fc%23d/join': [jsonResponse(200, {})],
    });

    await joinTrip('a/b?c#d', { nickname: '민준' });

    expect(requestLines(requests)).toEqual(['POST /v1/invites/a%2Fb%3Fc%23d/join']);
  });
});

describe('경로에 넣을 수 없는 값', () => {
  it.each(['', '.', '..'])(
    '빈 값과 점 세그먼트(%p)는 URL 정규화로 다른 경로가 되므로 보내지 않고 404 NOT_FOUND로 거절한다',
    async (value) => {
      const requests = fakeFetch(BASE_URL);

      // 동기로 던지지 않고 거절된 Promise를 돌려줘야 화면의 then/catch가 받는다.
      const result = getTrip(value);

      // 서버가 없는 경로에 주는 응답(api.md 3장의 404 NOT_FOUND)과 같은 상태로 거절한다.
      await expect(result).rejects.toMatchObject({
        name: 'ApiError',
        code: 'NOT_FOUND',
        status: 404,
      });
      await expect(joinTrip(value, { nickname: '민준' })).rejects.toMatchObject({
        code: 'NOT_FOUND',
        status: 404,
      });
      expect(requests).toHaveLength(0);
    },
  );

  it('점이 들어 있어도 세그먼트 전체가 점이 아니면 보낸다', async () => {
    const requests = fakeFetch(BASE_URL, {
      'POST /v1/invites/a...b/join': [jsonResponse(200, {})],
    });

    await joinTrip('a...b', { nickname: '민준' });

    expect(requestLines(requests)).toEqual(['POST /v1/invites/a...b/join']);
  });
});

describe('쿼리 문자열', () => {
  it('공유 항목 상태는 같은 이름으로 여러 번 붙인다(D18)', async () => {
    const line =
      'GET /v1/trips/trip-1/shares?status=RECEIVED&status=NEEDS_CONFIRMATION&status=NEEDS_INPUT';
    const requests = fakeFetch(BASE_URL, { [line]: [jsonResponse(200, { shares: [] })] });

    await listShares('trip-1', ['RECEIVED', 'NEEDS_CONFIRMATION', 'NEEDS_INPUT']);

    expect(requestLines(requests)).toEqual([line]);
  });

  it('후보 목록의 범주와 정렬을 붙인다', async () => {
    const line = 'GET /v1/trips/trip-1/candidates?category=CAFE&sort=created';
    const requests = fakeFetch(BASE_URL, { [line]: [jsonResponse(200, { candidates: [] })] });

    await listCandidates('trip-1', { category: 'CAFE', sort: 'created' });

    expect(requestLines(requests)).toEqual([line]);
  });

  it('AI 재해석은 mode=ai를 붙인다', async () => {
    const line = 'POST /v1/shares/share-1/resolve?mode=ai';
    const requests = fakeFetch(BASE_URL, { [line]: [jsonResponse(200, {})] });

    await resolveShare('share-1', 'ai');

    expect(requestLines(requests)).toEqual([line]);
  });
});

describe('공유 저장·장소 해석 제한 시간(NFR-001)', () => {
  /** 받은 signal이 중단되면 실패하는 fetch. 응답은 오지 않는다. */
  function hangingFetch() {
    jest.spyOn(globalThis, 'fetch').mockImplementation(
      (_input, init) =>
        new Promise((_resolve, reject) => {
          init?.signal?.addEventListener('abort', () => reject(new Error('aborted')));
        }),
    );
  }

  beforeEach(() => {
    jest.useFakeTimers();
    hangingFetch();
  });

  afterEach(() => {
    jest.useRealTimers();
  });

  it.each([
    ['기본 해석', 8000, () => resolveShare('share-1')],
    ['AI 재해석', 11000, () => resolveShare('share-1', 'ai')],
    ['재검색', 8000, () => searchShare('share-1', { query: '○○커피' })],
    [
      '공유 저장',
      5000,
      () => createShare('trip-1', { client_request_id: 'request-1', url: null, text: '○○커피' }),
    ],
  ])('%s 요청에 응답이 없으면 %ims 뒤 멈추고 NETWORK_ERROR다', async (_name, timeoutMs, call) => {
    const settled = jest.fn();
    const request = call().then(
      () => settled('resolved'),
      (error: unknown) => {
        settled('rejected');
        return error;
      },
    );

    await jest.advanceTimersByTimeAsync(timeoutMs - 1);
    expect(settled).not.toHaveBeenCalled();
    await jest.advanceTimersByTimeAsync(1);

    expect(await request).toMatchObject({ code: 'NETWORK_ERROR', status: null });
  });
});

describe('PATCH /v1/candidates/{candidate_id} 본문(D24)', () => {
  async function sentPatchBody(patch: Parameters<typeof updateCandidate>[1]): Promise<string> {
    const requests = fakeFetch(BASE_URL, {
      'PATCH /v1/candidates/candidate-1': [jsonResponse(200, {})],
    });
    await updateCandidate('candidate-1', patch);
    return String(requests[0].body);
  }

  it('범주만 넘기면 범주만 보내 추천 이유를 그대로 둔다', async () => {
    expect(await sentPatchBody({ categories: ['CAFE', 'SHOP'] })).toBe(
      '{"categories":["CAFE","SHOP"]}',
    );
  });

  it('reason: null은 null로 보내 추천 이유를 지운다', async () => {
    expect(await sentPatchBody({ reason: null })).toBe('{"reason":null}');
  });

  it('undefined인 필드는 생략으로 보고 보내지 않는다', async () => {
    expect(await sentPatchBody({ categories: ['FOOD'], reason: undefined })).toBe(
      '{"categories":["FOOD"]}',
    );
  });
});

describe('스크린샷 업로드', () => {
  // 앱에서는 React Native의 FormData에 Expo가 패치를 더하고, expo/fetch가 본문을 multipart로 바꾼다.
  // Jest의 FormData는 Node 구현이라 앱과 같은 FormData로 바꿔 끼우고, Expo의 인코더로 본문을 만들어 본다.
  const NodeFormData = globalThis.FormData;
  const { convertFormDataAsync } = jest.requireActual<{
    convertFormDataAsync(form: FormData, boundary: string): Promise<{ body: Uint8Array }>;
  }>('expo/src/winter/fetch/convertFormData');

  beforeAll(() => {
    const AppFormData = jest.requireActual<{ default: typeof FormData }>(
      'react-native/Libraries/Network/FormData',
    ).default;
    jest
      .requireActual<{ installFormDataPatch(formData: typeof FormData): void }>(
        'expo/src/winter/FormData',
      )
      .installFormDataPatch(AppFormData);
    globalThis.FormData = AppFormData;
  });

  afterAll(() => {
    globalThis.FormData = NodeFormData;
  });

  it('image 필드에 파일 이름·MIME 타입·바이트를 multipart로 보내고 Content-Type은 fetch가 정하게 둔다', async () => {
    const requests = fakeFetch(BASE_URL, {
      'POST /v1/trips/trip-1/screenshots': [jsonResponse(201, {})],
    });

    await uploadScreenshot('trip-1', screenshot('screenshot.png', 'image/png'));

    const { body } = await convertFormDataAsync(requests[0].body as FormData, 'BOUNDARY');
    const text = (value: string) => [...new TextEncoder().encode(value)];
    expect([...body]).toEqual([
      ...text('--BOUNDARY\r\n'),
      ...text('content-disposition: form-data; name="image"; filename="screenshot.png"\r\n'),
      ...text('content-type: image/png\r\n\r\n'),
      ...PNG_BYTES,
      ...text('\r\n--BOUNDARY--\r\n'),
    ]);
    expect(requests[0].headers['content-type']).toBeUndefined();
  });
});
