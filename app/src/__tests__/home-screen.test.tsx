import { fireEvent, renderRouter, screen, testRouter } from 'expo-router/testing-library';
import { Text } from 'react-native';

import { listTrips } from '@/api/endpoints';
import { ApiError } from '@/api/errors';
import type { TripSummary } from '@/api/types';
import HomeScreen from '@/app/index';

jest.mock('@/api/endpoints', () => ({ listTrips: jest.fn() }));

const trip: TripSummary = {
  trip_id: 'trip-1',
  name: '부산 여행',
  region_name: '부산',
  start_date: '2026-12-20',
  end_date: '2026-12-22',
  my_role: 'HOST',
  member_count: 2,
  candidate_count: 5,
  unresolved_count: 3,
  created_at: '2026-12-01T10:00:00Z',
};

beforeEach(() => jest.resetAllMocks());

describe('여행방 목록', () => {
  it('여행방 카드와 미확인 배지를 보여 주고 만들기 화면을 연다', async () => {
    jest
      .mocked(listTrips)
      .mockResolvedValueOnce({ trips: [trip] })
      .mockResolvedValueOnce({ trips: [{ ...trip, unresolved_count: 0 }] });
    await renderRouter({ index: HomeScreen, 'trips/new': () => <Text>만들기 화면</Text> });

    expect(await screen.findByText('부산 여행')).toBeOnTheScreen();
    expect(screen.getByText('부산')).toBeOnTheScreen();
    expect(screen.getByText('2026-12-20 ~ 2026-12-22')).toBeOnTheScreen();
    expect(screen.getByText('미확인 3')).toBeOnTheScreen();
    await fireEvent.press(screen.getByText('새 여행방'));
    expect(screen).toHavePathname('/trips/new');
    await testRouter.back();
    expect(await screen.findByText('미확인 0')).toBeOnTheScreen();
  });

  it('방장은 목록에서 초대 공유 화면을 다시 열 수 있다', async () => {
    jest.mocked(listTrips).mockResolvedValue({
      trips: [trip, { ...trip, trip_id: 'trip-2', name: '다른 여행', my_role: 'MEMBER' }],
    });
    await renderRouter({
      index: HomeScreen,
      'trips/[tripId]/invite': () => <Text>초대 화면</Text>,
    });

    expect(await screen.findByText('다른 여행')).toBeOnTheScreen();
    expect(screen.getAllByText('초대 공유')).toHaveLength(1);
    await fireEvent.press(screen.getByText('초대 공유'));
    expect(screen).toHavePathname('/trips/trip-1/invite');
  });

  it('조회 실패를 안내하고 다시 시도할 수 있다', async () => {
    jest
      .mocked(listTrips)
      .mockRejectedValueOnce(new ApiError('NETWORK_ERROR', 'offline', null))
      .mockResolvedValueOnce({ trips: [] });
    await renderRouter({ index: HomeScreen });

    expect(await screen.findByRole('alert')).toHaveTextContent(/서버에 연결하지 못했어요/);
    await fireEvent.press(screen.getByRole('button', { name: '다시 시도' }));
    expect(await screen.findByText('아직 여행방이 없어요.')).toBeOnTheScreen();
  });
});
