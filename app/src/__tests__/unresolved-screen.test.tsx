import { Stack } from 'expo-router';
import { act, fireEvent, renderRouter, screen, testRouter } from 'expo-router/testing-library';
import { Text } from 'react-native';

import { discardShare, listShares, listTrips, resolveShare } from '@/api/endpoints';
import { ApiError } from '@/api/errors';
import type { Share, TripSummary } from '@/api/types';
import HomeScreen from '@/app/index';
import PlaceConfirmScreen from '@/app/shares/[shareId]';
import UnresolvedScreen from '@/app/trips/[tripId]/unresolved';
import { pressIn } from '@/test-utils/press-in';

jest.mock('@/api/endpoints', () => ({
  discardShare: jest.fn(),
  listShares: jest.fn(),
  listTrips: jest.fn(),
  resolveShare: jest.fn(),
}));

const trip: TripSummary = {
  trip_id: 'trip-1',
  name: '부산 여행',
  region_name: '부산',
  start_date: null,
  end_date: null,
  my_role: 'MEMBER',
  member_count: 2,
  candidate_count: 0,
  unresolved_count: 3,
  created_at: '2026-12-01T10:00:00Z',
};

const received: Share = {
  share_id: 'share-1',
  trip_id: 'trip-1',
  status: 'RECEIVED',
  source_type: 'OTHER',
  source_url: null,
  shared_text: '해운대 카페',
  meta_title: null,
  clues: [],
  fail_reason: null,
  candidate_id: null,
  shared_by: { user_id: 'user-1', nickname: '바다' },
  created_at: '2026-12-01T10:00:00Z',
  updated_at: '2026-12-01T10:00:00Z',
};

const routes = {
  _layout: () => <Stack />,
  index: HomeScreen,
  'shares/[shareId]': PlaceConfirmScreen,
  'trips/[tripId]/unresolved': UnresolvedScreen,
  other: () => <Text>다른 화면</Text>,
};

beforeEach(() => {
  jest.resetAllMocks();
  jest.mocked(listTrips).mockResolvedValue({ trips: [trip] });
  jest.mocked(listShares).mockResolvedValue({ shares: [received] });
});

it('미확인 배지에서 확정 전 상태 전체를 열고 항목을 S6에서 다시 해석한다', async () => {
  jest.mocked(listShares).mockResolvedValueOnce({
    shares: [
      received,
      { ...received, share_id: 'share-2', status: 'NEEDS_CONFIRMATION', shared_text: '센텀 카페' },
      { ...received, share_id: 'share-3', status: 'NEEDS_INPUT', shared_text: '광안리 카페' },
    ],
  });
  jest.mocked(resolveShare).mockResolvedValueOnce({
    share_id: 'share-3',
    status: 'NEEDS_INPUT',
    source_type: 'OTHER',
    query: '광안리 카페',
    clues: [],
    suggestions: [],
    fail_reason: 'NO_RESULT',
  });
  await renderRouter(routes);
  await fireEvent.press(await screen.findByText('미확인 3'));

  expect(screen).toHavePathname('/trips/trip-1/unresolved');
  expect(listShares).toHaveBeenCalledWith('trip-1', [
    'RECEIVED',
    'NEEDS_CONFIRMATION',
    'NEEDS_INPUT',
  ]);
  expect(await screen.findByText(/확인 전/)).toBeOnTheScreen();
  expect(screen.getByText(/장소 선택 전/)).toBeOnTheScreen();
  expect(screen.getByText(/장소를 찾지 못함/)).toBeOnTheScreen();
  await fireEvent.press(screen.getByText('광안리 카페'));

  expect(screen).toHavePathname('/shares/share-3');
  expect(resolveShare).toHaveBeenCalledWith('share-3');
  await fireEvent.press(await screen.findByRole('button', { name: '나중에' }));

  expect(screen).toHavePathname('/trips/trip-1/unresolved');
  expect(listShares).toHaveBeenCalledTimes(2);
});

it('목록 조회 오류 후 다시 시도할 수 있다', async () => {
  jest.mocked(listShares).mockRejectedValueOnce(new ApiError('NETWORK_ERROR', 'offline', null));
  await renderRouter(routes, { initialUrl: '/trips/trip-1/unresolved' });

  expect(await screen.findByRole('alert')).toHaveTextContent(/서버에 연결하지 못했어요/);
  await fireEvent.press(screen.getByRole('button', { name: '다시 시도' }));
  expect(await screen.findByText('해운대 카페')).toBeOnTheScreen();
});

