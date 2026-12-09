import {
  act,
  fireEvent,
  renderRouter,
  screen,
  testRouter,
  waitFor,
  within,
} from 'expo-router/testing-library';
import { Stack } from 'expo-router';
import { Text } from 'react-native';

import { getTrip, joinTrip, listCandidates, listTrips } from '@/api/endpoints';
import { ApiError } from '@/api/errors';
import type { CandidateSummary, Trip, TripSummary } from '@/api/types';
import HomeScreen from '@/app/index';
import JoinScreen from '@/app/join/[token]';
import CandidateListScreen from '@/app/trips/[tripId]/index';
import { colors, typography, voteColors } from '@/theme/tokens';

jest.mock('@/api/endpoints', () => ({
  getTrip: jest.fn(),
  joinTrip: jest.fn(),
  listCandidates: jest.fn(),
  listTrips: jest.fn(),
}));

const trip: Trip = {
  trip_id: 'trip-1',
  name: '부산 여행',
  region_code: 'BUSAN',
  region_name: '부산',
  start_date: '2026-12-20',
  end_date: '2026-12-22',
  my_role: 'HOST',
  members: [
    { user_id: 'user-1', nickname: '서윤', role: 'HOST', joined_at: '2026-12-01T10:00:00Z' },
    { user_id: 'user-2', nickname: '민준', role: 'MEMBER', joined_at: '2026-12-01T11:00:00Z' },
  ],
  candidate_count: 2,
  confirmed_count: 1,
  unresolved_count: 3,
  created_at: '2026-12-01T10:00:00Z',
};

function candidate(id: string, name: string, overrides: Partial<CandidateSummary> = {}) {
  return {
    candidate_id: id,
    trip_id: trip.trip_id,
    status: 'ACTIVE',
    place: {
      provider: 'KAKAO',
      provider_place_id: `place-${id}`,
      name,
      address: '부산 해운대구 우동 00-0',
      road_address: '부산 해운대구 해운대로 00',
      lat: 35.158,
      lng: 129.16,
      category_group_code: 'CE7',
      place_url: null,
    },
    categories: ['CAFE'],
    reason: null,
    added_by: { user_id: 'user-1', nickname: '서윤' },
    source_count: 1,
    votes: { want: 0, neutral: 0, hard: 0, voted: 0, not_voted: 2 },
    my_vote: null,
    confirmed_at: null,
    created_at: '2026-12-01T10:06:00Z',
    ...overrides,
  } satisfies CandidateSummary;
}

const cafe = candidate('c-1', '바다 카페', {
  votes: { want: 1, neutral: 1, hard: 0, voted: 2, not_voted: 0 },
  my_vote: { choice: 'WANT', hard_reason: null, memo: null, updated_at: '2026-12-01T11:00:00Z' },
});
const restaurant = candidate('c-2', '해운대 횟집', {
  status: 'CONFIRMED',
  categories: ['FOOD', 'SIGHT'],
  place: { ...cafe.place, provider_place_id: 'place-c-2', name: '해운대 횟집', road_address: null },
  votes: { want: 0, neutral: 0, hard: 1, voted: 1, not_voted: 1 },
  my_vote: { choice: 'HARD', hard_reason: 'DIET', memo: null, updated_at: '2026-12-01T11:00:00Z' },
  confirmed_at: '2026-12-02T10:00:00Z',
});

const listPath = `/trips/${trip.trip_id}`;

async function openList(routes: Record<string, () => React.ReactElement> = {}) {
  await renderRouter(
    {
      _layout: () => <Stack />,
      index: () => <Text>여행방 목록</Text>,
      'trips/[tripId]/index': CandidateListScreen,
      ...routes,
    },
    { initialUrl: listPath },
  );
}

/** 카드 하나의 범위. 카드는 장소 이름으로 찾는다. */
function card(name: string) {
  return within(screen.getByRole('link', { name: new RegExp(name) }));
}

beforeEach(() => {
  jest.resetAllMocks();
  jest.mocked(getTrip).mockResolvedValue(trip);
  jest.mocked(listCandidates).mockResolvedValue({ candidates: [cafe, restaurant] });
});

