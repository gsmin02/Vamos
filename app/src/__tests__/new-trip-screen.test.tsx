import {
  act,
  fireEvent,
  renderRouter,
  screen,
  testRouter,
  waitFor,
} from 'expo-router/testing-library';
import { userEvent } from '@testing-library/react-native';
import { Stack } from 'expo-router';
import { Dimensions, StyleSheet, Text } from 'react-native';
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
jest.mock('expo-file-system', () => jest.requireActual('@/test-utils/fake-file-system'));

const created: CreateTripResponse = {
  trip: {
    trip_id: 'b89bfa96-cf56-44bc-99fa-1364b859042a',
    name: '부산 여행',
    region_code: 'BUSAN',
    region_name: '부산',
    start_date: null,
    end_date: null,
    my_role: 'HOST',
    members: [
      {
        user_id: 'f44683b3-be1e-4201-9dd5-7eb60362f27c',
        nickname: '서윤',
        role: 'HOST',
        joined_at: '2026-12-01T10:00:00Z',
      },
    ],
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

/** 보안 저장소에 둔 초대 링크. 값 앞의 설치 표식(UUID:)을 뗀다. */
function storedInvites() {
  return [...items.values()].map((value) => JSON.parse(value.slice(value.indexOf(':') + 1)));
}

async function openForm() {
  await renderRouter(
    { 'trips/new': NewTripScreen, 'trips/[tripId]/invite': InviteScreen },
    { initialUrl: '/trips/new' },
  );
}

async function fillRequiredFields(nickname = '서윤') {
  await fireEvent.changeText(screen.getByLabelText('여행방 이름'), '부산 여행');
  await fireEvent.press(await screen.findByRole('radio', { name: '부산' }));
  await fireEvent.changeText(screen.getByLabelText('내 닉네임'), nickname);
}

beforeEach(() => {
  jest.resetAllMocks();
  items.clear();
  jest.mocked(listRegions).mockResolvedValue({ regions: [{ code: 'BUSAN', name: '부산' }] });
  jest.mocked(createTrip).mockResolvedValue(created);
  jest.mocked(getTrip).mockResolvedValue(created.trip);
});

describe('여행방 만들기', () => {
  it('생성 응답 전에 뒤로 가면 링크를 저장하고 목록에 머문다', async () => {
    const response = Promise.withResolvers<CreateTripResponse>();
    jest.mocked(createTrip).mockReturnValueOnce(response.promise);
    await renderRouter({
      index: () => <Text>여행방 목록</Text>,
      'trips/new': NewTripScreen,
      'trips/[tripId]/invite': InviteScreen,
    });
    await testRouter.push('/trips/new');
    await fillRequiredFields();
    await userEvent.press(screen.getByRole('button', { name: '만들기' }));
    expect(createTrip).toHaveBeenCalledTimes(1);
    await testRouter.back('/');
    expect(screen).toHavePathname('/');

    await act(() => response.resolve(created));

    expect(screen).toHavePathname('/');
    expect(screen.getByText('여행방 목록')).toBeOnTheScreen();
    expect(storedInvites()).toEqual([
      { url: created.invite.url, expires_at: created.invite.expires_at },
    ]);
  });

  it('생성 중 다른 화면이 위에 열려도 늦은 응답이 화면을 바꾸지 않고 돌아오면 다시 만들 수 있다', async () => {
    const response = Promise.withResolvers<CreateTripResponse>();
    jest.mocked(createTrip).mockReturnValueOnce(response.promise);
    await renderRouter({
      _layout: () => <Stack />,
      index: () => <Text>여행방 목록</Text>,
      other: () => <Text>다른 화면</Text>,
      'trips/new': NewTripScreen,
      'trips/[tripId]/invite': InviteScreen,
    });
    await testRouter.push('/trips/new');
    await fillRequiredFields();
    await userEvent.press(screen.getByRole('button', { name: '만들기' }));
    await testRouter.push('/other');

    await act(() => response.resolve(created));

    expect(screen).toHavePathname('/other');
    expect([...items.values()]).toHaveLength(1);
    await testRouter.back('/trips/new');
    expect(screen.getByRole('button', { name: '만들기' })).toBeEnabled();
    expect(screen.getByLabelText('여행방 이름')).toBeEnabled();
    expect(screen.getByText(/이전에 요청한 여행방을 만들었어요/)).toBeOnTheScreen();
    await userEvent.press(screen.getByRole('button', { name: '만들기' }));
    expect(createTrip).toHaveBeenCalledTimes(2);
    await waitFor(() => expect(screen).toHavePathname(`/trips/${created.trip.trip_id}/invite`));
  });

  it('생성 중 다른 화면에 갔다가 응답 전에 돌아오면 이전 요청의 응답으로 이동하지 않는다', async () => {
    const response = Promise.withResolvers<CreateTripResponse>();
    jest.mocked(createTrip).mockReturnValueOnce(response.promise);
    await renderRouter({
      _layout: () => <Stack />,
      index: () => <Text>여행방 목록</Text>,
      other: () => <Text>다른 화면</Text>,
      'trips/new': NewTripScreen,
      'trips/[tripId]/invite': InviteScreen,
    });
    await testRouter.push('/trips/new');
    await fillRequiredFields();
    await userEvent.press(screen.getByRole('button', { name: '만들기' }));
    await testRouter.push('/other');
    await testRouter.back('/trips/new');
    expect(screen.getByRole('button', { name: '만들기' })).toBeEnabled();

    await act(() => response.resolve(created));

    expect(screen).toHavePathname('/trips/new');
    expect(screen.getByText(/이전에 요청한 여행방을 만들었어요/)).toBeOnTheScreen();
    expect([...items.values()]).toHaveLength(1);
  });

  it('생성 중 다른 화면에 간 사이 실패한 요청은 돌아온 화면에 오류를 남기지 않는다', async () => {
    const response = Promise.withResolvers<CreateTripResponse>();
    jest.mocked(createTrip).mockReturnValueOnce(response.promise);
    await renderRouter({
      _layout: () => <Stack />,
      index: () => <Text>여행방 목록</Text>,
      other: () => <Text>다른 화면</Text>,
      'trips/new': NewTripScreen,
    });
    await testRouter.push('/trips/new');
    await fillRequiredFields();
    await userEvent.press(screen.getByRole('button', { name: '만들기' }));
    await testRouter.push('/other');

    await act(() => response.reject(new ApiError('INTERNAL_ERROR', 'failed', 500)));
    await testRouter.back('/trips/new');

    expect(screen.queryByRole('alert')).toBeNull();
    expect(screen.getByRole('button', { name: '만들기' })).toBeEnabled();
  });

  it('서버가 지우는 공백을 제외하면 한 글자인 닉네임은 거절한다', async () => {
    await openForm();
    await fillRequiredFields('\u0085빛');
    await fireEvent.press(screen.getByRole('button', { name: '만들기' }));

    expect(screen.getByRole('alert')).toHaveTextContent(/2~12자/);
    expect(createTrip).not.toHaveBeenCalled();
  });

  it('서버와 같은 문자·날짜 공백을 제거하고 길이 상한의 유니코드 입력을 보낸다', async () => {
    await openForm();
    const name = '🏖'.repeat(30);
    const nickname = '빛'.repeat(12);
    const regionName = '섬'.repeat(30);
    await fireEvent.changeText(screen.getByLabelText('여행방 이름'), `\u0085${name}\u00a0`);
    await fireEvent.changeText(screen.getByLabelText('내 닉네임'), `\u00a0${nickname}\u0085`);
    await fireEvent.press(screen.getByRole('radio', { name: '직접 입력' }));
    await fireEvent.changeText(screen.getByLabelText('지역 이름'), `\u0085${regionName}`);
    await fireEvent.changeText(screen.getByLabelText('시작일 (선택)'), '\u001c2028-02-29\u0085');
    await fireEvent.changeText(screen.getByLabelText('종료일 (선택)'), '\u001f');
    await fireEvent.press(screen.getByRole('button', { name: '만들기' }));

    expect(createTrip).toHaveBeenCalledWith({
      name,
      nickname,
      region_name: regionName,
      region_code: null,
      start_date: '2028-02-29',
      end_date: null,
    });
  });

  it('서버의 문자 공백에 속하지 않는 BOM과 구분 문자는 글자 수에 포함한다', async () => {
    await openForm();
    await fillRequiredFields('\ufeff빛');
    await fireEvent.changeText(screen.getByLabelText('여행방 이름'), `\u001c${'🏖'.repeat(30)}`);
    await fireEvent.press(screen.getByRole('button', { name: '만들기' }));
    expect(screen.getByLabelText('여행방 이름 오류', { exact: false })).toHaveTextContent(/1~30자/);
    expect(createTrip).not.toHaveBeenCalled();

    await fireEvent.changeText(screen.getByLabelText('여행방 이름'), '부산 여행');
    await fireEvent.press(screen.getByRole('button', { name: '만들기' }));
    expect(createTrip).toHaveBeenCalledWith(expect.objectContaining({ nickname: '\ufeff빛' }));
  });

  it.each(['\u0000', '\t', '\n', '\u001f', '\u007f'])(
    '여행방 이름·직접 입력 지역·닉네임 안의 제어 문자 %j는 서버처럼 거절하고 요청하지 않는다 (api.md 7.5)',
    async (control) => {
      await openForm();
      await fireEvent.changeText(screen.getByLabelText('여행방 이름'), `부산${control}여행`);
      await fireEvent.press(await screen.findByRole('radio', { name: '직접 입력' }));
      await fireEvent.changeText(screen.getByLabelText('지역 이름'), `울${control}릉도`);
      await fireEvent.changeText(screen.getByLabelText('내 닉네임'), `서${control}윤`);
      await fireEvent.press(screen.getByRole('button', { name: '만들기' }));

      expect(createTrip).not.toHaveBeenCalled();
      expect(screen.getByLabelText('여행방 이름 오류', { exact: false })).toHaveTextContent(
        '여행방 이름에 쓸 수 없는 문자가 있어요.',
      );
      expect(screen.getByLabelText('지역 이름 오류', { exact: false })).toHaveTextContent(
        '지역 이름에 쓸 수 없는 문자가 있어요.',
      );
      expect(screen.getByLabelText('내 닉네임 오류', { exact: false })).toHaveTextContent(
        '닉네임에 쓸 수 없는 문자가 있어요.',
      );
    },
  );

  it.each([
    ['여행방 이름', '부산 여행'],
    ['지역 이름', '울릉도'],
    ['시작일 (선택)', '2027-03-01'],
    ['종료일 (선택)', '2027-03-02'],
    ['내 닉네임', '서윤'],
  ])('%s을 고치면 그 입력란의 오류만 지운다', async (label, value) => {
    const labels = ['여행방 이름', '지역 이름', '시작일 (선택)', '종료일 (선택)', '내 닉네임'];
    await openForm();
    await fireEvent.press(await screen.findByRole('radio', { name: '직접 입력' }));
    await fireEvent.changeText(screen.getByLabelText('시작일 (선택)'), '2027-02-30');
    await fireEvent.changeText(screen.getByLabelText('종료일 (선택)'), '2027-02-31');
    await fireEvent.changeText(screen.getByLabelText('내 닉네임'), '서');
    await fireEvent.press(screen.getByRole('button', { name: '만들기' }));
    for (const each of labels) {
      expect(screen.getByLabelText(`${each} 오류`, { exact: false })).toBeOnTheScreen();
    }

    await fireEvent.changeText(screen.getByLabelText(label), value);

    expect(screen.queryByLabelText(`${label} 오류`, { exact: false })).toBeNull();
    for (const other of labels.filter((each) => each !== label)) {
      expect(screen.getByLabelText(`${other} 오류`, { exact: false })).toBeOnTheScreen();
    }
  });

  it('만드는 중에는 지역 다시 불러오기를 누를 수 없다', async () => {
    jest.mocked(listRegions).mockRejectedValueOnce(new ApiError('NETWORK_ERROR', 'offline', 0));
    jest.mocked(createTrip).mockReturnValueOnce(new Promise(() => undefined));
    await openForm();
    await screen.findByRole('button', { name: '지역 다시 불러오기' });
    await fireEvent.changeText(screen.getByLabelText('여행방 이름'), '여행');
    await fireEvent.press(screen.getByRole('radio', { name: '직접 입력' }));
    await fireEvent.changeText(screen.getByLabelText('지역 이름'), '울릉도');
    await fireEvent.changeText(screen.getByLabelText('내 닉네임'), '여행자');
    await act(async () => {
      void fireEvent.press(screen.getByRole('button', { name: '만들기' }));
    });

    expect(screen.getByRole('button', { name: '지역 다시 불러오기' })).toBeDisabled();
    await fireEvent.press(screen.getByRole('button', { name: '지역 다시 불러오기' }));
    expect(listRegions).toHaveBeenCalledTimes(1);
  });

  it('지역 목록 조회가 실패하면 안내하고 다시 조회한다', async () => {
    jest.mocked(listRegions).mockRejectedValueOnce(new ApiError('NETWORK_ERROR', 'offline', 0));
    await openForm();
    expect(await screen.findByRole('alert')).toHaveTextContent(/서버에 연결하지 못했어요/);
    await fireEvent.press(screen.getByRole('button', { name: '지역 다시 불러오기' }));
    expect(await screen.findByRole('radio', { name: '부산' })).toBeOnTheScreen();
    expect(screen.queryByRole('alert')).toBeNull();
    expect(listRegions).toHaveBeenCalledTimes(2);
  });

  it('생성 일반 오류를 안내하고 제출을 다시 허용한다', async () => {
    jest.mocked(createTrip).mockRejectedValueOnce(new ApiError('INTERNAL_ERROR', 'failed', 500));
    await openForm();
    await fillRequiredFields();
    await fireEvent.press(screen.getByRole('button', { name: '만들기' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('잠시 후 다시 시도해 주세요.');
    expect(screen).toHavePathname('/trips/new');
    await fireEvent.press(screen.getByRole('button', { name: '만들기' }));
    expect(await screen.findByText('https://api.test/i/fake••••')).toBeOnTheScreen();
    expect(createTrip).toHaveBeenCalledTimes(2);
  });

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
    expect(await screen.findByText('https://api.test/i/fake••••')).toBeOnTheScreen();
    expect(screen).toHavePathname(`/trips/${created.trip.trip_id}/invite`);
    expect(storedInvites()).toEqual([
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
    await waitFor(() => expect(screen).toHavePathname(`/trips/${created.trip.trip_id}/invite`));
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

  it('입력란 오류는 HTTP 상태가 아니라 오류 코드 INVALID_INPUT으로 정한다(api.md 3장)', async () => {
    jest
      .mocked(createTrip)
      .mockRejectedValueOnce(new ApiError('INVALID_INPUT', '서버 내부 문구', 400, 'name'))
      .mockRejectedValueOnce(new ApiError('INVALID_STATE', '서버 내부 문구', 422, 'name'));
    await openForm();
    await fillRequiredFields();
    await fireEvent.press(screen.getByRole('button', { name: '만들기' }));
    expect(await screen.findByLabelText('여행방 이름 오류', { exact: false })).toHaveTextContent(
      '입력값을 확인해 주세요.',
    );

    await fireEvent.press(screen.getByRole('button', { name: '만들기' }));
    expect(screen.queryByLabelText('여행방 이름 오류', { exact: false })).toBeNull();
    expect(screen.getByRole('alert')).toHaveTextContent('이미 처리된 항목이에요.');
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

describe('여행방 만들기의 날짜 입력 배치', () => {
  const original = Dimensions.get('window');

  afterEach(() => {
    Dimensions.set({ window: original });
  });

  /** 입력란이 가로로 나란히 놓는 묶음 안에 있는지 본다. */
  function isInRow(label: string): boolean {
    for (let node = screen.getByLabelText(label).parent; node; node = node.parent) {
      if (StyleSheet.flatten(node.props.style)?.flexDirection === 'row') return true;
    }
    return false;
  }

  it('기본 글자 크기에서는 시작일과 종료일을 한 줄에 둔다', async () => {
    Dimensions.set({ window: { ...original, width: 402, fontScale: 1 } });

    await openForm();

    expect(isInRow('시작일 (선택)')).toBe(true);
    expect(isInRow('종료일 (선택)')).toBe(true);
  });

  it.each([
    ['글자를 크게 쓰는 기기', { width: 402, fontScale: 1.5 }],
    ['폭이 좁은 기기', { width: 320, fontScale: 1 }],
  ])('%s에서는 날짜가 잘리지 않게 두 칸을 세로로 쌓는다', async (_, window) => {
    Dimensions.set({ window: { ...original, ...window } });

    await openForm();

    expect(isInRow('시작일 (선택)')).toBe(false);
    expect(isInRow('종료일 (선택)')).toBe(false);
  });
});