it('항목 제목은 장소 확인으로 가는 링크임을 밑줄로 알리고, 누르는 동안 줄이 흐려진다', async () => {
  await renderRouter(routes, { initialUrl: '/trips/trip-1/unresolved' });

  expect(await screen.findByText('해운대 카페')).toHaveStyle({ textDecorationLine: 'underline' });
  const row = screen.getByRole('link', { name: /해운대 카페/ });
  await pressIn(row);
  expect(row).toHaveStyle({ opacity: 0.7 });
});

it('긴 공유 텍스트는 버리기 버튼의 접근성 이름에서 40자로 줄인다', async () => {
  const long = '해운대 바다가 보이는 카페 '.repeat(20);
  jest.mocked(listShares).mockResolvedValueOnce({ shares: [{ ...received, shared_text: long }] });
  await renderRouter(routes, { initialUrl: '/trips/trip-1/unresolved' });

  const label = `${[...long].slice(0, 40).join('')}… 버리기`;
  expect(await screen.findByRole('button', { name: label })).toBeOnTheScreen();
});

it('버리기 확인을 취소할 수 있고 서버가 성공하면 해당 항목만 지운다', async () => {
  const response = Promise.withResolvers<Share>();
  jest.mocked(discardShare).mockReturnValueOnce(response.promise);
  jest.mocked(listShares).mockResolvedValueOnce({
    shares: [received, { ...received, share_id: 'share-2', shared_text: '센텀 카페' }],
  });
  await renderRouter(routes, { initialUrl: '/trips/trip-1/unresolved' });
  await fireEvent.press(await screen.findByRole('button', { name: '해운대 카페 버리기' }));
  await fireEvent.press(screen.getByRole('button', { name: '취소' }));
  expect(discardShare).not.toHaveBeenCalled();

  await fireEvent.press(screen.getByRole('button', { name: '해운대 카페 버리기' }));
  await fireEvent.press(screen.getByRole('button', { name: '항목 버리기' }));
  expect(screen.getByRole('button', { name: '버리는 중' })).toBeDisabled();
  expect(screen.getByText('해운대 카페')).toBeOnTheScreen();
  expect(discardShare).toHaveBeenCalledWith('share-1');

  await act(() => response.resolve({ ...received, status: 'DISCARDED' }));
  expect(screen.queryByText('해운대 카페')).toBeNull();
  expect(screen.getByText('센텀 카페')).toBeOnTheScreen();
  expect(screen).toHavePathname('/trips/trip-1/unresolved');
});

it('버리기에 실패하면 항목을 남기고 다시 시도할 수 있다', async () => {
  jest
    .mocked(discardShare)
    .mockRejectedValueOnce(new ApiError('NETWORK_ERROR', 'offline', null))
    .mockResolvedValueOnce({ ...received, status: 'DISCARDED' });
  await renderRouter(routes);
  await testRouter.push('/trips/trip-1/unresolved');
  await fireEvent.press(await screen.findByRole('button', { name: '해운대 카페 버리기' }));
  await fireEvent.press(screen.getByRole('button', { name: '항목 버리기' }));

  expect(await screen.findByRole('alert')).toHaveTextContent(/서버에 연결하지 못했어요/);
  expect(screen.getByText('해운대 카페')).toBeOnTheScreen();
  await fireEvent.press(screen.getByRole('button', { name: '항목 버리기' }));
  expect(await screen.findByText('미확인 항목이 없어요.')).toBeOnTheScreen();
});

it('미확인 목록이 가려진 동안 버리기 응답을 반영하지 않고 복귀 시 다시 조회한다', async () => {
  const response = Promise.withResolvers<Share>();
  jest.mocked(discardShare).mockReturnValueOnce(response.promise);
  jest
    .mocked(listShares)
    .mockResolvedValueOnce({ shares: [received] })
    .mockResolvedValueOnce({ shares: [] });
  await renderRouter(routes, { initialUrl: '/trips/trip-1/unresolved' });
  await fireEvent.press(await screen.findByRole('button', { name: '해운대 카페 버리기' }));
  await fireEvent.press(screen.getByRole('button', { name: '항목 버리기' }));
  await testRouter.push('/other');

  await act(() => response.resolve({ ...received, status: 'DISCARDED' }));
  expect(screen).toHavePathname('/other');
  expect(screen.getByText('해운대 카페', { includeHiddenElements: true })).toBeOnTheScreen();

  await testRouter.back('/trips/trip-1/unresolved');
  expect(await screen.findByText('미확인 항목이 없어요.')).toBeOnTheScreen();
  expect(listShares).toHaveBeenCalledTimes(2);
});

