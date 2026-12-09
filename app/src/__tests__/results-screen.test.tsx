import { Stack, useLocalSearchParams } from 'expo-router';
import { act, fireEvent, renderRouter, screen, testRouter } from 'expo-router/testing-library';
import { Text } from 'react-native';

import {
  confirmCandidate,
  getCandidate,
  getDecisions,
  getResults,
  getTrip,
  unconfirmCandidate,
} from '@/api/endpoints';
import { ApiError } from '@/api/errors';
import type {
  CandidateDetail,
  CandidateSummary,
  DecisionGroup,
  ResultItem,
  Results,
  Trip,
} from '@/api/types';
import DecisionsScreen from '@/app/trips/[tripId]/decisions';
import ResultsScreen from '@/app/trips/[tripId]/results';
import { hasTouchArea } from '@/test-utils/touch-area';
import { colors, typography, voteColors } from '@/theme/tokens';

jest.mock('@/api/endpoints', () => ({
  confirmCandidate: jest.fn(),
  getCandidate: jest.fn(),
  getDecisions: jest.fn(),
  getResults: jest.fn(),
  getTrip: jest.fn(),
  unconfirmCandidate: jest.fn(),
}));

const trip: Trip = {
  trip_id: 'trip-1',
  name: '부산 여행',
  region_code: 'BUSAN',
  region_name: '부산',
  start_date: null,
  end_date: null,
  my_role: 'MEMBER',
  members: [],
  candidate_count: 3,
  confirmed_count: 0,
  unresolved_count: 0,
  created_at: '2026-12-01T10:00:00Z',
};

const cafe: ResultItem = {
  candidate_id: 'cafe',
  name: '○○커피 해운대점',
  categories: ['CAFE'],
  status: 'ACTIVE',
  want: 1,
  neutral: 0,
  hard: 0,
  voted: 1,
  not_voted: 3,
  hard_reasons: [],
};

const sashimi: ResultItem = {
  candidate_id: 'sashimi',
  name: '○○횟집',
  categories: ['FOOD'],
  status: 'ACTIVE',
  want: 2,
  neutral: 0,
  hard: 2,
  voted: 4,
  not_voted: 0,
  hard_reasons: [
    { reason: 'DIET', count: 1 },
    { reason: 'BUDGET', count: 1 },
  ],
};

const museum: ResultItem = {
  candidate_id: 'museum',
  name: '○○미술관',
  categories: ['CULTURE'],
  status: 'ACTIVE',
  want: 0,
  neutral: 1,
  hard: 0,
  voted: 1,
  not_voted: 3,
  hard_reasons: [],
};

const results: Results = {
  member_count: 4,
  agreeable: [cafe],
  needs_discussion: [sashimi],
  low_interest: [museum],
};

function detail(candidateId: string, memos: CandidateDetail['hard_memos']): CandidateDetail {
  return { candidate_id: candidateId, hard_memos: memos } as CandidateDetail;
}

function CandidateStub() {
  const { candidateId } = useLocalSearchParams<{ candidateId: string }>();
  return <Text>후보 {candidateId}</Text>;
}

const routes = {
  _layout: () => <Stack />,
  'trips/[tripId]/results': ResultsScreen,
  'trips/[tripId]/decisions': DecisionsScreen,
  'candidates/[candidateId]': CandidateStub,
  other: () => <Text>다른 화면</Text>,
};

beforeEach(() => {
  jest.resetAllMocks();
  jest.mocked(getTrip).mockResolvedValue(trip);
  jest.mocked(getResults).mockResolvedValue(results);
  jest.mocked(getDecisions).mockResolvedValue({ groups: [] });
  jest
    .mocked(getCandidate)
    .mockResolvedValue(detail('sashimi', [{ reason: 'DIET', memo: '회는 못 먹어요' }]));
});