describe('후보 목록 화면', () => {
  it('여행방 정보와 후보 카드의 의사 표시 현황·내 의사·확정 표시를 보여 준다', async () => {
    await openList();

    expect(await screen.findByText('부산 여행')).toBeOnTheScreen();
    expect(screen.getByText('부산 · 2026-12-20 ~ 2026-12-22 · 멤버 2명')).toBeOnTheScreen();
    expect(await screen.findByText('바다 카페')).toBeOnTheScreen();
    expect(listCandidates).toHaveBeenCalledWith('trip-1', { category: undefined, sort: 'votes' });

    const first = card('바다 카페');
    expect(first.getByText('부산 해운대구 해운대로 00')).toBeOnTheScreen();
    expect(first.getByText('카페·디저트')).toBeOnTheScreen();
    expect(
      first.getByText('가고 싶어요 1 · 상관없어요 1 · 어려워요 0 · 미투표 0'),
    ).toBeOnTheScreen();
    expect(first.getByText('내 의사: 가고 싶어요')).toBeOnTheScreen();
    expect(first.queryByText('확정')).toBeNull();

    const second = card('해운대 횟집');
    expect(second.getByText('부산 해운대구 우동 00-0')).toBeOnTheScreen();
    expect(second.getByText('맛집 · 관광·산책')).toBeOnTheScreen();
    expect(
      second.getByText('가고 싶어요 0 · 상관없어요 0 · 어려워요 1 · 미투표 1'),
    ).toBeOnTheScreen();
    expect(second.getByText('내 의사: 어려워요')).toBeOnTheScreen();
    expect(second.getByText('확정')).toBeOnTheScreen();
  });

  it('0명이 아닌 의사 수만 그 의사의 색과 굵은 글자로 강조한다', async () => {
    await openList();
    await screen.findByText('바다 카페');
    const strong = typography.detailStrong;

    const first = card('바다 카페');
    // 문장 전체는 보조 글자색이고, 0명이 아닌 의사만 스타일을 덮어쓴다.
    expect(first.getByText('가고 싶어요 1 · 상관없어요 1 · 어려워요 0 · 미투표 0')).toHaveStyle({
      ...typography.detail,
      color: colors.textSecondary,
    });
    expect(first.getByText('가고 싶어요 1')).toHaveStyle({
      ...strong,
      color: voteColors.want.text,
    });
    expect(first.getByText('상관없어요 1')).toHaveStyle({
      ...strong,
      color: voteColors.neutral.text,
    });
    expect(first.getByText('어려워요 0').props.style).toBeNull();
    expect(first.getByText('미투표 0').props.style).toBeNull();

    const second = card('해운대 횟집');
    expect(second.getByText('가고 싶어요 0').props.style).toBeNull();
    expect(second.getByText('어려워요 1')).toHaveStyle({ ...strong, color: voteColors.hard.text });
    expect(second.getByText('미투표 1')).toHaveStyle({
      ...strong,
      color: voteColors.notVoted.text,
    });
  });

  it('여행방 카드의 이동 링크는 밑줄 있는 본문 크기 글자로 그리고, 미확인 항목이 있으면 주의 색을 쓴다', async () => {
    await openList();
    const link = { ...typography.bodyStrong, textDecorationLine: 'underline' } as const;

    expect(await screen.findByText('미확인 3')).toHaveStyle({ ...link, color: colors.accentText });
    for (const label of ['결과 보기', '확정 목록', '초대 공유']) {
      expect(screen.getByText(label)).toHaveStyle({ ...link, color: colors.primary });
    }
  });

  it('의사를 표시하지 않은 후보는 그렇게 안내한다', async () => {
    jest.mocked(listCandidates).mockResolvedValue({ candidates: [candidate('c-3', '광안리')] });
    await openList();

    expect(await screen.findByText('광안리')).toBeOnTheScreen();
    expect(card('광안리').getByText('내 의사: 아직 표시하지 않았어요')).toBeOnTheScreen();
  });

  it('전체와 범주 7종 탭을 계약 순서대로 보여 주고 고른 범주로 다시 조회한다', async () => {
    await openList();
    await screen.findByText('바다 카페');

    expect(screen.getAllByRole('tab').map((tab) => tab.props.accessibilityLabel)).toEqual([
      '전체',
      '맛집',
      '카페·디저트',
      '관광·산책',
      '체험·문화',
      '쇼핑',
      '숙소',
      '기타',
    ]);
    expect(screen.getByRole('tab', { name: '전체', selected: true })).toBeOnTheScreen();

    jest.mocked(listCandidates).mockResolvedValueOnce({ candidates: [restaurant] });
    await fireEvent.press(screen.getByRole('tab', { name: '맛집' }));
    expect(await screen.findByRole('tab', { name: '맛집', selected: true })).toBeOnTheScreen();
    expect(listCandidates).toHaveBeenLastCalledWith('trip-1', { category: 'FOOD', sort: 'votes' });
    expect(await screen.findByText('해운대 횟집')).toBeOnTheScreen();
    expect(screen.queryByText('바다 카페')).toBeNull();

    jest.mocked(listCandidates).mockResolvedValueOnce({ candidates: [] });
    await fireEvent.press(screen.getByRole('tab', { name: '숙소' }));
    expect(listCandidates).toHaveBeenLastCalledWith('trip-1', { category: 'STAY', sort: 'votes' });
    expect(await screen.findByText('숙소 후보가 없어요.')).toBeOnTheScreen();

    await fireEvent.press(screen.getByRole('tab', { name: '전체' }));
    expect(listCandidates).toHaveBeenLastCalledWith('trip-1', {
      category: undefined,
      sort: 'votes',
    });
    expect(await screen.findByText('바다 카페')).toBeOnTheScreen();
  });

  it('투표순과 등록순을 바꾸면 고른 범주를 유지한 채 그 순서로 다시 조회한다', async () => {
    // 두 후보 모두 CAFE를 포함한다. 디저트가 먼저 등록됐고 바다 카페가 가고 싶어요가 많아
    // 투표순과 등록순(api.md 9장)의 순서가 서로 반대다. 모킹 서버는 요청한 조건대로 답한다.
    const dessert = candidate('c-3', '광안리 디저트', {
      categories: ['CAFE', 'FOOD'],
      votes: { want: 0, neutral: 1, hard: 0, voted: 1, not_voted: 1 },
      created_at: '2026-12-01T10:00:00Z',
    });
    jest
      .mocked(listCandidates)
      .mockImplementation(async (_tripId, options) =>
        options?.category === 'CAFE'
          ? { candidates: options.sort === 'created' ? [dessert, cafe] : [cafe, dessert] }
          : { candidates: [cafe, restaurant] },
      );
    const shownOrder = () =>
      screen
        .getAllByRole('link', { name: /바다 카페|광안리 디저트/ })
        .map((link) => (within(link).queryByText('광안리 디저트') ? 'c-3' : 'c-1'));

    await openList();
    await screen.findByText('바다 카페');
    expect(screen.getByRole('button', { name: '투표순', selected: true })).toBeOnTheScreen();
    expect(screen.getByRole('button', { name: '등록순', selected: false })).toBeOnTheScreen();

    await fireEvent.press(screen.getByRole('tab', { name: '카페·디저트' }));
    expect(await screen.findByText('광안리 디저트')).toBeOnTheScreen();
    expect(shownOrder()).toEqual(['c-1', 'c-3']);

    await fireEvent.press(screen.getByRole('button', { name: '등록순' }));
    expect(await screen.findByRole('button', { name: '등록순', selected: true })).toBeOnTheScreen();
    expect(listCandidates).toHaveBeenLastCalledWith('trip-1', {
      category: 'CAFE',
      sort: 'created',
    });
    await waitFor(() => expect(shownOrder()).toEqual(['c-3', 'c-1']));
    expect(screen.getByRole('tab', { name: '카페·디저트', selected: true })).toBeOnTheScreen();

    await fireEvent.press(screen.getByRole('button', { name: '투표순' }));
    expect(listCandidates).toHaveBeenLastCalledWith('trip-1', { category: 'CAFE', sort: 'votes' });
    await waitFor(() => expect(shownOrder()).toEqual(['c-1', 'c-3']));
  });

  it('후보가 하나도 없으면 공유로 담는 방법을 안내한다', async () => {
    jest.mocked(listCandidates).mockResolvedValue({ candidates: [] });
    await openList();

    expect(
      await screen.findByText('아직 후보가 없어요. 공유 추가로 장소를 담아 보세요.'),
    ).toBeOnTheScreen();
  });

  it('후보 목록 조회가 실패하면 안내하고 다시 시도할 수 있다', async () => {
    jest
      .mocked(listCandidates)
      .mockRejectedValueOnce(new ApiError('NETWORK_ERROR', 'offline', null));
    await openList();

    expect(await screen.findByRole('alert')).toHaveTextContent(/서버에 연결하지 못했어요/);
    expect(screen.queryByText(/아직 후보가 없어요/)).toBeNull();
    await fireEvent.press(screen.getByRole('button', { name: '다시 시도' }));
    expect(await screen.findByText('바다 카페')).toBeOnTheScreen();
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('여행방 조회가 실패하면 안내하고 다시 시도하면 여행방과 목록을 다시 불러온다', async () => {
    jest.mocked(getTrip).mockRejectedValueOnce(new ApiError('NOT_A_MEMBER', 'not a member', 403));
    await openList();

    expect(await screen.findByRole('alert')).toHaveTextContent(/여행방 멤버만 볼 수 있어요/);
    await fireEvent.press(screen.getByRole('button', { name: '다시 시도' }));
    expect(await screen.findByText('부산 여행')).toBeOnTheScreen();
    expect(screen.queryByRole('alert')).toBeNull();
    expect(getTrip).toHaveBeenCalledTimes(2);
    expect(listCandidates).toHaveBeenCalledTimes(2);
  });

  it('카드를 누르면 후보 상세 화면을 연다', async () => {
    await openList({ 'candidates/[candidateId]': () => <Text>후보 상세</Text> });

    await fireEvent.press(await screen.findByText('해운대 횟집'));
    expect(screen).toHavePathname('/candidates/c-2');
  });

  it.each([
    ['초대 공유', '/trips/trip-1/invite', 'trips/[tripId]/invite'],
    ['미확인 3', '/trips/trip-1/unresolved', 'trips/[tripId]/unresolved'],
    ['결과 보기', '/trips/trip-1/results', 'trips/[tripId]/results'],
    ['확정 목록', '/trips/trip-1/decisions', 'trips/[tripId]/decisions'],
  ])('%s를 누르면 %s 화면을 연다', async (label, pathname, route) => {
    await openList({ [route]: () => <Text>다음 화면</Text> });

    await fireEvent.press(await screen.findByText(label));
    expect(screen).toHavePathname(pathname);
  });

  it('공유 추가는 이 여행방을 고른 채 공유 받기 화면을 연다', async () => {
    await openList({ share: () => <Text>공유 받기</Text> });

    await fireEvent.press(await screen.findByText('공유 추가'));
    expect(screen).toHavePathname('/share');
    expect(screen).toHaveSearchParams({ tripId: 'trip-1' });
  });

  it('초대 딥링크로 콜드 스타트해 참여하면 S7에서 여행방 목록으로 갈 수 있다', async () => {
    jest.mocked(joinTrip).mockResolvedValue({ ...trip, my_role: 'MEMBER' });
    await renderRouter(
      {
        _layout: () => <Stack />,
        index: () => <Text>여행방 목록</Text>,
        'join/[token]': JoinScreen,
        'trips/[tripId]/index': CandidateListScreen,
      },
      { initialUrl: '/join/invite-token' },
    );

    await fireEvent.changeText(screen.getByLabelText('닉네임'), '지우');
    await fireEvent.press(screen.getByRole('button', { name: '참여하기' }));
    expect(screen).toHavePathname(listPath);
    expect(await screen.findByText('부산 여행')).toBeOnTheScreen();

    await fireEvent.press(screen.getByRole('button', { name: '여행방 목록으로' }));
    expect(screen).toHavePathname('/');
    expect(screen.getByText('여행방 목록')).toBeOnTheScreen();
  });

  it('여행방 목록에서 들어온 S7에는 여행방 목록으로 버튼을 두지 않는다', async () => {
    await openList();
    await testRouter.replace('/');
    await testRouter.push(listPath);

    expect(await screen.findByText('부산 여행')).toBeOnTheScreen();
    expect(screen.queryByRole('button', { name: '여행방 목록으로' })).toBeNull();
  });

  it('일행에게는 초대 공유를 보여 주지 않는다', async () => {
    jest.mocked(getTrip).mockResolvedValue({ ...trip, my_role: 'MEMBER' });
    await openList();

    expect(await screen.findByText('부산 여행')).toBeOnTheScreen();
    expect(screen.queryByText('초대 공유')).toBeNull();
  });

  it('다른 화면에서 돌아오면 여행방과 후보 목록을 다시 불러온다', async () => {
    await openList({ 'candidates/[candidateId]': () => <Text>후보 상세</Text> });
    await fireEvent.press(await screen.findByText('바다 카페'));

    jest.mocked(getTrip).mockResolvedValueOnce({ ...trip, unresolved_count: 0 });
    jest.mocked(listCandidates).mockResolvedValueOnce({
      candidates: [{ ...cafe, votes: { want: 2, neutral: 0, hard: 0, voted: 2, not_voted: 0 } }],
    });
    await testRouter.back();

    expect(
      await screen.findByText('가고 싶어요 2 · 상관없어요 0 · 어려워요 0 · 미투표 0'),
    ).toBeOnTheScreen();
    expect(await screen.findByText('미확인 0')).toBeOnTheScreen();
    expect(listCandidates).toHaveBeenCalledTimes(2);
    expect(getTrip).toHaveBeenCalledTimes(2);
  });
});

describe('여행방 목록(S2)에서 들어오기', () => {
  const summary: TripSummary = {
    trip_id: trip.trip_id,
    name: trip.name,
    region_name: trip.region_name,
    start_date: trip.start_date,
    end_date: trip.end_date,
    my_role: 'HOST',
    member_count: 2,
    candidate_count: 2,
    unresolved_count: 3,
    created_at: trip.created_at,
  };

  async function openHome() {
    jest.mocked(listTrips).mockResolvedValue({ trips: [summary] });
    await renderRouter({
      _layout: () => <Stack />,
      index: HomeScreen,
      'trips/[tripId]/index': CandidateListScreen,
      'trips/[tripId]/unresolved': () => <Text>미확인 목록 화면</Text>,
      'trips/[tripId]/invite': () => <Text>초대 화면</Text>,
    });
  }

  it('여행방 카드를 누르면 그 여행방의 후보 목록을 연다', async () => {
    await openHome();

    await fireEvent.press(await screen.findByText('부산 여행'));
    expect(screen).toHavePathname('/trips/trip-1');
    expect(await screen.findByText('바다 카페')).toBeOnTheScreen();
    expect(getTrip).toHaveBeenCalledWith('trip-1');
    expect(listCandidates).toHaveBeenCalledWith('trip-1', { category: undefined, sort: 'votes' });
  });

  it.each([
    ['미확인 3', '/trips/trip-1/unresolved', '미확인 목록 화면'],
    ['초대 공유', '/trips/trip-1/invite', '초대 화면'],
  ])('카드 안의 %s는 후보 목록이 아니라 %s를 연다', async (label, pathname, destination) => {
    await openHome();

    await fireEvent.press(await screen.findByText(label));
    expect(screen).toHavePathname(pathname);
    expect(await screen.findByText(destination)).toBeOnTheScreen();
    expect(listCandidates).not.toHaveBeenCalled();
  });
});

describe('늦게 도착한 응답', () => {
  it('범주를 빠르게 바꾸면 이전 범주의 늦은 응답을 무시한다', async () => {
    const all = Promise.withResolvers<{ candidates: CandidateSummary[] }>();
    const food = Promise.withResolvers<{ candidates: CandidateSummary[] }>();
    jest
      .mocked(listCandidates)
      .mockReturnValueOnce(all.promise)
      .mockReturnValueOnce(food.promise)
      .mockResolvedValueOnce({ candidates: [cafe] });
    await openList();
    await screen.findByText('부산 여행');

    await fireEvent.press(screen.getByRole('tab', { name: '맛집' }));
    await fireEvent.press(screen.getByRole('tab', { name: '카페·디저트' }));
    expect(await screen.findByText('바다 카페')).toBeOnTheScreen();

    await act(async () => {
      food.resolve({ candidates: [restaurant] });
      all.resolve({ candidates: [cafe, restaurant] });
    });
    expect(screen.getByText('바다 카페')).toBeOnTheScreen();
    expect(screen.queryByText('해운대 횟집')).toBeNull();
    expect(screen.getByRole('tab', { name: '카페·디저트', selected: true })).toBeOnTheScreen();
  });

  it('정렬을 빠르게 바꾸면 이전 정렬의 늦은 응답을 무시한다', async () => {
    const created = Promise.withResolvers<{ candidates: CandidateSummary[] }>();
    jest
      .mocked(listCandidates)
      .mockResolvedValueOnce({ candidates: [cafe, restaurant] })
      .mockReturnValueOnce(created.promise)
      .mockResolvedValueOnce({ candidates: [cafe] });
    await openList();
    await screen.findByText('해운대 횟집');

    await fireEvent.press(screen.getByRole('button', { name: '등록순' }));
    await fireEvent.press(screen.getByRole('button', { name: '투표순' }));
    await screen.findByText('바다 카페');
    expect(screen.queryByText('해운대 횟집')).toBeNull();

    await act(async () => created.resolve({ candidates: [restaurant, cafe] }));
    expect(screen.getByText('바다 카페')).toBeOnTheScreen();
    expect(screen.queryByText('해운대 횟집')).toBeNull();
    expect(screen.getByRole('button', { name: '투표순', selected: true })).toBeOnTheScreen();
  });

  it('조회 중 바뀐 범주의 결과가 오기 전에는 이전 범주 목록 대신 불러오는 중을 보여 준다', async () => {
    const food = Promise.withResolvers<{ candidates: CandidateSummary[] }>();
    jest
      .mocked(listCandidates)
      .mockResolvedValueOnce({ candidates: [cafe] })
      .mockReturnValueOnce(food.promise);
    await openList();
    await screen.findByText('바다 카페');

    await fireEvent.press(screen.getByRole('tab', { name: '맛집' }));
    expect(screen.queryByText('바다 카페')).toBeNull();
    expect(screen.getByLabelText('후보 불러오는 중')).toBeOnTheScreen();

    await act(async () => food.resolve({ candidates: [restaurant] }));
    expect(screen.getByText('해운대 횟집')).toBeOnTheScreen();
  });

  it('화면을 떠난 동안 도착한 이전 응답이 돌아온 뒤의 최신 목록을 덮어쓰지 않는다', async () => {
    const stale = Promise.withResolvers<{ candidates: CandidateSummary[] }>();
    const fresh = Promise.withResolvers<{ candidates: CandidateSummary[] }>();
    const staleTrip = Promise.withResolvers<Trip>();
    jest.mocked(getTrip).mockReturnValueOnce(staleTrip.promise).mockResolvedValueOnce(trip);
    jest
      .mocked(listCandidates)
      .mockReturnValueOnce(stale.promise)
      .mockReturnValueOnce(fresh.promise);
    await openList({ 'candidates/[candidateId]': () => <Text>후보 상세</Text> });

    await testRouter.push('/candidates/c-1');
    await testRouter.back();
    await act(async () => {
      staleTrip.resolve({ ...trip, name: '이전 이름' });
      stale.resolve({ candidates: [restaurant] });
    });
    expect(await screen.findByText('부산 여행')).toBeOnTheScreen();
    expect(screen.queryByText('이전 이름')).toBeNull();
    expect(screen.queryByText('해운대 횟집')).toBeNull();
    expect(screen.getByLabelText('후보 불러오는 중')).toBeOnTheScreen();

    await act(async () => fresh.resolve({ candidates: [cafe] }));
    expect(screen.getByText('바다 카페')).toBeOnTheScreen();
    expect(screen.queryByText('해운대 횟집')).toBeNull();
  });

  it('여행방이 바뀌면 이전 여행방의 늦은 응답을 무시한다', async () => {
    const oldTrip = Promise.withResolvers<Trip>();
    const oldList = Promise.withResolvers<{ candidates: CandidateSummary[] }>();
    const otherTrip: Trip = { ...trip, trip_id: 'trip-2', name: '제주 여행' };
    jest.mocked(getTrip).mockReturnValueOnce(oldTrip.promise).mockResolvedValueOnce(otherTrip);
    jest
      .mocked(listCandidates)
      .mockReturnValueOnce(oldList.promise)
      .mockResolvedValueOnce({ candidates: [cafe] });
    await openList();

    await act(async () => testRouter.setParams({ tripId: 'trip-2' }));
    expect(await screen.findByText('제주 여행')).toBeOnTheScreen();
    expect(await screen.findByText('바다 카페')).toBeOnTheScreen();
    expect(listCandidates).toHaveBeenLastCalledWith('trip-2', {
      category: undefined,
      sort: 'votes',
    });

    await act(async () => {
      oldTrip.resolve(trip);
      oldList.resolve({ candidates: [restaurant] });
    });
    expect(screen.queryByText('부산 여행')).toBeNull();
    expect(screen.queryByText('해운대 횟집')).toBeNull();
  });

  it('여행방 A를 다 불러온 뒤 B로 바뀌면 B 응답 전까지 A의 헤더·초대 링크·후보를 숨긴다', async () => {
    const otherTrip = Promise.withResolvers<Trip>();
    const otherList = Promise.withResolvers<{ candidates: CandidateSummary[] }>();
    jest.mocked(getTrip).mockResolvedValueOnce(trip).mockReturnValueOnce(otherTrip.promise);
    jest
      .mocked(listCandidates)
      .mockResolvedValueOnce({ candidates: [restaurant] })
      .mockReturnValueOnce(otherList.promise);
    await openList();
    expect(await screen.findByText('해운대 횟집')).toBeOnTheScreen();
    expect(screen.getByText('부산 여행')).toBeOnTheScreen();
    expect(screen.getByText('초대 공유')).toBeOnTheScreen();

    await act(async () => testRouter.setParams({ tripId: 'trip-2' }));
    expect(screen.queryByText('부산 여행')).toBeNull();
    expect(screen.queryByText('초대 공유')).toBeNull();
    expect(screen.queryByText('해운대 횟집')).toBeNull();
    expect(screen.getByLabelText('후보 불러오는 중')).toBeOnTheScreen();

    // B의 여행방 정보가 먼저 와도 A의 후보를 B 헤더 아래에 보여 주지 않는다.
    await act(async () =>
      otherTrip.resolve({ ...trip, trip_id: 'trip-2', name: '제주 여행', my_role: 'MEMBER' }),
    );
    expect(screen.getByText('제주 여행')).toBeOnTheScreen();
    expect(screen.queryByText('해운대 횟집')).toBeNull();
    expect(screen.getByLabelText('후보 불러오는 중')).toBeOnTheScreen();

    await act(async () => otherList.resolve({ candidates: [cafe] }));
    expect(screen.getByText('바다 카페')).toBeOnTheScreen();
    expect(screen.queryByText('초대 공유')).toBeNull();
  });

  it('화면을 닫은 뒤 도착한 응답은 다시 연 화면에 나타나지 않는다', async () => {
    const stale = Promise.withResolvers<{ candidates: CandidateSummary[] }>();
    jest
      .mocked(listCandidates)
      .mockReturnValueOnce(stale.promise)
      .mockResolvedValueOnce({ candidates: [cafe] });
    await openList();

    await testRouter.replace('/');
    await act(async () => stale.resolve({ candidates: [restaurant] }));
    await testRouter.push(listPath);
    expect(await screen.findByText('바다 카페')).toBeOnTheScreen();
    expect(screen.queryByText('해운대 횟집')).toBeNull();
  });
});
