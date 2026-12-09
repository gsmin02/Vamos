import { Stack, useLocalSearchParams } from 'expo-router';
import { act, fireEvent, renderRouter, screen, testRouter } from 'expo-router/testing-library';
import { Linking, Text } from 'react-native';

import { confirmCandidate, getDecisions } from '@/api/endpoints';
import { ApiError } from '@/api/errors';
import type { CandidateSummary, DecidedCandidate, DecisionGroup } from '@/api/types';
import DecisionsScreen from '@/app/trips/[tripId]/decisions';
import { sendDecision } from '@/results/decision-requests';
import { pressIn } from '@/test-utils/press-in';
import { hasTouchArea } from '@/test-utils/touch-area';

jest.mock('@/api/endpoints', () => ({
  confirmCandidate: jest.fn(),
  getDecisions: jest.fn(),
  unconfirmCandidate: jest.fn(),
}));

const cafe: DecidedCandidate = {
  candidate_id: 'cafe',
  name: '○○커피 해운대점',
  categories: ['CAFE', 'SHOP'],
  address: '부산 해운대구 ○○동 00-0',
  road_address: '부산 해운대구 ○○로 00',
  place_url: 'https://place.map.kakao.com/12345678',
  sources: [
    { source_type: 'INSTAGRAM', source_url: 'https://www.instagram.com/p/XXXXXXXX/' },
    { source_type: 'SCREENSHOT', source_url: null },
  ],
  confirmed_at: '2026-12-02T09:00:00Z',
};

const sashimi: DecidedCandidate = {
  candidate_id: 'sashimi',
  name: '○○횟집',
  categories: ['FOOD'],
  address: '부산 수영구 ○○동 00-0',
  road_address: null,
  place_url: null,
  sources: [{ source_type: 'NAVER_BLOG', source_url: 'javascript:alert(1)' }],
  confirmed_at: '2026-12-02T10:00:00Z',
};

const decisions: DecisionGroup = {
  groups: [
    { category: 'CAFE', candidates: [cafe] },
    { category: 'FOOD', candidates: [sashimi] },
  ],
};

function CandidateStub() {
  const { candidateId } = useLocalSearchParams<{ candidateId: string }>();
  return <Text>후보 {candidateId}</Text>;
}

const routes = {
  _layout: () => <Stack />,
  'trips/[tripId]/decisions': DecisionsScreen,
  'trips/[tripId]/results': () => <Text>결과 화면</Text>,
  'candidates/[candidateId]': CandidateStub,
  other: () => <Text>다른 화면</Text>,
};

let openURL: jest.SpiedFunction<typeof Linking.openURL>;

beforeEach(() => {
  jest.resetAllMocks();
  jest.mocked(getDecisions).mockResolvedValue(decisions);
  openURL = jest.spyOn(Linking, 'openURL').mockResolvedValue(undefined);
});

it('확정 후보를 범주 순서와 한국어 이름으로 묶어 보여 준다', async () => {
  await renderRouter(routes, { initialUrl: '/trips/trip-1/decisions' });

  const headings = await screen.findAllByRole('header');
  expect(headings).toHaveLength(2);
  expect(headings[0]).toHaveTextContent('맛집');
  expect(headings[1]).toHaveTextContent('카페·디저트');
  expect(getDecisions).toHaveBeenCalledWith('trip-1');
  expect(screen.getByText('부산 해운대구 ○○로 00')).toBeOnTheScreen();
  expect(screen.getByText('부산 수영구 ○○동 00-0')).toBeOnTheScreen();
});

it('원문 링크와 지도 링크를 열고 안전하지 않은 링크는 보여 주지 않는다', async () => {
  await renderRouter(routes, { initialUrl: '/trips/trip-1/decisions' });
  await fireEvent.press(await screen.findByRole('link', { name: '인스타그램 원문 열기' }));
  expect(openURL).toHaveBeenCalledWith('https://www.instagram.com/p/XXXXXXXX/');

  await fireEvent.press(screen.getByRole('link', { name: '카카오맵에서 보기' }));
  expect(openURL).toHaveBeenLastCalledWith('https://place.map.kakao.com/12345678');
  expect(screen.queryByRole('link', { name: /네이버 블로그/ })).toBeNull();
  expect(screen.queryByRole('link', { name: /스크린샷/ })).toBeNull();
  expect(openURL).toHaveBeenCalledTimes(2);
});