it('합의 가능 → 조율 필요 → 관심 낮음 순서로 묶음을 보여 주고 관심 낮음은 접어 둔다', async () => {
  await renderRouter(routes, { initialUrl: '/trips/trip-1/results' });

  const headings = await screen.findAllByRole('header');
  expect(headings.map((heading) => heading.props.children)).toEqual([
    '합의 가능 1',
    '조율 필요 1',
    '관심 낮음 1',
  ]);
  expect(getResults).toHaveBeenCalledWith('trip-1');
  expect(screen.getByText('○○커피 해운대점')).toBeOnTheScreen();
  expect(screen.getByText('○○횟집')).toBeOnTheScreen();
  expect(screen.queryByText('○○미술관')).toBeNull();

  await fireEvent.press(screen.getByRole('button', { name: '관심 낮음 펼치기' }));
  expect(screen.getByText('○○미술관')).toBeOnTheScreen();
  await fireEvent.press(screen.getByRole('button', { name: '관심 낮음 접기' }));
  expect(screen.queryByText('○○미술관')).toBeNull();
});

it('합의 가능 묶음에만 확정 추천 표시를 둔다(설계서 10.3)', async () => {
  await renderRouter(routes, { initialUrl: '/trips/trip-1/results' });

  await screen.findByText('○○커피 해운대점');
  expect(screen.getAllByText('확정 추천')).toHaveLength(1);
});

it('모든 후보에 참여 현황과 미투표 인원을 보여 준다(TC-21)', async () => {
  await renderRouter(routes, { initialUrl: '/trips/trip-1/results' });
  await fireEvent.press(await screen.findByRole('button', { name: '관심 낮음 펼치기' }));

  expect(screen.getAllByText('의사 표시 1/4명 · 미투표 3명')).toHaveLength(2);
  expect(screen.getByText('의사 표시 4/4명 · 미투표 0명')).toBeOnTheScreen();
  expect(screen.getByText('가고 싶어요 1 · 상관없어요 0 · 어려워요 0')).toBeOnTheScreen();
});

it('0명이 아닌 의사 수만 그 의사의 색과 굵은 글자로 강조한다', async () => {
  await renderRouter(routes, { initialUrl: '/trips/trip-1/results' });
  await fireEvent.press(await screen.findByRole('button', { name: '관심 낮음 펼치기' }));
  const strong = typography.detailStrong;

  // 문장 전체는 보조 글자색이고, 0명이 아닌 의사만 스타일을 덮어쓴다.
  expect(screen.getByText('가고 싶어요 1 · 상관없어요 0 · 어려워요 0')).toHaveStyle({
    ...typography.detail,
    color: colors.textSecondary,
  });
  expect(screen.getByText('가고 싶어요 1')).toHaveStyle({ ...strong, color: voteColors.want.text });
  expect(screen.getByText('상관없어요 1')).toHaveStyle({
    ...strong,
    color: voteColors.neutral.text,
  });
  expect(screen.getByText('어려워요 2')).toHaveStyle({ ...strong, color: voteColors.hard.text });
  const zeros = [
    screen.getByText('가고 싶어요 0'),
    ...screen.getAllByText('상관없어요 0'),
    ...screen.getAllByText('어려워요 0'),
  ];
  for (const zero of zeros) expect(zero.props.style).toBeNull();
});

it('후보 이름이 한 글자여도 화면의 모든 링크는 누름 영역이 44pt 이상이다', async () => {
  jest.mocked(getResults).mockResolvedValue({ ...results, agreeable: [{ ...cafe, name: 'A' }] });
  await renderRouter(routes, { initialUrl: '/trips/trip-1/results' });

  await screen.findByRole('link', { name: 'A' });
  const links = screen.getAllByRole('link');
  expect(links).toHaveLength(3);
  for (const link of links) expect(hasTouchArea(link)).toBe(true);
});

it('조율 필요 후보에 어려워요 인원·사유와 작성자 없는 메모를 보여 준다(D16)', async () => {
  await renderRouter(routes, { initialUrl: '/trips/trip-1/results' });

  expect(await screen.findByText('어려워요 2명: 식단 1 · 예산 1')).toBeOnTheScreen();
  expect(screen.getByText('식단: 회는 못 먹어요')).toBeOnTheScreen();
  expect(getCandidate).toHaveBeenCalledTimes(1);
  expect(getCandidate).toHaveBeenCalledWith('sashimi');
});

it('메모를 불러오지 못해도 결과는 보여 준다', async () => {
  jest.mocked(getCandidate).mockRejectedValueOnce(new ApiError('NETWORK_ERROR', 'offline', null));
  await renderRouter(routes, { initialUrl: '/trips/trip-1/results' });

  expect(await screen.findByText('어려워요 2명: 식단 1 · 예산 1')).toBeOnTheScreen();
  expect(screen.getByText('메모를 불러오지 못했어요.')).toBeOnTheScreen();
});

