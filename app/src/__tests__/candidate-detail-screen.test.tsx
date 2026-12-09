import { Stack } from 'expo-router';
import { act, fireEvent, renderRouter, screen, testRouter } from 'expo-router/testing-library';
import { Linking, Text } from 'react-native';

import type { CandidateDetail, CandidateSource } from '@/api/types';
import CandidateDetailScreen from '@/app/candidates/[candidateId]';
import { getDeviceToken } from '@/auth/device-token';
import { fakeFetch, jsonResponse, requestLines } from '@/test-utils/fake-fetch';
import { pressIn } from '@/test-utils/press-in';
import { hasTouchArea } from '@/test-utils/touch-area';

jest.mock('expo-secure-store', () => jest.requireActual('@/test-utils/fake-secure-store'));

const BASE_URL = 'https://api.test';
process.env.EXPO_PUBLIC_API_BASE_URL = BASE_URL;

const ID = '00000000-0000-4000-8000-000000000001';
const PATH = `/v1/candidates/${ID}`;
const GET = `GET ${PATH}`;
const PATCH = `PATCH ${PATH}`;
const PUT = `PUT ${PATH}/vote`;
const URL = 'https://www.instagram.com/p/XXXXXXXX/';
const TIME = '2026-12-01T10:00:00Z';
const member = { user_id: 'member-1', nickname: '서윤' };
const source: CandidateSource = {
  share_id: 'share-1',
  source_type: 'INSTAGRAM',
  source_url: URL,
  meta_title: '해운대 카페 후기',
  shared_by: member,
  created_at: TIME,
};
const candidate: CandidateDetail = {
  candidate_id: ID,
  trip_id: 'trip-1',
  status: 'ACTIVE',
  place: {
    provider: 'KAKAO',
    provider_place_id: '123',
    name: '해운대 카페',
    address: '부산 해운대구 해운대동',
    road_address: '부산 해운대구 바다로 10',
    lat: 35.158,
    lng: 129.16,
    category_group_code: 'CE7',
    place_url: 'https://place.map.kakao.com/123',
  },
  categories: ['CAFE'],
  reason: '바다 보이는 루프탑',
  added_by: member,
  source_count: 1,
  votes: { want: 2, neutral: 1, hard: 0, voted: 3, not_voted: 1 },
  my_vote: null,
  confirmed_at: null,
  created_at: TIME,
  sources: [source],
  hard_reasons: [],
  hard_memos: [],
};
const routes = {
  _layout: () => <Stack />,
  'candidates/[candidateId]': CandidateDetailScreen,
  other: () => <Text>다른 화면</Text>,
};

async function openCandidate() {
  await renderRouter(routes, { initialUrl: `/candidates/${ID}` });
}

beforeAll(async () => {
  fakeFetch(BASE_URL, {
    'POST /v1/devices': [jsonResponse(201, { user_id: 'user-1', device_token: 'device-token-1' })],
  });
  await getDeviceToken();
  jest.restoreAllMocks();
});

afterEach(() => jest.restoreAllMocks());

it('장소와 출처를 보여 주고 안전한 웹 링크만 연다', async () => {
  fakeFetch(BASE_URL, {
    [GET]: [
      jsonResponse(200, {
        ...candidate,
        sources: [
          source,
          {
            ...source,
            share_id: 'share-2',
            source_url: 'javascript:alert(1)',
            meta_title: '위험 링크',
          },
          { ...source, share_id: 'share-3', source_url: null, meta_title: '링크 없는 공유' },
          {
            ...source,
            share_id: 'share-4',
            source_url: 'https:///invalid',
            meta_title: '잘못된 주소',
          },
        ],
      }),
    ],
  });
  const openURL = jest.spyOn(Linking, 'openURL').mockResolvedValue(undefined);
  await openCandidate();

  expect(await screen.findByText(candidate.place.name)).toBeOnTheScreen();
  expect(screen.getByText(candidate.place.road_address!)).toBeOnTheScreen();
  expect(screen.getByDisplayValue(candidate.reason!)).toBeOnTheScreen();
  expect(screen.getByRole('checkbox', { name: '카페·디저트' })).toBeChecked();
  expect(screen.getByText('링크 없는 공유')).toBeOnTheScreen();
  expect(screen.getAllByRole('link')).toHaveLength(1);
  await fireEvent.press(screen.getByRole('link', { name: '해운대 카페 후기' }));
  expect(openURL).toHaveBeenCalledTimes(1);
  expect(openURL).toHaveBeenCalledWith(URL);
});

it('범주만 고치면 reason을 생략하고 추천 이유를 비우면 null을 보낸다', async () => {
  const edited: CandidateDetail = { ...candidate, categories: ['CAFE', 'SHOP'] };
  const cleared = { ...edited, reason: null };
  const requests = fakeFetch(BASE_URL, {
    [GET]: [candidate, edited, cleared].map((detail) => jsonResponse(200, detail)),
    [PATCH]: [edited, cleared].map((detail) => jsonResponse(200, detail)),
  });
  await openCandidate();
  await fireEvent.press(await screen.findByRole('checkbox', { name: '쇼핑' }));
  await fireEvent.press(screen.getByRole('button', { name: '후보 정보 저장' }));
  await screen.findByRole('button', { name: '후보 정보 저장', disabled: true });
  expect(screen.getByDisplayValue(candidate.reason!)).toBeOnTheScreen();

  await fireEvent.changeText(screen.getByLabelText('추천 이유'), '\u0085　');
  await fireEvent.press(screen.getByRole('button', { name: '후보 정보 저장' }));
  await screen.findByRole('button', { name: '후보 정보 저장', disabled: true });
  expect(
    requests.filter(({ method }) => method === 'PATCH').map(({ body }) => JSON.parse(String(body))),
  ).toEqual([{ categories: ['CAFE', 'SHOP'] }, { reason: null }]);
});

