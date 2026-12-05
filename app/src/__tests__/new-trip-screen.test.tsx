import { fireEvent, renderRouter, screen, waitFor } from 'expo-router/testing-library';
import { createTrip, getTrip, listRegions } from '@/api/endpoints';
import { ApiError } from '@/api/errors';
import type { CreateTripResponse } from '@/api/types';
import InviteScreen from '@/app/trips/[tripId]/invite';
import NewTripScreen from '@/app/trips/new';
import { items } from '@/test-utils/fake-secure-store';

jest.mock('@/api/endpoints', () => ({
  createTrip: jest.fn(),
  getTrip: jest.fn(),
  listRegions: jest.fn(),
}));
jest.mock('expo-secure-store', () => jest.requireActual('@/test-utils/fake-secure-store'));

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
    expires_at: '2099-12-31T10:00:00Z',
  },
};

async function openForm() {
  await renderRouter(
    { 'trips/new': NewTripScreen, 'trips/[tripId]/invite': InviteScreen },
    { initialUrl: '/trips/new' },
  );
}

beforeEach(() => {
  jest.resetAllMocks();
  items.clear();
  jest.mocked(listRegions).mockResolvedValue({ regions: [{ code: 'BUSAN', name: '부산' }] });
  jest.mocked(createTrip).mockResolvedValue(created);
  jest.mocked(getTrip).mockResolvedValue(created.trip);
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
    expect(await screen.findByText(created.invite.url)).toBeOnTheScreen();
    expect(screen).toHavePathname('/trips/trip-1/invite');
    expect([...items.values()].map((value) => JSON.parse(value))).toEqual([
      { url: created.invite.url, expires_at: created.invite.expires_at },
    ]);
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
    await waitFor(() => expect(screen).toHavePathname('/trips/trip-1/invite'));
  });

  it('빈 이름, 긴 닉네임, 선택하지 않은 지역과 역순 날짜에 입력란 오류를 표시한다', async () => {
    await openForm();
    await fireEvent.changeText(screen.getByLabelText('내 닉네임'), '가'.repeat(13));
    await fireEvent.changeText(screen.getByLabelText('시작일 (선택)'), '2026-12-22');
    await fireEvent.changeText(screen.getByLabelText('종료일 (선택)'), '2026-12-20');
    await fireEvent.press(screen.getByRole('button', { name: '만들기' }));

    expect(createTrip).not.toHaveBeenCalled();
    expect(screen.getByLabelText('여행방 이름 오류', { exact: false })).toHaveTextContent(/1~30자/);
    expect(screen.getByLabelText('내 닉네임 오류', { exact: false })).toHaveTextContent(/2~12자/);
    expect(screen.getByLabelText('지역 오류', { exact: false })).toHaveTextContent(/지역을 선택/);
    expect(screen.getByLabelText('종료일 (선택) 오류', { exact: false })).toHaveTextContent(
      /시작일과 같거나 이후/,
    );
  });

  it('없는 날짜를 알리고 유니코드 글자 수 경계와 같은 날을 허용한다', async () => {
    await openForm();
    const name = '🏖'.repeat(30);
    await fireEvent.changeText(screen.getByLabelText('여행방 이름'), name);
    await fireEvent.changeText(screen.getByLabelText('내 닉네임'), '빛☀');
    await fireEvent.press(await screen.findByRole('radio', { name: '부산' }));
    await fireEvent.changeText(screen.getByLabelText('시작일 (선택)'), '2027-02-29');
    await fireEvent.press(screen.getByRole('button', { name: '만들기' }));

    expect(createTrip).not.toHaveBeenCalled();
    expect(screen.getByLabelText('시작일 (선택) 오류', { exact: false })).toHaveTextContent(
      /실제 날짜/,
    );
    await fireEvent.changeText(screen.getByLabelText('시작일 (선택)'), '2028-02-29');
    await fireEvent.changeText(screen.getByLabelText('종료일 (선택)'), '2028-02-29');
    await fireEvent.press(screen.getByRole('button', { name: '만들기' }));
    expect(createTrip).toHaveBeenCalledWith(expect.objectContaining({ name, nickname: '빛☀' }));
  });

  it.each([
    ['name', '여행방 이름 오류'],
    ['nickname', '내 닉네임 오류'],
    ['region_code', '지역 오류'],
    ['region_name', '지역 오류'],
    ['start_date', '시작일 (선택) 오류'],
    ['end_date', '종료일 (선택) 오류'],
  ])('서버가 돌려준 422 %s를 대응하는 입력란에 표시한다', async (field, label) => {
    jest
      .mocked(createTrip)
      .mockRejectedValueOnce(new ApiError('INVALID_INPUT', '서버 내부 문구', 422, field));
    await openForm();
    await fireEvent.changeText(screen.getByLabelText('여행방 이름'), '부산 여행');
    await fireEvent.changeText(screen.getByLabelText('내 닉네임'), '서윤');
    await fireEvent.press(await screen.findByRole('radio', { name: '부산' }));
    await fireEvent.press(screen.getByRole('button', { name: '만들기' }));

    expect(await screen.findByLabelText(label, { exact: false })).toHaveTextContent(
      '입력값을 확인해 주세요.',
    );
    expect(screen).toHavePathname('/trips/new');
  });
});