it('후보를 누르면 S8로, 확정 목록 링크를 누르면 S10으로 간다', async () => {
  await renderRouter(routes, { initialUrl: '/trips/trip-1/results' });
  await fireEvent.press(await screen.findByText('○○횟집'));
  expect(screen).toHavePathname('/candidates/sashimi');

  await testRouter.back('/trips/trip-1/results');
  await fireEvent.press(await screen.findByRole('link', { name: '확정 목록 보기' }));
  expect(screen).toHavePathname('/trips/trip-1/decisions');
});

it('후보가 없으면 빈 안내를 보여 준다', async () => {
  jest.mocked(getResults).mockResolvedValueOnce({
    member_count: 2,
    agreeable: [],
    needs_discussion: [],
    low_interest: [],
  });
  await renderRouter(routes, { initialUrl: '/trips/trip-1/results' });

  expect(await screen.findByText('아직 후보가 없어요.')).toBeOnTheScreen();
});

it('조회 오류 후 다시 시도할 수 있다', async () => {
  jest.mocked(getResults).mockRejectedValueOnce(new ApiError('NOT_A_MEMBER', 'no', 403));
  await renderRouter(routes, { initialUrl: '/trips/trip-1/results' });

  expect(await screen.findByRole('alert')).toHaveTextContent(/여행방 멤버만 볼 수 있어요/);
  await fireEvent.press(screen.getByRole('button', { name: '다시 시도' }));
  expect(await screen.findByText('○○횟집')).toBeOnTheScreen();
});

it('포커스를 되찾으면 결과를 다시 불러온다', async () => {
  jest
    .mocked(getResults)
    .mockResolvedValueOnce(results)
    .mockResolvedValueOnce({ ...results, agreeable: [], low_interest: [cafe, museum] });
  await renderRouter(routes, { initialUrl: '/trips/trip-1/results' });
  expect(await screen.findByText('○○커피 해운대점')).toBeOnTheScreen();

  await testRouter.push('/other');
  await testRouter.back('/trips/trip-1/results');
  expect(await screen.findByText('관심 낮음 2')).toBeOnTheScreen();
  expect(getResults).toHaveBeenCalledTimes(2);
  expect(screen.queryByText('○○커피 해운대점')).toBeNull();
});

it('포커스를 잃은 동안 늦게 도착한 이전 조회가 복귀 후의 최신 결과를 덮어쓰지 않는다', async () => {
  const stale = Promise.withResolvers<Results>();
  const fresh = Promise.withResolvers<Results>();
  jest.mocked(getResults).mockReturnValueOnce(stale.promise).mockReturnValueOnce(fresh.promise);
  await renderRouter(routes, { initialUrl: '/trips/trip-1/results' });
  await testRouter.push('/other');
  await testRouter.back('/trips/trip-1/results');

  await act(() => fresh.resolve({ ...results, needs_discussion: [], low_interest: [] }));
  expect(await screen.findByText('○○커피 해운대점')).toBeOnTheScreen();
  await act(() => stale.resolve(results));
  expect(screen.queryByText('○○횟집')).toBeNull();
  expect(screen.getByText('조율 필요 0')).toBeOnTheScreen();
});

it('화면을 떠난 뒤 늦게 도착한 결과가 다른 여행방 화면을 바꾸지 않는다', async () => {
  const late = Promise.withResolvers<Results>();
  jest.mocked(getResults).mockReturnValueOnce(late.promise).mockResolvedValueOnce({
    member_count: 2,
    agreeable: [],
    needs_discussion: [],
    low_interest: [],
  });
  await renderRouter(routes, { initialUrl: '/other' });
  await testRouter.push('/trips/trip-1/results');
  await testRouter.back('/other');
  await testRouter.push('/trips/trip-2/results');
  await act(() => late.resolve(results));

  expect(screen).toHavePathname('/trips/trip-2/results');
  expect(await screen.findByText('아직 후보가 없어요.')).toBeOnTheScreen();
  expect(screen.queryByText('○○횟집')).toBeNull();
});