it('범주 두 개 중 하나를 껐다 다시 켜면 대표 범주가 그대로이고 저장할 것이 없다', async () => {
  const requests = fakeFetch(BASE_URL, {
    [GET]: [jsonResponse(200, { ...candidate, categories: ['FOOD', 'CAFE'] })],
  });
  await openCandidate();
  expect(await screen.findByText('대표 범주: 맛집')).toBeOnTheScreen();

  await fireEvent.press(screen.getByRole('checkbox', { name: '맛집' }));
  expect(screen.getByText('대표 범주: 카페·디저트')).toBeOnTheScreen();
  await fireEvent.press(screen.getByRole('checkbox', { name: '맛집' }));
  expect(screen.getByText('대표 범주: 맛집')).toBeOnTheScreen();
  const save = screen.getByRole('button', { name: '후보 정보 저장' });
  expect(save).toBeDisabled();
  await fireEvent.press(save);
  expect(requestLines(requests)).toEqual([GET]);
});

it('범주 0개와 4개, 추천 이유 201 코드 포인트를 막고 공백을 뺀 200개는 저장한다', async () => {
  const reason = '🌊'.repeat(200);
  const edited = { ...candidate, categories: ['FOOD', 'SIGHT', 'CULTURE'], reason };
  const requests = fakeFetch(BASE_URL, {
    [GET]: [jsonResponse(200, candidate), jsonResponse(200, edited)],
    [PATCH]: [jsonResponse(200, edited)],
  });
  await openCandidate();
  await fireEvent.press(await screen.findByRole('checkbox', { name: '카페·디저트' }));
  expect(screen.getByRole('button', { name: '후보 정보 저장' })).toBeDisabled();
  for (const name of ['맛집', '관광·산책', '체험·문화', '쇼핑']) {
    await fireEvent.press(screen.getByRole('checkbox', { name }));
  }
  expect(screen.getByRole('button', { name: '후보 정보 저장' })).toBeDisabled();
  await fireEvent.press(screen.getByRole('checkbox', { name: '쇼핑' }));
  await fireEvent.changeText(screen.getByLabelText('추천 이유'), reason + '🌊');
  expect(screen.getByRole('button', { name: '후보 정보 저장' })).toBeDisabled();
  expect(requestLines(requests)).toEqual([GET]);
  await fireEvent.changeText(screen.getByLabelText('추천 이유'), `\u0085${reason}　`);
  await fireEvent.press(screen.getByRole('button', { name: '후보 정보 저장' }));
  expect(requests.find(({ method }) => method === 'PATCH')?.body).toBe(
    JSON.stringify({ categories: edited.categories, reason }),
  );
});

it('의사 집계, 사유별 인원과 작성자 없는 메모를 표시한다', async () => {
  fakeFetch(BASE_URL, {
    [GET]: [
      jsonResponse(200, {
        ...candidate,
        votes: { want: 2, neutral: 1, hard: 3, voted: 6, not_voted: 4 },
        hard_reasons: [
          { reason: 'DIET', count: 2 },
          { reason: 'BUDGET', count: 1 },
        ],
        hard_memos: [
          { reason: 'DIET', memo: '회는 못 먹어요', author: member },
          { reason: 'BUDGET', memo: '예산을 넘어요', author: { nickname: '다른 멤버' } },
        ],
      }),
    ],
  });
  await openCandidate();

  expect(await screen.findByText('가고 싶어요 2명')).toBeOnTheScreen();
  for (const text of [
    '상관없어요 1명',
    '어려워요 3명',
    '미투표 4명',
    '식단 2명',
    '예산 1명',
    '식단 · 회는 못 먹어요',
    '예산 · 예산을 넘어요',
  ]) {
    expect(screen.getByText(text)).toBeOnTheScreen();
  }
  expect(screen.queryByText(/서윤|다른 멤버/)).toBeNull();
});

it('세 의사 중 하나를 고르고 저장된 투표를 다시 바꿀 수 있다', async () => {
  const wanted: CandidateDetail = {
    ...candidate,
    my_vote: { choice: 'WANT', hard_reason: null, memo: null, updated_at: TIME },
    votes: { want: 3, neutral: 1, hard: 0, voted: 4, not_voted: 0 },
  };
  const neutral: CandidateDetail = {
    ...wanted,
    my_vote: { choice: 'NEUTRAL', hard_reason: null, memo: null, updated_at: TIME },
    votes: { want: 2, neutral: 2, hard: 0, voted: 4, not_voted: 0 },
  };
  const requests = fakeFetch(BASE_URL, {
    [GET]: [candidate, wanted, neutral].map((detail) => jsonResponse(200, detail)),
    [`PUT ${PATH}/vote`]: [wanted, neutral].map((detail) =>
      jsonResponse(200, {
        candidate_id: ID,
        votes: detail.votes,
        ...detail.my_vote,
      }),
    ),
  });
  await openCandidate();

  const hard = await screen.findByRole('radio', { name: '어려워요' });
  expect(hard).not.toBeChecked();
  await fireEvent.press(await screen.findByRole('radio', { name: '가고 싶어요' }));
  await fireEvent.press(screen.getByRole('button', { name: '의사 표시 저장' }));
  expect(await screen.findByText('가고 싶어요 3명')).toBeOnTheScreen();
  expect(screen.getByRole('radio', { name: '가고 싶어요' })).toBeChecked();

  await fireEvent.press(screen.getByRole('radio', { name: '상관없어요' }));
  expect(screen.getByRole('radio', { name: '가고 싶어요' })).not.toBeChecked();
  await fireEvent.press(screen.getByRole('button', { name: '의사 표시 저장' }));
  expect(await screen.findByText('상관없어요 2명')).toBeOnTheScreen();
  expect(screen.getByRole('radio', { name: '상관없어요' })).toBeChecked();
  expect(requests.filter(({ method }) => method === 'PUT').map(({ body }) => body)).toEqual([
    JSON.stringify({ choice: 'WANT' }),
    JSON.stringify({ choice: 'NEUTRAL' }),
  ]);
});