it('링크를 열지 못하면 안내한다', async () => {
  openURL.mockRejectedValueOnce(new Error('no handler'));
  await renderRouter(routes, { initialUrl: '/trips/trip-1/decisions' });
  await fireEvent.press(await screen.findByRole('link', { name: '인스타그램 원문 열기' }));

  expect(await screen.findByRole('alert')).toHaveTextContent('링크를 열지 못했어요.');
});

it('후보를 누르면 S8로 간다', async () => {
  await renderRouter(routes, { initialUrl: '/trips/trip-1/decisions' });
  await fireEvent.press(await screen.findByText('○○횟집'));

  expect(screen).toHavePathname('/candidates/sashimi');
});

it('확정한 후보가 없으면 빈 안내와 결과 화면 링크를 보여 준다', async () => {
  jest.mocked(getDecisions).mockResolvedValueOnce({ groups: [] });
  await renderRouter(routes, { initialUrl: '/trips/trip-1/decisions' });

  expect(await screen.findByText('아직 확정한 장소가 없어요.')).toBeOnTheScreen();
  await fireEvent.press(screen.getByRole('link', { name: '결과 보기' }));
  expect(screen).toHavePathname('/trips/trip-1/results');
});

it('조회 오류 후 다시 시도할 수 있다', async () => {
  jest.mocked(getDecisions).mockRejectedValueOnce(new ApiError('NETWORK_ERROR', 'offline', null));
  await renderRouter(routes, { initialUrl: '/trips/trip-1/decisions' });

  expect(await screen.findByRole('alert')).toHaveTextContent(/서버에 연결하지 못했어요/);
  await fireEvent.press(screen.getByRole('button', { name: '다시 시도' }));
  expect(await screen.findByText('○○횟집')).toBeOnTheScreen();
});

it('포커스를 되찾으면 확정 목록을 다시 불러온다', async () => {
  jest
    .mocked(getDecisions)
    .mockResolvedValueOnce(decisions)
    .mockResolvedValueOnce({ groups: [{ category: 'CAFE', candidates: [cafe] }] });
  await renderRouter(routes, { initialUrl: '/trips/trip-1/decisions' });
  expect(await screen.findByText('○○횟집')).toBeOnTheScreen();

  await testRouter.push('/other');
  await testRouter.back('/trips/trip-1/decisions');
  expect(await screen.findByText('○○커피 해운대점')).toBeOnTheScreen();
  expect(screen.queryByText('○○횟집')).toBeNull();
  expect(getDecisions).toHaveBeenCalledTimes(2);
});

it('포커스를 잃은 동안 늦게 도착한 이전 조회가 복귀 후의 최신 목록을 덮어쓰지 않는다', async () => {
  const stale = Promise.withResolvers<DecisionGroup>();
  jest
    .mocked(getDecisions)
    .mockReturnValueOnce(stale.promise)
    .mockResolvedValueOnce({ groups: [] });
  await renderRouter(routes, { initialUrl: '/trips/trip-1/decisions' });
  await testRouter.push('/other');
  await testRouter.back('/trips/trip-1/decisions');

  expect(await screen.findByText('아직 확정한 장소가 없어요.')).toBeOnTheScreen();
  await act(() => stale.resolve(decisions));
  expect(screen.queryByText('○○횟집')).toBeNull();
});

it('같은 라우트에서 tripId가 바뀌면 이전 여행방의 응답을 무시한다', async () => {
  const late = Promise.withResolvers<DecisionGroup>();
  jest.mocked(getDecisions).mockReturnValueOnce(late.promise).mockResolvedValueOnce({ groups: [] });
  await renderRouter(routes, { initialUrl: '/trips/trip-1/decisions' });
  await testRouter.setParams({ tripId: 'trip-2' });

  expect(await screen.findByText('아직 확정한 장소가 없어요.')).toBeOnTheScreen();
  await act(() => late.resolve(decisions));
  expect(screen).toHavePathname('/trips/trip-2/decisions');
  expect(screen.queryByText('○○횟집')).toBeNull();
});