it('같은 라우트에서 tripId가 바뀌면 이전 여행방의 응답을 무시한다', async () => {
  const late = Promise.withResolvers<Results>();
  jest
    .mocked(getResults)
    .mockReturnValueOnce(late.promise)
    .mockResolvedValueOnce({ ...results, needs_discussion: [], low_interest: [] });
  await renderRouter(routes, { initialUrl: '/trips/trip-1/results' });
  await testRouter.setParams({ tripId: 'trip-2' });

  expect(await screen.findByText('○○커피 해운대점')).toBeOnTheScreen();
  await act(() => late.reject(new ApiError('NETWORK_ERROR', 'offline', null)));
  expect(screen).toHavePathname('/trips/trip-2/results');
  expect(screen.queryByRole('alert')).toBeNull();
  expect(screen.queryByText('○○횟집')).toBeNull();
});

describe('방장 확정', () => {
  const host: Trip = { ...trip, my_role: 'HOST' };
  const settled = { candidate_id: 'cafe' } as CandidateSummary;
  const allVoted: ResultItem = { ...cafe, want: 4, voted: 4, not_voted: 0 };

  beforeEach(() => {
    jest.mocked(getTrip).mockResolvedValue(host);
  });

  it('후보 상세 한 건이 지연되어도 묶음과 방장 버튼을 먼저 표시하고 메모는 도착 순서대로 표시한다', async () => {
    const slow = Promise.withResolvers<CandidateDetail>();
    jest.mocked(getResults).mockResolvedValue({
      ...results,
      agreeable: [{ ...allVoted, status: 'CONFIRMED' }],
      needs_discussion: [sashimi, museum],
      low_interest: [],
    });
    jest
      .mocked(getCandidate)
      .mockImplementation((id) =>
        id === 'sashimi'
          ? slow.promise
          : Promise.resolve(detail(id, [{ reason: 'BUDGET', memo: '입장료가 비싸요' }])),
      );
    await renderRouter(routes, { initialUrl: '/trips/trip-1/results' });

    expect(await screen.findByRole('header', { name: '조율 필요 2' })).toBeOnTheScreen();
    expect(screen.getByRole('button', { name: `${sashimi.name} 확정` })).toBeEnabled();
    expect(screen.getByRole('button', { name: `${cafe.name} 확정 취소` })).toBeEnabled();
    expect(await screen.findByText('예산: 입장료가 비싸요')).toBeOnTheScreen();
    expect(screen.queryByText('식단: 회는 못 먹어요')).toBeNull();

    await act(() => slow.resolve(detail('sashimi', [{ reason: 'DIET', memo: '회는 못 먹어요' }])));
    expect(screen.getByText('식단: 회는 못 먹어요')).toBeOnTheScreen();
    expect(screen.getByText('예산: 입장료가 비싸요')).toBeOnTheScreen();
  });

  it.each([
    [
      '포커스 이탈·복귀',
      async () => {
        await testRouter.push('/other');
        await testRouter.back('/trips/trip-1/results');
      },
    ],
    [
      '언마운트·재마운트',
      async () => {
        await testRouter.back('/other');
        await testRouter.push('/trips/trip-1/results');
      },
    ],
    [
      'tripId 변경',
      async () => {
        await testRouter.setParams({ tripId: 'trip-2' });
      },
    ],
    [
      '확정 후 재조회',
      async () => {
        await fireEvent.press(await screen.findByRole('button', { name: `${cafe.name} 확정` }));
      },
    ],
  ] as const)(
    '%s 후에 도착한 이전 메모가 최신 메모를 덮어쓰지 않는다',
    async (_scenario, reload) => {
      const stale = Promise.withResolvers<CandidateDetail>();
      jest.mocked(getResults).mockResolvedValue({ ...results, agreeable: [allVoted] });
      jest.mocked(getCandidate).mockReturnValueOnce(stale.promise);
      jest.mocked(confirmCandidate).mockResolvedValueOnce(settled);
      await renderRouter(routes, { initialUrl: '/other' });
      await testRouter.push('/trips/trip-1/results');
      expect(getCandidate).toHaveBeenCalledTimes(1);

      await reload();
      expect(await screen.findByText('식단: 회는 못 먹어요')).toBeOnTheScreen();
      expect(getCandidate).toHaveBeenCalledTimes(2);

      await act(() => stale.resolve(detail('sashimi', [{ reason: 'DIET', memo: '이전 메모' }])));
      expect(screen.queryByText('식단: 이전 메모')).toBeNull();
      expect(screen.getByText('식단: 회는 못 먹어요')).toBeOnTheScreen();
    },
  );

  it.each([
    { action: '확정', status: 'ACTIVE', request: confirmCandidate },
    { action: '확정 취소', status: 'CONFIRMED', request: unconfirmCandidate },
  ] as const)(
    'S10 최초 조회 후 S9의 $action 요청이 끝나면 확정 목록을 갱신한다',
    async ({ action, status, request }) => {
      const response = Promise.withResolvers<CandidateSummary>();
      const listed: DecisionGroup = {
        groups: [
          {
            category: 'CAFE',
            candidates: [
              {
                candidate_id: cafe.candidate_id,
                name: cafe.name,
                categories: cafe.categories,
                address: null,
                road_address: null,
                place_url: null,
                sources: [],
                confirmed_at: '2026-12-02T09:00:00Z',
              },
            ],
          },
        ],
      };
      const empty: DecisionGroup = { groups: [] };
      const emptyMessage = '아직 확정한 장소가 없어요.';
      const wasConfirmed = status === 'CONFIRMED';
      jest
        .mocked(getResults)
        .mockResolvedValue({ ...results, agreeable: [{ ...allVoted, status }] });
      jest.mocked(request).mockReturnValueOnce(response.promise);
      jest
        .mocked(getDecisions)
        .mockResolvedValueOnce(wasConfirmed ? listed : empty)
        .mockResolvedValueOnce(wasConfirmed ? empty : listed);

      await renderRouter(routes, { initialUrl: '/trips/trip-1/results' });
      await fireEvent.press(await screen.findByRole('button', { name: `${cafe.name} ${action}` }));
      expect(request).toHaveBeenCalledWith(cafe.candidate_id);
      await fireEvent.press(screen.getByRole('link', { name: '확정 목록 보기' }));
      expect(screen).toHavePathname('/trips/trip-1/decisions');
      expect(await screen.findByText(wasConfirmed ? cafe.name : emptyMessage)).toBeOnTheScreen();
      expect(getDecisions).toHaveBeenCalledTimes(1);

      await act(() => response.resolve(settled));
      expect(await screen.findByText(wasConfirmed ? emptyMessage : cafe.name)).toBeOnTheScreen();
      expect(screen.queryByText(wasConfirmed ? cafe.name : emptyMessage)).toBeNull();
      expect(getDecisions).toHaveBeenCalledTimes(2);
      expect(getDecisions).toHaveBeenLastCalledWith('trip-1');
    },
  );

  it('일행에게는 확정·확정 취소 버튼을 숨긴다', async () => {
    jest.mocked(getTrip).mockResolvedValue(trip);
    jest
      .mocked(getResults)
      .mockResolvedValue({ ...results, agreeable: [{ ...cafe, status: 'CONFIRMED' }] });
    await renderRouter(routes, { initialUrl: '/trips/trip-1/results' });

    expect(await screen.findByText('○○횟집')).toBeOnTheScreen();
    expect(screen.queryByRole('button', { name: /확정/ })).toBeNull();
  });

  it('어려워요와 미투표자가 없는 후보는 바로 확정하고 결과를 다시 불러온다', async () => {
    jest
      .mocked(getResults)
      .mockResolvedValueOnce({ ...results, agreeable: [allVoted] })
      .mockResolvedValueOnce({ ...results, agreeable: [{ ...allVoted, status: 'CONFIRMED' }] });
    jest.mocked(confirmCandidate).mockResolvedValueOnce(settled);
    await renderRouter(routes, { initialUrl: '/trips/trip-1/results' });
    await fireEvent.press(await screen.findByRole('button', { name: '○○커피 해운대점 확정' }));

    expect(confirmCandidate).toHaveBeenCalledWith('cafe');
    expect(
      await screen.findByRole('button', { name: '○○커피 해운대점 확정 취소' }),
    ).toBeOnTheScreen();
    expect(screen.getByText(/확정됨/)).toBeOnTheScreen();
    expect(getResults).toHaveBeenCalledTimes(2);
  });

  it('미투표자가 있는 합의 가능 후보는 확인 대화상자에서 확인해야 확정한다(TC-21)', async () => {
    jest.mocked(confirmCandidate).mockResolvedValueOnce(settled);
    await renderRouter(routes, { initialUrl: '/trips/trip-1/results' });
    await fireEvent.press(await screen.findByRole('button', { name: '○○커피 해운대점 확정' }));

    expect(screen.getByText('아직 의사를 표시하지 않은 사람이 3명 있어요.')).toBeOnTheScreen();
    expect(confirmCandidate).not.toHaveBeenCalled();
    await fireEvent.press(screen.getByRole('button', { name: '취소' }));
    expect(screen.queryByText('아직 의사를 표시하지 않은 사람이 3명 있어요.')).toBeNull();
    expect(confirmCandidate).not.toHaveBeenCalled();

    await fireEvent.press(screen.getByRole('button', { name: '○○커피 해운대점 확정' }));
    await fireEvent.press(screen.getByRole('button', { name: '그래도 확정' }));
    expect(confirmCandidate).toHaveBeenCalledWith('cafe');
    expect(confirmCandidate).toHaveBeenCalledTimes(1);
  });

  it('조율 필요 후보를 확정하면 어려워요 사유를 다시 보여 주고 확인을 받는다', async () => {
    jest.mocked(confirmCandidate).mockResolvedValueOnce(settled);
    await renderRouter(routes, { initialUrl: '/trips/trip-1/results' });
    await fireEvent.press(await screen.findByRole('button', { name: '○○횟집 확정' }));

    expect(screen.getByText('이 후보를 확정할까요?')).toBeOnTheScreen();
    expect(screen.getAllByText('어려워요 2명: 식단 1 · 예산 1')).toHaveLength(2);
    expect(screen.queryByText(/아직 의사를 표시하지 않은 사람이/)).toBeNull();
    await fireEvent.press(screen.getByRole('button', { name: '그래도 확정' }));
    expect(confirmCandidate).toHaveBeenCalledWith('sashimi');
  });

  it('확정된 후보는 확정 취소를 확인 없이 보낸다', async () => {
    jest
      .mocked(getResults)
      .mockResolvedValueOnce({ ...results, agreeable: [{ ...cafe, status: 'CONFIRMED' }] })
      .mockResolvedValueOnce(results);
    jest.mocked(unconfirmCandidate).mockResolvedValueOnce(settled);
    await renderRouter(routes, { initialUrl: '/trips/trip-1/results' });
    await fireEvent.press(await screen.findByRole('button', { name: '○○커피 해운대점 확정 취소' }));

    expect(unconfirmCandidate).toHaveBeenCalledWith('cafe');
    expect(await screen.findByRole('button', { name: '○○커피 해운대점 확정' })).toBeOnTheScreen();
    expect(confirmCandidate).not.toHaveBeenCalled();
  });

  it.each([
    ['403 NOT_A_MEMBER', new ApiError('NOT_A_MEMBER', 'no', 403), /여행방 멤버만 볼 수 있어요/],
    ['403 HOST_ONLY', new ApiError('HOST_ONLY', 'no', 403), /방장만 할 수 있어요/],
    ['404 NOT_FOUND', new ApiError('NOT_FOUND', 'no', 404), /찾을 수 없어요/],
    ['409 INVALID_STATE', new ApiError('INVALID_STATE', 'no', 409), /이미 처리된 항목이에요/],
  ])('확정에 실패하면 오류를 안내하고 결과를 다시 불러온다(%s)', async (_code, error, message) => {
    jest.mocked(getResults).mockResolvedValue({ ...results, agreeable: [allVoted] });
    jest.mocked(confirmCandidate).mockRejectedValueOnce(error);
    await renderRouter(routes, { initialUrl: '/trips/trip-1/results' });
    await fireEvent.press(await screen.findByRole('button', { name: '○○커피 해운대점 확정' }));

    expect(await screen.findByRole('alert')).toHaveTextContent(message);
    expect(getResults).toHaveBeenCalledTimes(2);
    expect(screen.getByRole('button', { name: '○○커피 해운대점 확정' })).toBeEnabled();
  });

  it.each([
    ['403 HOST_ONLY', new ApiError('HOST_ONLY', 'no', 403), '방장만 할 수 있어요.'],
    ['409 INVALID_STATE', new ApiError('INVALID_STATE', 'no', 409), '이미 처리된 항목이에요.'],
  ])(
    '확정 취소에 실패하면 오류를 안내하고 결과를 다시 불러온다(%s)',
    async (_code, error, message) => {
      jest
        .mocked(getResults)
        .mockResolvedValue({ ...results, agreeable: [{ ...allVoted, status: 'CONFIRMED' }] });
      jest.mocked(unconfirmCandidate).mockRejectedValueOnce(error);
      await renderRouter(routes, { initialUrl: '/trips/trip-1/results' });
      await fireEvent.press(await screen.findByRole('button', { name: `${cafe.name} 확정 취소` }));

      expect(await screen.findByRole('alert')).toHaveTextContent(message);
      expect(getResults).toHaveBeenCalledTimes(2);
      expect(await screen.findByRole('button', { name: `${cafe.name} 확정 취소` })).toBeEnabled();
      expect(screen.getAllByRole('alert')).toHaveLength(1);
    },
  );

  it.each([
    { action: '확정', status: 'ACTIVE', request: confirmCandidate },
    { action: '확정 취소', status: 'CONFIRMED', request: unconfirmCandidate },
  ] as const)(
    '오프라인으로 $action에 실패하면 목록을 그대로 두고 오류를 한 번만 안내한다',
    async ({ action, status, request }) => {
      const offline = new ApiError('NETWORK_ERROR', 'offline', null);
      jest
        .mocked(getResults)
        .mockResolvedValueOnce({ ...results, agreeable: [{ ...allVoted, status }] })
        .mockRejectedValueOnce(offline);
      jest.mocked(request).mockRejectedValueOnce(offline);
      await renderRouter(routes, { initialUrl: '/trips/trip-1/results' });
      await fireEvent.press(await screen.findByRole('button', { name: `${cafe.name} ${action}` }));

      expect(await screen.findByRole('alert')).toHaveTextContent(/서버에 연결하지 못했어요/);
      expect(screen.getAllByRole('alert')).toHaveLength(1);
      expect(screen.getByRole('button', { name: `${cafe.name} ${action}` })).toBeEnabled();
      expect(screen.getByText('○○횟집')).toBeOnTheScreen();
      expect(screen.queryByLabelText('결과 불러오는 중')).toBeNull();
      expect(getResults).toHaveBeenCalledTimes(1);
    },
  );

  it('확정 실패 뒤 재조회도 실패하면 오류를 한 번만 안내하고 다시 시도로 복구하면 오류가 남지 않는다', async () => {
    jest
      .mocked(getResults)
      .mockResolvedValueOnce({ ...results, agreeable: [allVoted] })
      .mockRejectedValueOnce(new ApiError('NETWORK_ERROR', 'offline', null))
      .mockResolvedValueOnce({ ...results, agreeable: [allVoted] });
    jest.mocked(confirmCandidate).mockRejectedValueOnce(new ApiError('HOST_ONLY', 'no', 403));
    await renderRouter(routes, { initialUrl: '/trips/trip-1/results' });
    await fireEvent.press(await screen.findByRole('button', { name: `${cafe.name} 확정` }));

    expect(await screen.findByRole('button', { name: '다시 시도' })).toBeOnTheScreen();
    expect(screen.getAllByRole('alert')).toHaveLength(1);
    expect(screen.getByRole('alert')).toHaveTextContent(/서버에 연결하지 못했어요/);

    await fireEvent.press(screen.getByRole('button', { name: '다시 시도' }));
    expect(await screen.findByRole('button', { name: `${cafe.name} 확정` })).toBeEnabled();
    expect(screen.queryByRole('alert')).toBeNull();
    expect(getResults).toHaveBeenCalledTimes(3);
  });

  it('요청 중에 포커스를 잃었다 돌아와도 같은 후보를 다시 보내지 않고 완료 뒤 최신 결과를 보여 준다', async () => {
    const response = Promise.withResolvers<CandidateSummary>();
    jest.mocked(confirmCandidate).mockReturnValueOnce(response.promise);
    jest
      .mocked(getResults)
      .mockResolvedValueOnce({ ...results, agreeable: [allVoted] })
      .mockResolvedValueOnce({ ...results, agreeable: [allVoted] })
      .mockResolvedValueOnce({ ...results, agreeable: [{ ...allVoted, status: 'CONFIRMED' }] });
    await renderRouter(routes, { initialUrl: '/trips/trip-1/results' });
    await fireEvent.press(await screen.findByRole('button', { name: '○○커피 해운대점 확정' }));
    await testRouter.push('/other');
    await testRouter.back('/trips/trip-1/results');

    const button = await screen.findByRole('button', { name: '○○커피 해운대점 확정' });
    expect(getResults).toHaveBeenCalledTimes(2);
    expect(button).toBeDisabled();
    await fireEvent.press(button);
    expect(confirmCandidate).toHaveBeenCalledTimes(1);

    await act(() => response.resolve(settled));
    expect(await screen.findByRole('button', { name: '○○커피 해운대점 확정 취소' })).toBeEnabled();
    expect(getResults).toHaveBeenCalledTimes(3);
  });

  it('화면을 닫았다 다시 열어도 진행 중인 요청이 끝날 때까지 같은 후보를 잠근다', async () => {
    const response = Promise.withResolvers<CandidateSummary>();
    jest.mocked(unconfirmCandidate).mockReturnValueOnce(response.promise);
    jest
      .mocked(getResults)
      .mockResolvedValueOnce({ ...results, agreeable: [{ ...cafe, status: 'CONFIRMED' }] })
      .mockResolvedValueOnce({ ...results, agreeable: [{ ...cafe, status: 'CONFIRMED' }] })
      .mockResolvedValueOnce(results);
    await renderRouter(routes, { initialUrl: '/other' });
    await testRouter.push('/trips/trip-1/results');
    await fireEvent.press(await screen.findByRole('button', { name: '○○커피 해운대점 확정 취소' }));
    await testRouter.back('/other');
    await testRouter.push('/trips/trip-1/results');

    const button = await screen.findByRole('button', { name: '○○커피 해운대점 확정 취소' });
    expect(button).toBeDisabled();
    await fireEvent.press(button);
    expect(unconfirmCandidate).toHaveBeenCalledTimes(1);

    await act(() => response.resolve(settled));
    expect(await screen.findByRole('button', { name: '○○커피 해운대점 확정' })).toBeEnabled();
    expect(getResults).toHaveBeenCalledTimes(3);
  });

  it('포커스를 잃은 뒤 도착한 확정 실패는 돌아온 화면에 오류를 남기지 않는다', async () => {
    const response = Promise.withResolvers<CandidateSummary>();
    jest.mocked(getResults).mockResolvedValue({ ...results, agreeable: [allVoted] });
    jest.mocked(confirmCandidate).mockReturnValueOnce(response.promise);
    await renderRouter(routes, { initialUrl: '/trips/trip-1/results' });
    await fireEvent.press(await screen.findByRole('button', { name: '○○커피 해운대점 확정' }));
    await testRouter.push('/other');

    await act(() => response.reject(new ApiError('HOST_ONLY', 'no', 403)));
    expect(getResults).toHaveBeenCalledTimes(1);
    await testRouter.back('/trips/trip-1/results');
    expect(await screen.findByRole('button', { name: '○○커피 해운대점 확정' })).toBeEnabled();
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('확정 요청 중 S9를 닫았다 다시 열면 요청 실패 뒤 잠금이 풀리고 오류가 표시된다', async () => {
    const response = Promise.withResolvers<CandidateSummary>();
    jest.mocked(getResults).mockResolvedValue({ ...results, agreeable: [allVoted] });
    jest.mocked(confirmCandidate).mockReturnValueOnce(response.promise);
    await renderRouter(routes, { initialUrl: '/other' });
    await testRouter.push('/trips/trip-1/results');
    await fireEvent.press(await screen.findByRole('button', { name: `${cafe.name} 확정` }));
    await testRouter.back('/other');
    await testRouter.push('/trips/trip-1/results');

    expect(await screen.findByRole('button', { name: `${cafe.name} 확정` })).toBeDisabled();
    await act(() => response.reject(new ApiError('HOST_ONLY', 'no', 403)));

    expect(await screen.findByRole('button', { name: `${cafe.name} 확정` })).toBeEnabled();
    expect(screen.getByRole('alert')).toHaveTextContent('방장만 할 수 있어요.');
    expect(getResults).toHaveBeenCalledTimes(3);
  });
});