it('어려워요 사유와 공백을 뺀 메모를 저장하고 새 의사에서 사유와 메모를 지운다', async () => {
  const memo = '🌊'.repeat(100);
  const hard: CandidateDetail = {
    ...candidate,
    my_vote: { choice: 'HARD', hard_reason: 'SCHEDULE', memo, updated_at: TIME },
    votes: { ...candidate.votes, hard: 1, voted: 4, not_voted: 0 },
    hard_reasons: [{ reason: 'SCHEDULE', count: 1 }],
    hard_memos: [{ reason: 'SCHEDULE', memo }],
  };
  const want: CandidateDetail = {
    ...candidate,
    my_vote: { choice: 'WANT', hard_reason: null, memo: null, updated_at: TIME },
    votes: { ...candidate.votes, want: 3, voted: 4, not_voted: 0 },
  };
  const requests = fakeFetch(BASE_URL, {
    [GET]: [candidate, hard, want].map((detail) => jsonResponse(200, detail)),
    [`PUT ${PATH}/vote`]: [hard, want].map((detail) =>
      jsonResponse(200, {
        candidate_id: ID,
        votes: detail.votes,
        ...detail.my_vote,
      }),
    ),
  });
  await openCandidate();

  await fireEvent.press(await screen.findByRole('radio', { name: '어려워요' }));
  expect(screen.getByText('건강 정보 등 민감한 내용은 적지 마세요')).toBeOnTheScreen();
  await fireEvent.press(screen.getByRole('radio', { name: '일정·시간' }));
  await fireEvent.changeText(screen.getByLabelText('어려워요 메모'), memo + '🌊');
  expect(screen.getByRole('button', { name: '의사 표시 저장' })).toBeDisabled();
  expect(requestLines(requests)).toEqual([GET]);

  await fireEvent.changeText(screen.getByLabelText('어려워요 메모'), `\u0085${memo}　`);
  await fireEvent.press(screen.getByRole('button', { name: '의사 표시 저장' }));
  expect(await screen.findByText('일정·시간 1명')).toBeOnTheScreen();
  expect(screen.getByRole('radio', { name: '일정·시간' })).toBeChecked();
  expect(screen.getByDisplayValue(memo)).toBeOnTheScreen();

  await fireEvent.press(screen.getByRole('radio', { name: '가고 싶어요' }));
  expect(screen.queryByLabelText('어려워요 메모')).toBeNull();
  await fireEvent.press(screen.getByRole('button', { name: '의사 표시 저장' }));
  expect(await screen.findByText('가고 싶어요 3명')).toBeOnTheScreen();
  expect(requests.filter(({ method }) => method === 'PUT').map(({ body }) => body)).toEqual([
    JSON.stringify({ choice: 'HARD', hard_reason: 'SCHEDULE', memo }),
    JSON.stringify({ choice: 'WANT' }),
  ]);
});

it('어려워요에 사유가 없으면 저장을 막고 선택을 안내한다', async () => {
  const requests = fakeFetch(BASE_URL, { [GET]: [jsonResponse(200, candidate)] });
  await openCandidate();
  await fireEvent.press(await screen.findByRole('radio', { name: '어려워요' }));

  expect(screen.getByRole('alert')).toHaveTextContent('어려워요를 고르면 사유를 선택해야 해요.');
  const save = screen.getByRole('button', { name: '의사 표시 저장' });
  expect(save).toBeDisabled();
  await fireEvent.press(save);
  expect(requestLines(requests)).toEqual([GET]);
});

it('지금 의사와 같은 선택·사유·메모는 저장하지 않는다', async () => {
  const hard: CandidateDetail = {
    ...candidate,
    my_vote: { choice: 'HARD', hard_reason: 'BUDGET', memo: '비싸요', updated_at: TIME },
  };
  const requests = fakeFetch(BASE_URL, { [GET]: [jsonResponse(200, hard)] });
  await openCandidate();
  const save = await screen.findByRole('button', { name: '의사 표시 저장' });
  expect(save).toBeDisabled();

  await fireEvent.changeText(screen.getByLabelText('어려워요 메모'), '너무 비싸요');
  expect(save).toBeEnabled();
  await fireEvent.changeText(screen.getByLabelText('어려워요 메모'), ' 비싸요　');
  expect(save).toBeDisabled();
  await fireEvent.press(screen.getByRole('radio', { name: '식단' }));
  expect(save).toBeEnabled();
  await fireEvent.press(screen.getByRole('radio', { name: '예산' }));
  await fireEvent.press(screen.getByRole('radio', { name: '상관없어요' }));
  expect(save).toBeEnabled();
  await fireEvent.press(screen.getByRole('radio', { name: '어려워요' }));
  expect(save).toBeDisabled();
  await fireEvent.press(save);
  expect(requestLines(requests)).toEqual([GET]);
});

