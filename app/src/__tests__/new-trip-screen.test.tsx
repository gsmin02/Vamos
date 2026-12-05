import { fireEvent, renderRouter, screen, waitFor } from 'expo-router/testing-library';
import { Text } from 'react-native';

import { createTrip, listRegions } from '@/api/endpoints';
import type { CreateTripResponse } from '@/api/types';
import NewTripScreen from '@/app/trips/new';

jest.mock('@/api/endpoints', () => ({ createTrip: jest.fn(), listRegions: jest.fn() }));

const created: CreateTripResponse = {
  trip: {
    trip_id: 'trip-1',
    name: '부산 여행',
    region_code: 'BUSAN',
    region_name: '부산',
    start_date: null,
    end_date: null,
    my_role: 'HOST',
    members: [],
    candidate_count: 0,
    confirmed_count: 0,
    unresolved_count: 0,
    created_at: '2026-12-01T10:00:00Z',
  },
  invite: {
    token: 'fake-token',
    url: 'https://api.test/i/fake-token',
    expires_at: '2026-12-31T10:00:00Z',
  },
};

async function openForm() {
  await renderRouter(
    { index: () => <Text>목록 화면</Text>, 'trips/new': NewTripScreen },
    { initialUrl: '/trips/new' },
  );
}

beforeEach(() => {
  jest.resetAllMocks();
  jest.mocked(listRegions).mockResolvedValue({ regions: [{ code: 'BUSAN', name: '부산' }] });
  jest.mocked(createTrip).mockResolvedValue(created);
});

describe('여행방 만들기', () => {
  it('서버에서 받은 지역과 입력한 날짜로 여행방을 만든다', async () => {
    await openForm();

    await fireEvent.changeText(screen.getByLabelText('여행방 이름'), ' 부산 여행 ');
    await fireEvent.press(await screen.findByRole('radio', { name: '부산' }));
    await fireEvent.changeText(screen.getByLabelText('시작일 (선택)'), '2026-12-20');
    await fireEvent.changeText(screen.getByLabelText('종료일 (선택)'), '2026-12-22');
    await fireEvent.changeText(screen.getByLabelText('내 닉네임'), ' 서윤 ');
    await fireEvent.press(screen.getByRole('button', { name: '만들기' }));

    expect(createTrip).toHaveBeenCalledWith({
      name: '부산 여행',
      region_code: 'BUSAN',
      region_name: '부산',
      start_date: '2026-12-20',
      end_date: '2026-12-22',
      nickname: '서윤',
    });
    await waitFor(() => expect(screen).toHavePathname('/'));
  });

  it('지역 이름을 직접 입력하고 날짜를 비운 채 만들 수 있다', async () => {
    await openForm();

    await fireEvent.changeText(screen.getByLabelText('여행방 이름'), '여행');
    await fireEvent.press(screen.getByRole('radio', { name: '직접 입력' }));
    await fireEvent.changeText(screen.getByLabelText('지역 이름'), ' 울릉도 ');
    await fireEvent.changeText(screen.getByLabelText('내 닉네임'), '여행자');
    await fireEvent.press(screen.getByRole('button', { name: '만들기' }));

    expect(createTrip).toHaveBeenCalledWith({
      name: '여행',
      region_code: null,
      region_name: '울릉도',
      start_date: null,
      end_date: null,
      nickname: '여행자',
    });
    await waitFor(() => expect(screen).toHavePathname('/'));
  });
});
