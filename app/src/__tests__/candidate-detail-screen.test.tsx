import { Stack } from 'expo-router';
import { fireEvent, renderRouter, screen } from 'expo-router/testing-library';
import { Linking, Text } from 'react-native';

import type { CandidateDetail, CandidateSource } from '@/api/types';
import CandidateDetailScreen from '@/app/candidates/[candidateId]';
import { getDeviceToken } from '@/auth/device-token';
import { fakeFetch, jsonResponse, requestLines } from '@/test-utils/fake-fetch';

jest.mock('expo-secure-store', () => jest.requireActual('@/test-utils/fake-secure-store'));

const BASE_URL = 'https://api.test';
process.env.EXPO_PUBLIC_API_BASE_URL = BASE_URL;

const ID = '00000000-0000-4000-8000-000000000001';
const PATH = `/v1/candidates/${ID}`;
const GET = `GET ${PATH}`;
const PATCH = `PATCH ${PATH}`;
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