it('확정 후보에서는 의사 표시를 잠그고 범주와 추천 이유는 수정할 수 있다', async () => {
  const confirmed: CandidateDetail = { ...candidate, status: 'CONFIRMED', confirmed_at: TIME };
  const edited = { ...confirmed, reason: '테라스가 있어요' };
  const requests = fakeFetch(BASE_URL, {
    [GET]: [confirmed, edited].map((detail) => jsonResponse(200, detail)),
    [PATCH]: [jsonResponse(200, edited)],
  });
  await openCandidate();

  expect(await screen.findByText('확정된 후보는 의사를 바꿀 수 없어요.')).toBeOnTheScreen();
  expect(screen.getByRole('radio', { name: '어려워요' })).toBeDisabled();
  expect(screen.getByRole('button', { name: '의사 표시 저장' })).toBeDisabled();

  await fireEvent.changeText(screen.getByLabelText('추천 이유'), '테라스가 있어요');
  await fireEvent.press(screen.getByRole('button', { name: '후보 정보 저장' }));
  await screen.findByRole('button', { name: '후보 정보 저장', disabled: true });
  expect(requestLines(requests).filter((line) => !line.startsWith('GET '))).toEqual([PATCH]);
});

function lockedResponse() {
  return jsonResponse(409, {
    error: {
      code: 'CANDIDATE_LOCKED',
      message: '화면에 그대로 표시하면 안 되는 서버 오류 문구',
      field: null,
    },
  });
}

it('투표 도중 후보가 확정되면 409 안내를 표시하고 다시 저장하지 않는다', async () => {
  const requests = fakeFetch(BASE_URL, {
    [GET]: [jsonResponse(200, candidate)],
    [PUT]: [lockedResponse()],
  });
  await openCandidate();
  await fireEvent.press(await screen.findByRole('radio', { name: '가고 싶어요' }));
  await fireEvent.press(screen.getByRole('button', { name: '의사 표시 저장' }));

  expect(await screen.findByText('확정된 후보는 의사를 바꿀 수 없어요.')).toBeOnTheScreen();
  expect(screen.queryByText(/서버 오류 문구/)).toBeNull();
  const vote = screen.getByRole('radio', { name: '가고 싶어요' });
  expect(vote).toBeDisabled();
  expect(vote).not.toBeChecked();
  await fireEvent.press(screen.getByRole('button', { name: '의사 표시 저장' }));
  expect(requestLines(requests)).toEqual([GET, PUT]);
});

it('후보 수정이 진행 중일 때 포커스를 되찾아도 한 번만 저장하고 완료 후 최신 정보를 읽는다', async () => {
  const response = Promise.withResolvers<Response>();
  const edited = { ...candidate, reason: '바다가 가까워요' };
  const requests = fakeFetch(BASE_URL, {
    [GET]: [candidate, candidate, edited].map((detail) => jsonResponse(200, detail)),
    [PATCH]: [response.promise],
  });
  await openCandidate();
  await screen.findByText(candidate.place.name);
  await fireEvent.changeText(screen.getByLabelText('추천 이유'), edited.reason);
  await fireEvent.press(screen.getByRole('button', { name: '후보 정보 저장' }));
  await testRouter.push('/other');
  await testRouter.back(`/candidates/${ID}`);

  const saving = await screen.findByRole('button', { name: '후보 정보 저장 중' });
  expect(saving).toBeDisabled();
  expect(screen.getByRole('button', { name: '의사 표시 저장' })).toBeDisabled();
  await fireEvent.press(saving);
  expect(requestLines(requests)).toEqual([GET, PATCH, GET]);

  await act(() => response.resolve(jsonResponse(200, edited)));
  expect(await screen.findByDisplayValue(edited.reason)).toBeOnTheScreen();
  expect(requestLines(requests)).toEqual([GET, PATCH, GET, GET]);
});

it('의사 표시 저장 중 화면을 닫고 같은 후보를 다시 열어도 저장 잠금이 이어진다', async () => {
  const response = Promise.withResolvers<Response>();
  const voted: CandidateDetail = {
    ...candidate,
    my_vote: { choice: 'WANT', hard_reason: null, memo: null, updated_at: TIME },
    votes: { want: 3, neutral: 1, hard: 0, voted: 4, not_voted: 0 },
  };
  const requests = fakeFetch(BASE_URL, {
    [GET]: [candidate, candidate, voted].map((detail) => jsonResponse(200, detail)),
    [PUT]: [response.promise],
  });
  await renderRouter(routes, { initialUrl: '/other' });
  await testRouter.push(`/candidates/${ID}`);
  await fireEvent.press(await screen.findByRole('radio', { name: '가고 싶어요' }));
  await fireEvent.press(screen.getByRole('button', { name: '의사 표시 저장' }));
  await testRouter.back('/other');
  await testRouter.push(`/candidates/${ID}`);

  const saving = await screen.findByRole('button', { name: '의사 표시 저장 중' });
  expect(saving).toBeDisabled();
  await fireEvent.press(saving);
  expect(requestLines(requests)).toEqual([GET, PUT, GET]);

  await act(() =>
    response.resolve(
      jsonResponse(200, {
        candidate_id: ID,
        ...voted.my_vote,
        votes: voted.votes,
      }),
    ),
  );
  expect(await screen.findByText('가고 싶어요 3명')).toBeOnTheScreen();
  expect(screen.getByRole('radio', { name: '가고 싶어요' })).toBeChecked();
  expect(requestLines(requests)).toEqual([GET, PUT, GET, GET]);
});