describe('확정 요청이 끝났을 때', () => {
  const settled = { candidate_id: 'cafe' } as CandidateSummary;

  async function settle(tripId: string, result: CandidateSummary | Error) {
    const response = Promise.withResolvers<CandidateSummary>();
    jest.mocked(confirmCandidate).mockReturnValueOnce(response.promise);
    await act(async () => sendDecision(tripId, 'cafe', 'confirm'));
    await act(async () =>
      result instanceof Error ? response.reject(result) : response.resolve(settled),
    );
  }

  it('다른 여행방의 요청이면 목록을 다시 불러오지 않는다', async () => {
    await renderRouter(routes, { initialUrl: '/trips/trip-1/decisions' });
    expect(await screen.findByText('○○횟집')).toBeOnTheScreen();

    await settle('trip-2', settled);
    expect(getDecisions).toHaveBeenCalledTimes(1);
    expect(screen.getByText('○○횟집')).toBeOnTheScreen();
  });

  it.each([
    ['NETWORK_ERROR', new ApiError('NETWORK_ERROR', 'offline', null)],
    ['500 INTERNAL_ERROR', new ApiError('INTERNAL_ERROR', 'error', 500)],
  ])(
    '상태가 바뀌지 않은 실패(%s)면 목록을 그대로 두고 다시 불러오지 않는다',
    async (_code, error) => {
      await renderRouter(routes, { initialUrl: '/trips/trip-1/decisions' });
      expect(await screen.findByText('○○횟집')).toBeOnTheScreen();

      await settle('trip-1', error);
      expect(getDecisions).toHaveBeenCalledTimes(1);
      expect(screen.getByText('○○횟집')).toBeOnTheScreen();
      expect(screen.queryByLabelText('확정 목록 불러오는 중')).toBeNull();
    },
  );

  it.each([
    ['403 NOT_A_MEMBER', new ApiError('NOT_A_MEMBER', 'no', 403)],
    ['403 HOST_ONLY', new ApiError('HOST_ONLY', 'no', 403)],
    ['404 NOT_FOUND', new ApiError('NOT_FOUND', 'no', 404)],
    ['409 INVALID_STATE', new ApiError('INVALID_STATE', 'no', 409)],
  ])('서버 상태와 어긋났을 수 있는 실패(%s)면 목록을 다시 불러온다', async (_code, error) => {
    jest
      .mocked(getDecisions)
      .mockResolvedValueOnce(decisions)
      .mockResolvedValueOnce({ groups: [{ category: 'CAFE', candidates: [cafe] }] });
    await renderRouter(routes, { initialUrl: '/trips/trip-1/decisions' });
    expect(await screen.findByText('○○횟집')).toBeOnTheScreen();

    await settle('trip-1', error);
    expect(getDecisions).toHaveBeenCalledTimes(2);
    expect(await screen.findByText('○○커피 해운대점')).toBeOnTheScreen();
    expect(screen.queryByText('○○횟집')).toBeNull();
  });
});

it('후보 이름이 한 글자여도 링크의 누름 영역은 44pt 이상이고, 누르는 동안 흐려진다', async () => {
  jest
    .mocked(getDecisions)
    .mockResolvedValue({ groups: [{ category: 'CAFE', candidates: [{ ...cafe, name: 'A' }] }] });
  await renderRouter(routes, { initialUrl: '/trips/trip-1/decisions' });

  const nameLink = await screen.findByRole('link', { name: 'A' });
  for (const link of screen.getAllByRole('link')) {
    expect(hasTouchArea(link)).toBe(true);
  }

  await pressIn(nameLink);
  expect(nameLink).toHaveStyle({ opacity: 0.7 });
});