it('버리기 응답 전에 목록 조회가 끝나면 해당 행을 잠그고 완료 후 갱신한다', async () => {
  const response = Promise.withResolvers<Share>();
  const refetch = Promise.withResolvers<{ shares: Share[] }>();
  jest.mocked(discardShare).mockReturnValueOnce(response.promise);
  jest
    .mocked(listShares)
    .mockResolvedValueOnce({ shares: [received] })
    .mockReturnValueOnce(refetch.promise)
    .mockResolvedValueOnce({ shares: [] });
  await renderRouter(routes, { initialUrl: '/trips/trip-1/unresolved' });
  await fireEvent.press(await screen.findByRole('button', { name: '해운대 카페 버리기' }));
  await fireEvent.press(screen.getByRole('button', { name: '항목 버리기' }));
  await testRouter.push('/other');
  await testRouter.back('/trips/trip-1/unresolved');
  expect(screen.getByLabelText('미확인 항목 불러오는 중')).toBeOnTheScreen();
  await act(() => refetch.resolve({ shares: [received] }));

  const row = await screen.findByRole('link', { name: /해운대 카페/ });
  const discard = screen.getByRole('button', { name: '버리는 중' });
  expect(listShares).toHaveBeenCalledTimes(2);
  expect(row).toBeDisabled();
  expect(discard).toBeDisabled();
  await fireEvent.press(row);
  await fireEvent.press(discard);
  expect(resolveShare).not.toHaveBeenCalled();
  expect(discardShare).toHaveBeenCalledTimes(1);
  expect(screen).toHavePathname('/trips/trip-1/unresolved');

  await act(() => response.resolve({ ...received, status: 'DISCARDED' }));
  expect(await screen.findByText('미확인 항목이 없어요.')).toBeOnTheScreen();
  expect(listShares).toHaveBeenCalledTimes(3);
  expect(screen.queryByText('해운대 카페')).toBeNull();
});

it('같은 라우트에서 tripId가 바뀌면 이전 목록 오류를 무시한다', async () => {
  const response = Promise.withResolvers<{ shares: Share[] }>();
  jest
    .mocked(listShares)
    .mockReturnValueOnce(response.promise)
    .mockResolvedValueOnce({
      shares: [{ ...received, share_id: 'share-2', trip_id: 'trip-2', shared_text: '강릉 카페' }],
    });
  await renderRouter(routes, { initialUrl: '/trips/trip-1/unresolved' });
  expect(screen.getByLabelText('미확인 항목 불러오는 중')).toBeOnTheScreen();
  await testRouter.setParams({ tripId: 'trip-2' });

  expect(await screen.findByText('강릉 카페')).toBeOnTheScreen();
  await act(() => response.reject(new ApiError('NETWORK_ERROR', 'offline', null)));
  expect(screen).toHavePathname('/trips/trip-2/unresolved');
  expect(screen.getByText('강릉 카페')).toBeOnTheScreen();
  expect(screen.queryByRole('alert')).toBeNull();
});

it('목록을 닫은 뒤 늦게 도착한 조회가 다른 여행방 목록을 바꾸지 않는다', async () => {
  const response = Promise.withResolvers<{ shares: Share[] }>();
  jest
    .mocked(listShares)
    .mockReturnValueOnce(response.promise)
    .mockResolvedValueOnce({ shares: [] });
  await renderRouter(routes);
  await testRouter.push('/trips/trip-1/unresolved');
  await testRouter.back('/');
  await testRouter.push('/trips/trip-2/unresolved');
  await act(() => response.resolve({ shares: [received] }));

  expect(screen).toHavePathname('/trips/trip-2/unresolved');
  expect(await screen.findByText('미확인 항목이 없어요.')).toBeOnTheScreen();
  expect(screen.queryByText('해운대 카페')).toBeNull();
});