it('포커스 복귀 후 먼저 시작한 조회의 늦은 응답을 무시한다', async () => {
  const stale = Promise.withResolvers<Response>();
  const latest = { ...candidate, reason: '서버에서 바뀐 추천 이유' };
  const requests = fakeFetch(BASE_URL, {
    [GET]: [stale.promise, jsonResponse(200, latest)],
  });
  await openCandidate();
  expect(screen.getByLabelText('후보 정보 불러오는 중')).toBeOnTheScreen();
  await testRouter.push('/other');
  await testRouter.back(`/candidates/${ID}`);

  expect(await screen.findByDisplayValue(latest.reason)).toBeOnTheScreen();
  await act(() => stale.resolve(jsonResponse(200, candidate)));
  expect(screen.getByDisplayValue(latest.reason)).toBeOnTheScreen();
  expect(requestLines(requests)).toEqual([GET, GET]);
});

const OTHER_ID = '00000000-0000-4000-8000-000000000002';
const otherCandidate: CandidateDetail = {
  ...candidate,
  candidate_id: OTHER_ID,
  place: { ...candidate.place, name: '광안리 카페' },
};

it('같은 경로에서 후보 ID가 바뀌면 이전 후보의 늦은 조회를 무시한다', async () => {
  const stale = Promise.withResolvers<Response>();
  fakeFetch(BASE_URL, {
    [GET]: [stale.promise],
    [`GET /v1/candidates/${OTHER_ID}`]: [jsonResponse(200, otherCandidate)],
  });
  await openCandidate();
  await testRouter.setParams({ candidateId: OTHER_ID });
  expect(await screen.findByText(otherCandidate.place.name)).toBeOnTheScreen();

  await act(() => stale.resolve(jsonResponse(200, candidate)));
  expect(screen.queryByText(candidate.place.name)).toBeNull();
  expect(screen.getByText(otherCandidate.place.name)).toBeOnTheScreen();
});

it('후보 ID를 바꾼 뒤 이전 투표 응답이 와도 새 후보의 의사 표시에는 영향이 없다', async () => {
  const response = Promise.withResolvers<Response>();
  const otherPut = `PUT /v1/candidates/${OTHER_ID}/vote`;
  const voted: CandidateDetail = {
    ...otherCandidate,
    my_vote: { choice: 'NEUTRAL', hard_reason: null, memo: null, updated_at: TIME },
    votes: { ...otherCandidate.votes, neutral: 2, voted: 4, not_voted: 0 },
  };
  const requests = fakeFetch(BASE_URL, {
    [GET]: [jsonResponse(200, candidate)],
    [PUT]: [response.promise],
    [`GET /v1/candidates/${OTHER_ID}`]: [otherCandidate, voted].map((detail) =>
      jsonResponse(200, detail),
    ),
    [otherPut]: [
      jsonResponse(200, { candidate_id: OTHER_ID, ...voted.my_vote, votes: voted.votes }),
    ],
  });
  await openCandidate();
  await fireEvent.press(await screen.findByRole('radio', { name: '가고 싶어요' }));
  await fireEvent.press(screen.getByRole('button', { name: '의사 표시 저장' }));
  await testRouter.setParams({ candidateId: OTHER_ID });
  await screen.findByText(otherCandidate.place.name);
  await fireEvent.press(screen.getByRole('radio', { name: '상관없어요' }));
  await fireEvent.press(screen.getByRole('button', { name: '의사 표시 저장' }));
  expect(await screen.findByText('상관없어요 2명')).toBeOnTheScreen();

  await act(() => response.resolve(lockedResponse()));
  expect(screen.getByRole('radio', { name: '상관없어요' })).toBeChecked();
  expect(screen.getByRole('radio', { name: '가고 싶어요' })).toBeEnabled();
  expect(screen.queryByRole('alert')).toBeNull();
  expect(requestLines(requests).filter((line) => line.startsWith('PUT '))).toEqual([PUT, otherPut]);
});

it('저장 완료 후 조회가 포커스 복귀 직후의 느린 조회보다 우선한다', async () => {
  const write = Promise.withResolvers<Response>();
  const stale = Promise.withResolvers<Response>();
  const edited = { ...candidate, categories: ['CAFE', 'SHOP'] };
  const requests = fakeFetch(BASE_URL, {
    [GET]: [jsonResponse(200, candidate), stale.promise, jsonResponse(200, edited)],
    [PATCH]: [write.promise],
  });
  await openCandidate();
  await fireEvent.press(await screen.findByRole('checkbox', { name: '쇼핑' }));
  await fireEvent.press(screen.getByRole('button', { name: '후보 정보 저장' }));
  await testRouter.push('/other');
  await testRouter.back(`/candidates/${ID}`);
  expect(screen.queryByLabelText('후보 정보 불러오는 중')).toBeNull();

  await act(() => write.resolve(jsonResponse(200, edited)));
  expect(await screen.findByRole('checkbox', { name: '쇼핑' })).toBeChecked();
  await act(() => stale.resolve(jsonResponse(200, candidate)));
  expect(screen.getByRole('checkbox', { name: '쇼핑' })).toBeChecked();
  expect(requestLines(requests)).toEqual([GET, PATCH, GET, GET]);
});

