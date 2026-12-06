import { Stack, useLocalSearchParams } from 'expo-router';
import { act, fireEvent, renderRouter, screen, testRouter } from 'expo-router/testing-library';
import { Text } from 'react-native';

import { getCandidate, getResults, getTrip } from '@/api/endpoints';
import { ApiError } from '@/api/errors';
import type { CandidateDetail, ResultItem, Results, Trip } from '@/api/types';
import ResultsScreen from '@/app/trips/[tripId]/results';

jest.mock('@/api/endpoints', () => ({
  confirmCandidate: jest.fn(),
  getCandidate: jest.fn(),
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
  'trips/[tripId]/decisions': () => <Text>확정 목록 화면</Text>,
  'candidates/[candidateId]': CandidateStub,
  other: () => <Text>다른 화면</Text>,
};

beforeEach(() => {
  jest.resetAllMocks();
  jest.mocked(getTrip).mockResolvedValue(trip);
  jest.mocked(getResults).mockResolvedValue(results);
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

it('모든 후보에 참여 현황과 미투표 인원을 보여 준다(TC-21)', async () => {
  await renderRouter(routes, { initialUrl: '/trips/trip-1/results' });
  await fireEvent.press(await screen.findByRole('button', { name: '관심 낮음 펼치기' }));

  expect(screen.getAllByText('의사 표시 1/4명 · 미투표 3명')).toHaveLength(2);
  expect(screen.getByText('의사 표시 4/4명 · 미투표 0명')).toBeOnTheScreen();
  expect(screen.getByText('가고 싶어요 1 · 상관없어요 0 · 어려워요 0')).toBeOnTheScreen();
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