it('포커스를 되찾아 다시 읽어도 손댄 초안은 남기고 손대지 않은 값만 새로 반영한다', async () => {
  const latest = { ...candidate, reason: '다른 멤버가 고친 추천 이유' };
  const requests = fakeFetch(BASE_URL, {
    [GET]: [candidate, latest].map((detail) => jsonResponse(200, detail)),
  });
  await openCandidate();
  await fireEvent.press(await screen.findByRole('radio', { name: '어려워요' }));
  await fireEvent.press(screen.getByRole('radio', { name: '예산' }));
  await testRouter.push('/other');
  await testRouter.back(`/candidates/${ID}`);

  expect(await screen.findByDisplayValue(latest.reason)).toBeOnTheScreen();
  expect(requestLines(requests)).toEqual([GET, GET]);
  expect(screen.getByRole('radio', { name: '어려워요' })).toBeChecked();
  expect(screen.getByRole('radio', { name: '예산' })).toBeChecked();
  expect(screen.getByRole('button', { name: '후보 정보 저장' })).toBeDisabled();
});

it('포커스 복귀 조회가 실패해도 화면과 초안을 유지하고 안내한다', async () => {
  const requests = fakeFetch(BASE_URL, {
    [GET]: [jsonResponse(200, candidate), jsonResponse(500, {})],
  });
  await openCandidate();
  await fireEvent.press(await screen.findByRole('radio', { name: '상관없어요' }));
  await testRouter.push('/other');
  await testRouter.back(`/candidates/${ID}`);

  expect(await screen.findByRole('alert')).toBeOnTheScreen();
  expect(requestLines(requests)).toEqual([GET, GET]);
  expect(screen.getByText(candidate.place.name)).toBeOnTheScreen();
  expect(screen.getByRole('radio', { name: '상관없어요' })).toBeChecked();
  expect(screen.queryByRole('button', { name: '다시 시도' })).toBeNull();
});

it('어려워요 초안을 쓰는 중 후보 정보를 저장해도 어려워요 초안이 남는다', async () => {
  const edited = { ...candidate, reason: '노을이 예뻐요' };
  const requests = fakeFetch(BASE_URL, {
    [GET]: [candidate, edited].map((detail) => jsonResponse(200, detail)),
    [PATCH]: [jsonResponse(200, edited)],
  });
  await openCandidate();
  await fireEvent.press(await screen.findByRole('radio', { name: '어려워요' }));
  await fireEvent.press(screen.getByRole('radio', { name: '예산' }));
  await fireEvent.changeText(screen.getByLabelText('어려워요 메모'), '비싸요');
  await fireEvent.changeText(screen.getByLabelText('추천 이유'), edited.reason);
  await fireEvent.press(screen.getByRole('button', { name: '후보 정보 저장' }));

  await screen.findByRole('button', { name: '후보 정보 저장', disabled: true });
  expect(requestLines(requests)).toEqual([GET, PATCH, GET]);
  expect(screen.getByDisplayValue(edited.reason)).toBeOnTheScreen();
  expect(screen.getByRole('radio', { name: '어려워요' })).toBeChecked();
  expect(screen.getByRole('radio', { name: '예산' })).toBeChecked();
  expect(screen.getByDisplayValue('비싸요')).toBeOnTheScreen();
  expect(screen.getByRole('button', { name: '의사 표시 저장' })).toBeEnabled();
});

it('추천 이유 초안을 쓰는 중 의사 표시를 저장해도 추천 이유 초안이 남는다', async () => {
  const wanted: CandidateDetail = {
    ...candidate,
    my_vote: { choice: 'WANT', hard_reason: null, memo: null, updated_at: TIME },
    votes: { want: 3, neutral: 1, hard: 0, voted: 4, not_voted: 0 },
  };
  const requests = fakeFetch(BASE_URL, {
    [GET]: [candidate, wanted].map((detail) => jsonResponse(200, detail)),
    [PUT]: [jsonResponse(200, { candidate_id: ID, ...wanted.my_vote, votes: wanted.votes })],
  });
  await openCandidate();
  await fireEvent.changeText(await screen.findByLabelText('추천 이유'), '주차가 편해요');
  await fireEvent.press(screen.getByRole('radio', { name: '가고 싶어요' }));
  await fireEvent.press(screen.getByRole('button', { name: '의사 표시 저장' }));

  expect(await screen.findByText('가고 싶어요 3명')).toBeOnTheScreen();
  expect(requestLines(requests)).toEqual([GET, PUT, GET]);
  expect(screen.getByRole('radio', { name: '가고 싶어요' })).toBeChecked();
  expect(screen.getByDisplayValue('주차가 편해요')).toBeOnTheScreen();
  expect(screen.getByRole('button', { name: '후보 정보 저장' })).toBeEnabled();
});

function errorResponse(status: number, code: string) {
  return jsonResponse(status, { error: { code, message: '서버 오류 문구', field: null } });
}

const OFFLINE = '서버에 연결하지 못했어요. 인터넷 연결을 확인해 주세요.';
const NOT_A_MEMBER = '여행방 멤버만 볼 수 있어요. 방장에게 초대 링크를 요청해 주세요.';
const RETRY_LATER = '잠시 후 다시 시도해 주세요.';

/** 오프라인·403·500 실패 응답과 그때의 안내 문구. */
const writeFailures = [
  ['오프라인', () => new TypeError('Network request failed'), OFFLINE],
  ['403 NOT_A_MEMBER', () => errorResponse(403, 'NOT_A_MEMBER'), NOT_A_MEMBER],
  ['500 INTERNAL_ERROR', () => errorResponse(500, 'INTERNAL_ERROR'), RETRY_LATER],
] as const;

it.each([
  ...writeFailures,
  ['404 NOT_FOUND', () => errorResponse(404, 'NOT_FOUND'), '찾을 수 없어요.'],
] as const)(
  '처음 조회가 실패하면(%s) 안내와 다시 시도를 보여 주고 다시 시도로 복구한다',
  async (_name, failure, message) => {
    const requests = fakeFetch(BASE_URL, {
      [GET]: [failure(), jsonResponse(200, candidate)],
    });
    await openCandidate();

    expect(await screen.findByRole('alert')).toHaveTextContent(message);
    expect(screen.queryByText(candidate.place.name)).toBeNull();
    await fireEvent.press(screen.getByRole('button', { name: '다시 시도' }));

    expect(await screen.findByText(candidate.place.name)).toBeOnTheScreen();
    expect(screen.queryByText(message)).toBeNull();
    expect(screen.queryByRole('button', { name: '다시 시도' })).toBeNull();
    expect(requestLines(requests)).toEqual([GET, GET]);
  },
);

it.each(writeFailures)(
  '후보 정보 저장이 실패하면(%s) 잠금을 풀고 안내하며 범주·추천 이유 초안을 남겨 다시 저장할 수 있다',
  async (_name, failure, message) => {
    const edited: CandidateDetail = {
      ...candidate,
      categories: ['CAFE', 'SHOP'],
      reason: '노을이 예뻐요',
    };
    const requests = fakeFetch(BASE_URL, {
      [GET]: [candidate, edited].map((detail) => jsonResponse(200, detail)),
      [PATCH]: [failure(), jsonResponse(200, edited)],
    });
    await openCandidate();
    await fireEvent.press(await screen.findByRole('checkbox', { name: '쇼핑' }));
    await fireEvent.changeText(screen.getByLabelText('추천 이유'), edited.reason!);
    await fireEvent.press(screen.getByRole('button', { name: '후보 정보 저장' }));

    expect(await screen.findByText(message)).toBeOnTheScreen();
    expect(screen.getByRole('button', { name: '후보 정보 저장' })).toBeEnabled();
    expect(screen.getByRole('button', { name: '의사 표시 저장' })).toBeDisabled();
    expect(screen.getByRole('checkbox', { name: '쇼핑' })).toBeChecked();
    expect(screen.getByDisplayValue(edited.reason!)).toBeOnTheScreen();
    expect(requestLines(requests)).toEqual([GET, PATCH]);

    await fireEvent.press(screen.getByRole('button', { name: '후보 정보 저장' }));
    await screen.findByRole('button', { name: '후보 정보 저장', disabled: true });
    expect(screen.queryByText(message)).toBeNull();
    expect(screen.getByRole('checkbox', { name: '쇼핑' })).toBeChecked();
    expect(screen.getByDisplayValue(edited.reason!)).toBeOnTheScreen();
    expect(requestLines(requests)).toEqual([GET, PATCH, PATCH, GET]);
    const bodies = requests.filter(({ method }) => method === 'PATCH').map(({ body }) => body);
    expect(bodies).toEqual([
      JSON.stringify({ categories: ['CAFE', 'SHOP'], reason: edited.reason }),
      JSON.stringify({ categories: ['CAFE', 'SHOP'], reason: edited.reason }),
    ]);
  },
);

it.each(writeFailures)(
  '의사 표시 저장이 409 외로 실패하면(%s) 잠금을 풀고 안내하며 의사·사유·메모 초안을 남겨 다시 저장할 수 있다',
  async (_name, failure, message) => {
    const hard: CandidateDetail = {
      ...candidate,
      my_vote: { choice: 'HARD', hard_reason: 'BUDGET', memo: '비싸요', updated_at: TIME },
      votes: { ...candidate.votes, hard: 1, voted: 4, not_voted: 0 },
      hard_reasons: [{ reason: 'BUDGET', count: 1 }],
      hard_memos: [{ reason: 'BUDGET', memo: '비싸요' }],
    };
    const requests = fakeFetch(BASE_URL, {
      [GET]: [candidate, hard].map((detail) => jsonResponse(200, detail)),
      [PUT]: [
        failure(),
        jsonResponse(200, { candidate_id: ID, ...hard.my_vote, votes: hard.votes }),
      ],
    });
    await openCandidate();
    await fireEvent.press(await screen.findByRole('radio', { name: '어려워요' }));
    await fireEvent.press(screen.getByRole('radio', { name: '예산' }));
    await fireEvent.changeText(screen.getByLabelText('어려워요 메모'), '비싸요');
    await fireEvent.press(screen.getByRole('button', { name: '의사 표시 저장' }));

    expect(await screen.findByText(message)).toBeOnTheScreen();
    expect(screen.getByRole('button', { name: '의사 표시 저장' })).toBeEnabled();
    expect(screen.getByRole('radio', { name: '어려워요' })).toBeEnabled();
    expect(screen.getByRole('radio', { name: '어려워요' })).toBeChecked();
    expect(screen.getByRole('radio', { name: '예산' })).toBeChecked();
    expect(screen.getByDisplayValue('비싸요')).toBeOnTheScreen();
    expect(screen.queryByText('확정된 후보는 의사를 바꿀 수 없어요.')).toBeNull();
    expect(requestLines(requests)).toEqual([GET, PUT]);

    await fireEvent.press(screen.getByRole('button', { name: '의사 표시 저장' }));
    expect(await screen.findByText('예산 1명')).toBeOnTheScreen();
    expect(screen.queryByText(message)).toBeNull();
    expect(screen.getByRole('radio', { name: '예산' })).toBeChecked();
    expect(requestLines(requests)).toEqual([GET, PUT, PUT, GET]);
    const body = JSON.stringify({ choice: 'HARD', hard_reason: 'BUDGET', memo: '비싸요' });
    expect(requests.filter(({ method }) => method === 'PUT').map((r) => r.body)).toEqual([
      body,
      body,
    ]);
  },
);

it('출처 링크를 열지 못하면 안내한다', async () => {
  fakeFetch(BASE_URL, { [GET]: [jsonResponse(200, candidate)] });
  const openURL = jest.spyOn(Linking, 'openURL').mockRejectedValueOnce(new Error('no handler'));
  await openCandidate();
  await fireEvent.press(await screen.findByRole('link', { name: source.meta_title! }));

  expect(openURL).toHaveBeenCalledWith(URL);
  expect(await screen.findByRole('alert')).toHaveTextContent('출처 링크를 열지 못했어요.');
});

it('출처가 없으면 없다고 안내하고 링크를 그리지 않는다', async () => {
  fakeFetch(BASE_URL, { [GET]: [jsonResponse(200, { ...candidate, sources: [] })] });
  await openCandidate();

  expect(await screen.findByText('등록된 출처가 없어요.')).toBeOnTheScreen();
  expect(screen.queryByRole('link')).toBeNull();
});

it('저장이 409로 잠긴 뒤 먼저 시작한 포커스 복귀 조회가 늦게 와도 잠금과 안내를 지우지 않는다', async () => {
  const stale = Promise.withResolvers<Response>();
  const requests = fakeFetch(BASE_URL, {
    [GET]: [jsonResponse(200, candidate), stale.promise],
    [PUT]: [lockedResponse()],
  });
  await openCandidate();
  await fireEvent.press(await screen.findByRole('radio', { name: '가고 싶어요' }));
  await testRouter.push('/other');
  await testRouter.back(`/candidates/${ID}`);
  await fireEvent.press(screen.getByRole('button', { name: '의사 표시 저장' }));
  expect(await screen.findByText('확정된 후보는 의사를 바꿀 수 없어요.')).toBeOnTheScreen();

  await act(() => stale.resolve(jsonResponse(200, candidate)));
  expect(screen.getByText('확정된 후보는 의사를 바꿀 수 없어요.')).toBeOnTheScreen();
  expect(screen.getByRole('radio', { name: '가고 싶어요' })).toBeDisabled();
  expect(requestLines(requests)).toEqual([GET, GET, PUT]);
});

it.each([
  ['409 CANDIDATE_LOCKED', lockedResponse, '확정된 후보는 의사를 바꿀 수 없어요.'],
  ['500 INTERNAL_ERROR', () => errorResponse(500, 'INTERNAL_ERROR'), RETRY_LATER],
])(
  '저장 중 화면을 떠났다 돌아온 뒤 저장이 %s로 실패하면 늦게 온 복귀 조회가 안내를 지우지 않는다',
  async (_label, failure, message) => {
    const put = Promise.withResolvers<Response>();
    const back = Promise.withResolvers<Response>();
    const requests = fakeFetch(BASE_URL, {
      [GET]: [jsonResponse(200, candidate), back.promise],
      [PUT]: [put.promise],
    });
    await openCandidate();
    await fireEvent.press(await screen.findByRole('radio', { name: '가고 싶어요' }));
    await fireEvent.press(screen.getByRole('button', { name: '의사 표시 저장' }));
    await testRouter.push('/other');
    await testRouter.back(`/candidates/${ID}`);
    await act(() => put.resolve(failure()));
    expect(await screen.findByText(message)).toBeOnTheScreen();

    await act(() => back.resolve(jsonResponse(200, candidate)));
    expect(screen.getByText(message)).toBeOnTheScreen();
    expect(requestLines(requests)).toEqual([GET, PUT, GET]);
  },
);

/** 내용 없이 그려진 Text. 빈 줄이 여백으로 남는다. */
function emptyTexts(node: ReturnType<typeof screen.toJSON>): number {
  if (node === null) return 0;
  if (Array.isArray(node)) return node.reduce((sum, child) => sum + emptyTexts(child), 0);
  const children = (node.children ?? []).filter((child) => child !== '');
  const self = node.type === 'Text' && children.length === 0 ? 1 : 0;
  return (
    self +
    children.reduce((sum, child) => sum + (typeof child === 'string' ? 0 : emptyTexts(child)), 0)
  );
}

it('도로명 주소와 지번 주소가 모두 없으면 주소 줄을 그리지 않는다', async () => {
  fakeFetch(BASE_URL, {
    [GET]: [
      jsonResponse(200, {
        ...candidate,
        place: { ...candidate.place, address: null, road_address: null },
      }),
    ],
  });
  await openCandidate();

  expect(await screen.findByText(candidate.place.name)).toBeOnTheScreen();
  expect(emptyTexts(screen.toJSON())).toBe(0);
});

it('출처 제목이 한 글자여도 줄 전체를 누를 수 있고, 누르는 동안 흐려진다', async () => {
  fakeFetch(BASE_URL, {
    [GET]: [jsonResponse(200, { ...candidate, sources: [{ ...source, meta_title: 'A' }] })],
  });
  await openCandidate();

  const link = await screen.findByRole('link', { name: 'A' });
  expect(hasTouchArea(link)).toBe(true);
  expect(link).toHaveStyle({ alignSelf: 'stretch' });

  await pressIn(link);
  expect(link).toHaveStyle({ opacity: 0.7 });
});
