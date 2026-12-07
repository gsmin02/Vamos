import { Stack } from 'expo-router';
import { act, fireEvent, renderRouter, screen, testRouter } from 'expo-router/testing-library';
import { Text } from 'react-native';

import { confirmShare, resolveShare, searchShare } from '@/api/endpoints';
import { ApiError } from '@/api/errors';
import type { ConfirmShareResult, PlaceSuggestion, ResolveResult } from '@/api/types';
import PlaceConfirmScreen from '@/app/shares/[shareId]';
import { AI_WAIT_MS } from '@/resolve/place-resolver';

jest.mock('@/api/endpoints', () => ({
  confirmShare: jest.fn(),
  resolveShare: jest.fn(),
  searchShare: jest.fn(),
}));

function suggestion(id: string, overrides: Partial<PlaceSuggestion> = {}): PlaceSuggestion {
  return {
    provider: 'KAKAO',
    provider_place_id: id,
    name: `○○커피 ${id}점`,
    address: `부산 해운대구 ○○동 ${id}`,
    road_address: `부산 해운대구 ○○로 ${id}`,
    lat: 35.158,
    lng: 129.16,
    category_group_code: 'CE7',
    category_hint: ['CAFE'],
    place_url: `https://place.map.kakao.com/${id}`,
    ...overrides,
  };
}

function resolved(overrides: Partial<ResolveResult> = {}): ResolveResult {
  return {
    share_id: 'share-1',
    status: 'NEEDS_CONFIRMATION',
    source_type: 'INSTAGRAM',
    query: '○○커피 해운대점',
    clues: [{ name: '○○커피', branch: '해운대점', region: '부산' }],
    suggestions: [suggestion('1'), suggestion('2')],
    fail_reason: null,
    ...overrides,
  };
}

const created: ConfirmShareResult = { candidate_id: 'candidate-1', merged: false, source_count: 1 };

async function openPlaceConfirm(shareId = 'share-1') {
  await renderRouter(
    {
      _layout: () => <Stack />,
      index: () => <Text>목록</Text>,
      'shares/[shareId]': PlaceConfirmScreen,
    },
    { initialUrl: '/' },
  );
  await testRouter.push(`/shares/${shareId}`);
}

beforeEach(() => {
  jest.resetAllMocks();
  jest.mocked(resolveShare).mockResolvedValue(resolved());
  jest.mocked(confirmShare).mockResolvedValue(created);
});

async function choosePlace(name: string) {
  await fireEvent.press(await screen.findByRole('radio', { name }));
}

function category(name: string) {
  return screen.getByRole('checkbox', { name });
}

type Fiber = { memoizedProps?: { onPress?: unknown }; return: Fiber | null };

/** 화면을 다시 그리기 전에 같은 렌더의 onPress들을 차례로 부른다. 한 프레임 안에 들어온 연타다. */
async function pressInOneFrame(...elements: { unstable_fiber: unknown }[]) {
  const handlers = elements.map((element) => {
    let fiber = element.unstable_fiber as Fiber | null;
    while (fiber && typeof fiber.memoizedProps?.onPress !== 'function') fiber = fiber.return;
    return fiber?.memoizedProps?.onPress as () => void;
  });
  await act(() => handlers.forEach((onPress) => onPress()));
}

describe('S6 장소 확인: 해석 결과', () => {
  it('해석하는 동안 진행을 표시하고 단서와 검색 결과를 보여 준다', async () => {
    const response = Promise.withResolvers<ResolveResult>();
    jest.mocked(resolveShare).mockReturnValueOnce(response.promise);
    await openPlaceConfirm();

    expect(screen.getByLabelText('장소를 찾는 중')).toBeOnTheScreen();
    expect(resolveShare).toHaveBeenCalledWith('share-1');

    await act(() => response.resolve(resolved()));

    expect(await screen.findByText('인스타그램 링크에서 찾았어요')).toBeOnTheScreen();
    expect(screen.queryByLabelText('장소를 찾는 중')).toBeNull();
    expect(screen.getByText('단서: ○○커피 · 해운대점 · 부산')).toBeOnTheScreen();
    expect(screen.getByText('○○커피 1점')).toBeOnTheScreen();
    expect(screen.getByText('부산 해운대구 ○○로 1')).toBeOnTheScreen();
    expect(screen.getAllByText('카페·디저트')).toHaveLength(2);
  });

  it('검색 결과는 최대 5개이고, 도로명 주소가 없으면 지번 주소를 보여 준다', async () => {
    jest.mocked(resolveShare).mockResolvedValueOnce(
      resolved({
        suggestions: [
          suggestion('1', { road_address: null, category_hint: ['FOOD', 'ETC'] }),
          ...['2', '3', '4', '5', '6'].map((id) => suggestion(id)),
        ],
      }),
    );
    await openPlaceConfirm();

    expect(await screen.findByText('부산 해운대구 ○○동 1')).toBeOnTheScreen();
    expect(screen.getByText('맛집, 기타')).toBeOnTheScreen();
    expect(screen.getByText('○○커피 5점')).toBeOnTheScreen();
    expect(screen.queryByText('○○커피 6점')).toBeNull();
  });

  it('해석 요청이 실패하면 안내하고 다시 해석할 수 있다', async () => {
    jest
      .mocked(resolveShare)
      .mockRejectedValueOnce(new ApiError('NETWORK_ERROR', 'offline', null))
      .mockResolvedValueOnce(resolved());
    await openPlaceConfirm();

    expect(await screen.findByRole('alert')).toHaveTextContent(/서버에 연결하지 못했어요/);
    expect(screen.getByRole('button', { name: '나중에' })).toBeEnabled();
    await fireEvent.press(screen.getByRole('button', { name: '다시 시도' }));
    expect(await screen.findByText('○○커피 1점')).toBeOnTheScreen();
    expect(resolveShare).toHaveBeenCalledTimes(2);
  });

  it('해석 요청이 계속 실패해도 장소 이름으로 검색하거나 나중에 확인할 수 있다', async () => {
    jest
      .mocked(resolveShare)
      .mockRejectedValueOnce(new ApiError('NETWORK_ERROR', 'offline', null))
      .mockRejectedValueOnce(new ApiError('EXTERNAL_UNAVAILABLE', 'timeout', 503));
    jest.mocked(searchShare).mockResolvedValueOnce(resolved());
    await openPlaceConfirm();
    await fireEvent.press(await screen.findByRole('button', { name: '다시 시도' }));

    expect(await screen.findByText(/장소 이름으로 다시 검색하거나 나중에/)).toBeOnTheScreen();
    expect(screen.getByRole('button', { name: '나중에' })).toBeEnabled();
    await fireEvent.changeText(screen.getByLabelText('검색어'), '해운대 카페');
    await fireEvent.press(screen.getByRole('button', { name: '다시 검색' }));

    expect(searchShare).toHaveBeenCalledWith('share-1', { query: '해운대 카페' });
    expect(resolveShare).toHaveBeenCalledTimes(2);
    expect(await screen.findByRole('radio', { name: '○○커피 1점' })).toBeOnTheScreen();
  });
});

describe('S6 장소 확인: 검색어 고치기와 나중에', () => {
  it('검색어 기본값은 해석에 쓴 검색어이고, 고친 검색어로 다시 검색한다', async () => {
    jest
      .mocked(searchShare)
      .mockResolvedValueOnce(resolved({ query: '○○커피 센텀점', suggestions: [suggestion('9')] }));
    await openPlaceConfirm();

    const input = await screen.findByLabelText('검색어');
    expect(input).toHaveDisplayValue('○○커피 해운대점');
    await fireEvent.changeText(input, '  ○○커피 센텀점  ');
    await fireEvent.press(screen.getByRole('button', { name: '다시 검색' }));

    expect(searchShare).toHaveBeenCalledWith('share-1', { query: '○○커피 센텀점' });
    expect(await screen.findByText('○○커피 9점')).toBeOnTheScreen();
    expect(screen.queryByText('○○커피 1점')).toBeNull();
    expect(screen.getByLabelText('검색어')).toHaveDisplayValue('○○커피 센텀점');
  });

  it('검색어가 비었거나 100자를 넘으면 검색하지 않는다', async () => {
    jest.mocked(searchShare).mockResolvedValueOnce(resolved());
    await openPlaceConfirm();
    const input = await screen.findByLabelText('검색어');
    const searchButton = screen.getByRole('button', { name: '다시 검색' });

    await fireEvent.changeText(input, ' \u3000 ');
    await fireEvent.press(searchButton);
    expect(screen.getByRole('alert')).toHaveTextContent('검색어를 입력해 주세요.');

    await fireEvent.changeText(input, '😀'.repeat(101));
    await fireEvent.press(searchButton);
    expect(screen.getByRole('alert')).toHaveTextContent('검색어는 100자 이하로 입력해 주세요.');
    expect(searchShare).not.toHaveBeenCalled();

    // 코드 포인트로 센다. 그림 문자 100개는 UTF-16으로 200자지만 보낼 수 있다.
    await fireEvent.changeText(input, '😀'.repeat(100));
    await fireEvent.press(searchButton);
    expect(searchShare).toHaveBeenCalledWith('share-1', { query: '😀'.repeat(100) });
  });

  it('다시 검색하는 동안 버튼을 잠근다', async () => {
    const response = Promise.withResolvers<ResolveResult>();
    jest.mocked(searchShare).mockReturnValueOnce(response.promise);
    await openPlaceConfirm();
    await fireEvent.press(await screen.findByRole('button', { name: '다시 검색' }));

    expect(screen.getByRole('button', { name: '검색하는 중' })).toBeDisabled();
    await fireEvent.press(screen.getByRole('button', { name: '검색하는 중' }));
    expect(searchShare).toHaveBeenCalledTimes(1);

    await act(() => response.resolve(resolved()));
    expect(await screen.findByRole('button', { name: '다시 검색' })).toBeEnabled();
  });

  it('한 프레임 안에 다시 검색을 두 번 눌러도 한 번만 검색한다', async () => {
    jest.mocked(searchShare).mockResolvedValue(resolved());
    await openPlaceConfirm();
    const search = await screen.findByRole('button', { name: '다시 검색' });

    await pressInOneFrame(search, search);

    expect(searchShare).toHaveBeenCalledTimes(1);
  });

  it('한 프레임 안에 다시 검색 뒤 저장을 누르면 검색만 진행하고 저장하지 않는다', async () => {
    const response = Promise.withResolvers<ResolveResult>();
    jest.mocked(searchShare).mockReturnValueOnce(response.promise);
    await openPlaceConfirm();
    await choosePlace('○○커피 1점');

    await pressInOneFrame(
      screen.getByRole('button', { name: '다시 검색' }),
      screen.getByRole('button', { name: '이 장소로 저장' }),
    );
    await act(() => response.resolve(resolved({ suggestions: [suggestion('9')] })));

    expect(confirmShare).not.toHaveBeenCalled();
    expect(await screen.findByRole('radio', { name: '○○커피 9점' })).toBeOnTheScreen();
  });

  it('나중에를 누르면 공유 항목을 바꾸지 않고 이전 화면으로 돌아간다', async () => {
    await openPlaceConfirm();
    await fireEvent.press(await screen.findByRole('button', { name: '나중에' }));

    expect(screen).toHavePathname('/');
    expect(resolveShare).toHaveBeenCalledTimes(1);
    expect(searchShare).not.toHaveBeenCalled();
  });

  it('돌아갈 화면이 없으면 나중에가 여행방 목록으로 간다', async () => {
    await renderRouter(
      { index: () => <Text>목록</Text>, 'shares/[shareId]': PlaceConfirmScreen },
      { initialUrl: '/shares/share-1' },
    );
    await fireEvent.press(await screen.findByRole('button', { name: '나중에' }));

    expect(screen).toHavePathname('/');
    expect(screen.getByText('목록')).toBeOnTheScreen();
  });
});

describe('S6 장소 확인: 장소 선택과 저장', () => {
  it('장소를 고르면 추천 범주를 기본값으로 저장하고 해석 결과의 검색어를 보낸다', async () => {
    await openPlaceConfirm();
    await choosePlace('○○커피 2점');

    expect(screen.getByRole('radio', { name: '○○커피 2점' })).toBeChecked();
    expect(category('카페·디저트')).toBeChecked();
    expect(category('맛집')).not.toBeChecked();
    // 검색하지 않고 고친 검색어는 확정 요청에 쓰지 않는다.
    await fireEvent.changeText(screen.getByLabelText('검색어'), '다른 검색어');
    await fireEvent.press(screen.getByRole('button', { name: '이 장소로 저장' }));

    expect(confirmShare).toHaveBeenCalledWith('share-1', {
      provider: 'KAKAO',
      provider_place_id: '2',
      query: '○○커피 해운대점',
      categories: ['CAFE'],
      reason: null,
    });
    expect(await screen.findByText('후보에 저장했어요')).toBeOnTheScreen();
    expect(screen.getByText('출처 1개')).toBeOnTheScreen();
    await fireEvent.press(screen.getByRole('button', { name: '완료' }));
    expect(screen).toHavePathname('/');
  });

  it('범주는 고른 순서대로 1~3개이고, 추천 이유는 앞뒤 공백을 지워 보낸다', async () => {
    await openPlaceConfirm();
    await choosePlace('○○커피 1점');

    await fireEvent.press(category('카페·디저트'));
    expect(screen.getByText('범주는 1~3개를 골라 주세요.')).toBeOnTheScreen();
    expect(screen.getByRole('button', { name: '이 장소로 저장' })).toBeDisabled();

    await fireEvent.press(category('쇼핑'));
    await fireEvent.press(category('맛집'));
    await fireEvent.press(category('관광·산책'));
    expect(category('숙소')).toBeDisabled();
    await fireEvent.press(category('숙소'));

    await fireEvent.changeText(screen.getByLabelText('추천 이유'), '  바다 보이는 루프탑\n');
    await fireEvent.press(screen.getByRole('button', { name: '이 장소로 저장' }));

    expect(confirmShare).toHaveBeenCalledWith(
      'share-1',
      expect.objectContaining({
        categories: ['SHOP', 'FOOD', 'SIGHT'],
        reason: '바다 보이는 루프탑',
      }),
    );
  });

  it('한 프레임 안에 범주 두 개를 더 눌러도 3개까지만 고른다', async () => {
    await openPlaceConfirm();
    await choosePlace('○○커피 1점');
    await fireEvent.press(category('맛집'));

    await pressInOneFrame(category('쇼핑'), category('숙소'));

    expect(category('숙소')).not.toBeChecked();
    await fireEvent.press(screen.getByRole('button', { name: '이 장소로 저장' }));
    expect(confirmShare).toHaveBeenCalledWith(
      'share-1',
      expect.objectContaining({ categories: ['CAFE', 'FOOD', 'SHOP'] }),
    );
  });

  it('추천 범주가 3개를 넘거나 비어 있으면 앞의 3개 또는 기타를 기본값으로 쓴다', async () => {
    jest.mocked(resolveShare).mockResolvedValueOnce(
      resolved({
        suggestions: [
          suggestion('1', { category_hint: ['FOOD', 'CAFE', 'FOOD', 'SHOP', 'STAY'] }),
          suggestion('2', { category_hint: [] }),
        ],
      }),
    );
    await openPlaceConfirm();

    await choosePlace('○○커피 1점');
    expect(
      ['맛집', '카페·디저트', '쇼핑'].map((name) => category(name).props.accessibilityState),
    ).toEqual(Array(3).fill(expect.objectContaining({ checked: true })));
    expect(category('숙소')).not.toBeChecked();

    await choosePlace('○○커피 2점');
    expect(category('기타')).toBeChecked();
    expect(category('맛집')).not.toBeChecked();
  });

  it('추천 이유는 코드 포인트 200자까지 저장하고 201자면 막는다', async () => {
    await openPlaceConfirm();
    await choosePlace('○○커피 1점');
    const reason = screen.getByLabelText('추천 이유');
    const save = screen.getByRole('button', { name: '이 장소로 저장' });

    await fireEvent.changeText(reason, '😀'.repeat(201));
    expect(screen.getByText('201/200')).toBeOnTheScreen();
    expect(screen.getByText('추천 이유는 200자 이하로 입력해 주세요.')).toBeOnTheScreen();
    expect(save).toBeDisabled();

    await fireEvent.changeText(reason, ` ${'😀'.repeat(200)} `);
    expect(screen.getByText('200/200')).toBeOnTheScreen();
    await fireEvent.press(save);
    expect(confirmShare).toHaveBeenCalledWith(
      'share-1',
      expect.objectContaining({ reason: '😀'.repeat(200) }),
    );
  });

  it('같은 장소의 후보가 있어 병합되면 출처를 추가했다고 알린다', async () => {
    jest
      .mocked(confirmShare)
      .mockResolvedValueOnce({ candidate_id: 'candidate-7', merged: true, source_count: 2 });
    await openPlaceConfirm();
    await choosePlace('○○커피 1점');
    await fireEvent.press(screen.getByRole('button', { name: '이 장소로 저장' }));

    expect(await screen.findByText('이미 후보에 있어요. 출처를 추가했어요')).toBeOnTheScreen();
    expect(screen.getByText('출처 2개')).toBeOnTheScreen();
    await fireEvent.press(screen.getByRole('button', { name: '완료' }));
    expect(screen).toHavePathname('/');
  });

  it('저장하는 동안 다시 누르거나 장소·검색어를 바꿀 수 없다', async () => {
    const response = Promise.withResolvers<ConfirmShareResult>();
    jest.mocked(confirmShare).mockReturnValueOnce(response.promise);
    await openPlaceConfirm();
    await choosePlace('○○커피 1점');
    await fireEvent.press(screen.getByRole('button', { name: '이 장소로 저장' }));

    expect(screen.getByRole('button', { name: '저장하는 중' })).toBeDisabled();
    expect(screen.getByRole('radio', { name: '○○커피 2점' })).toBeDisabled();
    expect(screen.getByRole('button', { name: '다시 검색' })).toBeDisabled();
    await fireEvent.press(screen.getByRole('button', { name: '저장하는 중' }));
    expect(confirmShare).toHaveBeenCalledTimes(1);

    await act(() => response.resolve(created));
    expect(await screen.findByText('후보에 저장했어요')).toBeOnTheScreen();
  });

  it('저장 응답 전에 복귀하면 재검색과 재저장을 막고 완료를 표시한다', async () => {
    const response = Promise.withResolvers<ConfirmShareResult>();
    jest.mocked(confirmShare).mockReturnValueOnce(response.promise);
    await openPlaceConfirm();
    await choosePlace('○○커피 1점');
    await fireEvent.press(screen.getByRole('button', { name: '이 장소로 저장' }));
    await testRouter.push('/shares/share-2');
    await testRouter.back('/shares/share-1');

    const search = screen.getByRole('button', { name: '다시 검색' });
    const save = screen.getByRole('button', { name: '저장하는 중' });
    expect(search).toBeDisabled();
    expect(save).toBeDisabled();
    await fireEvent.press(search);
    await fireEvent.press(save);
    expect(searchShare).not.toHaveBeenCalled();
    expect(confirmShare).toHaveBeenCalledTimes(1);

    await act(() => response.resolve(created));
    expect(await screen.findByText('후보에 저장했어요')).toBeOnTheScreen();
  });

  it('다시 검색하면 고른 장소를 지운다', async () => {
    jest.mocked(searchShare).mockResolvedValueOnce(resolved({ suggestions: [suggestion('1')] }));
    await openPlaceConfirm();
    await choosePlace('○○커피 1점');
    await fireEvent.press(screen.getByRole('button', { name: '다시 검색' }));

    expect(await screen.findByRole('radio', { name: '○○커피 1점' })).not.toBeChecked();
    expect(screen.queryByRole('button', { name: '이 장소로 저장' })).toBeNull();
  });
});

describe('S6 장소 확인: 다시 해도 안 되는 오류와 호출 한도', () => {
  it.each([
    ['NOT_FOUND', 404, '찾을 수 없어요.'],
    ['NOT_A_MEMBER', 403, '여행방 멤버만 볼 수 있어요. 방장에게 초대 링크를 요청해 주세요.'],
    ['INVALID_STATE', 409, '이미 처리된 항목이에요.'],
  ] as const)(
    '해석이 %s로 실패하면 다시 시도와 검색을 숨기고 돌아가기만 둔다',
    async (code, status, message) => {
      jest.mocked(resolveShare).mockRejectedValueOnce(new ApiError(code, '', status));
      await openPlaceConfirm();

      expect(await screen.findByRole('alert')).toHaveTextContent(message);
      expect(screen.queryByRole('button', { name: '다시 시도' })).toBeNull();
      expect(screen.queryByLabelText('검색어')).toBeNull();
      expect(screen.queryByText(/장소 이름으로 다시 검색하거나/)).toBeNull();
      await fireEvent.press(screen.getByRole('button', { name: '돌아가기' }));
      expect(screen).toHavePathname('/');
    },
  );

  it.each([
    ['NOT_FOUND', 404, '찾을 수 없어요.'],
    ['NOT_A_MEMBER', 403, '여행방 멤버만 볼 수 있어요. 방장에게 초대 링크를 요청해 주세요.'],
    ['INVALID_STATE', 409, '이미 처리된 항목이에요.'],
  ] as const)(
    '재검색이 %s로 실패하면 다시 검색과 저장을 숨기고 돌아가기만 둔다',
    async (code, status, message) => {
      jest.mocked(searchShare).mockRejectedValueOnce(new ApiError(code, '', status));
      await openPlaceConfirm();
      await choosePlace('○○커피 1점');
      await fireEvent.press(screen.getByRole('button', { name: '다시 검색' }));

      expect(await screen.findByRole('alert')).toHaveTextContent(message);
      expect(screen.queryByRole('button', { name: '다시 검색' })).toBeNull();
      expect(screen.queryByRole('button', { name: '이 장소로 저장' })).toBeNull();
      expect(screen.queryByRole('radio', { name: '○○커피 1점' })).toBeNull();
      await fireEvent.press(screen.getByRole('button', { name: '돌아가기' }));
      expect(screen).toHavePathname('/');
    },
  );

  it.each([
    ['NOT_FOUND', 404, '찾을 수 없어요.'],
    ['NOT_A_MEMBER', 403, '여행방 멤버만 볼 수 있어요. 방장에게 초대 링크를 요청해 주세요.'],
  ] as const)(
    '저장이 %s로 실패하면 다시 검색과 저장을 숨기고 돌아가기만 둔다',
    async (code, status, message) => {
      jest.mocked(confirmShare).mockRejectedValueOnce(new ApiError(code, '', status));
      await openPlaceConfirm();
      await choosePlace('○○커피 1점');
      await fireEvent.press(screen.getByRole('button', { name: '이 장소로 저장' }));

      expect(await screen.findByRole('alert')).toHaveTextContent(message);
      expect(screen.queryByRole('button', { name: '이 장소로 저장' })).toBeNull();
      expect(screen.queryByRole('button', { name: '다시 검색' })).toBeNull();
      await fireEvent.press(screen.getByRole('button', { name: '돌아가기' }));
      expect(screen).toHavePathname('/');
    },
  );

  it('저장이 INVALID_STATE로 실패해도 다시 검색해 이어서 저장할 수 있다 (api.md 8.1)', async () => {
    // 다른 멤버의 재검색으로 항목이 NEEDS_INPUT이 되어도 다시 검색하면 확정할 수 있다.
    jest
      .mocked(confirmShare)
      .mockRejectedValueOnce(new ApiError('INVALID_STATE', '', 409))
      .mockResolvedValueOnce(created);
    jest.mocked(searchShare).mockResolvedValueOnce(resolved({ suggestions: [suggestion('3')] }));
    await openPlaceConfirm();
    await choosePlace('○○커피 1점');
    await fireEvent.press(screen.getByRole('button', { name: '이 장소로 저장' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('이미 처리된 항목이에요.');
    expect(screen.queryByRole('button', { name: '돌아가기' })).toBeNull();
    expect(screen.getByRole('button', { name: '다시 검색' })).toBeEnabled();
    await fireEvent.press(screen.getByRole('button', { name: '다시 검색' }));
    await choosePlace('○○커피 3점');
    await fireEvent.press(screen.getByRole('button', { name: '이 장소로 저장' }));
    expect(await screen.findByText('후보에 저장했어요')).toBeOnTheScreen();
  });

  it('해석이 호출 한도에 걸리면 Retry-After만큼 기다리라고 안내한다', async () => {
    jest
      .mocked(resolveShare)
      .mockRejectedValueOnce(new ApiError('RATE_LIMITED', '', 429, null, 30));
    await openPlaceConfirm();

    expect(await screen.findByRole('alert')).toHaveTextContent('30초 뒤에 다시 시도해 주세요.');
    expect(screen.getByRole('button', { name: '다시 시도' })).toBeEnabled();
  });

  it('재검색이 호출 한도에 걸려도 Retry-After만큼 기다리라고 안내한다', async () => {
    jest.mocked(searchShare).mockRejectedValueOnce(new ApiError('RATE_LIMITED', '', 429, null, 12));
    await openPlaceConfirm();
    await fireEvent.press(await screen.findByRole('button', { name: '다시 검색' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('12초 뒤에 다시 시도해 주세요.');
  });
});

describe('S6 장소 확인: 실패 안내와 화면 전환', () => {
  it.each([
    ['METADATA_UNAVAILABLE', '링크 내용을 읽지 못했어요.'],
    ['NO_CLUE', '장소 단서를 찾지 못했어요.'],
    ['NO_RESULT', '검색 결과가 없어요.'],
    ['EXTERNAL_TIMEOUT', '장소 검색이 제때 끝나지 않았어요.'],
  ] as const)('NEEDS_INPUT의 %s 사유와 다음 행동을 보여 준다', async (fail_reason, label) => {
    jest
      .mocked(resolveShare)
      .mockResolvedValueOnce(
        resolved({ status: 'NEEDS_INPUT', query: null, suggestions: [], fail_reason }),
      );
    jest.mocked(searchShare).mockResolvedValueOnce(resolved());
    await openPlaceConfirm();

    expect(await screen.findByText(label)).toBeOnTheScreen();
    expect(screen.getByText(/장소 이름으로 다시 검색하거나 나중에/)).toBeOnTheScreen();
    expect(screen.getByRole('button', { name: '나중에' })).toBeEnabled();
    await fireEvent.changeText(screen.getByLabelText('검색어'), '해운대 카페');
    await fireEvent.press(screen.getByRole('button', { name: '다시 검색' }));
    expect(searchShare).toHaveBeenCalledWith('share-1', { query: '해운대 카페' });
    expect(await screen.findByRole('radio', { name: '○○커피 1점' })).toBeOnTheScreen();
  });

  it('검색 중 저장을 잠그고 서버 오류가 나면 다시 검색하거나 나갈 수 있다', async () => {
    const response = Promise.withResolvers<ResolveResult>();
    jest
      .mocked(searchShare)
      .mockReturnValueOnce(response.promise)
      .mockResolvedValueOnce(resolved());
    await openPlaceConfirm();
    await choosePlace('○○커피 1점');
    await fireEvent.press(screen.getByRole('button', { name: '다시 검색' }));

    expect(screen.getByRole('button', { name: '이 장소로 저장' })).toBeDisabled();
    expect(confirmShare).not.toHaveBeenCalled();
    await act(() => response.reject(new ApiError('EXTERNAL_UNAVAILABLE', 'timeout', 503)));
    expect(await screen.findByRole('alert')).toHaveTextContent(/지금은 장소를 찾을 수 없어요/);
    expect(screen.getByRole('button', { name: '나중에' })).toBeEnabled();
    await fireEvent.press(screen.getByRole('button', { name: '다시 검색' }));
    expect(searchShare).toHaveBeenCalledTimes(2);
  });

  it('가려진 화면의 검색 응답은 복귀 후에도 표시하지 않는다', async () => {
    const response = Promise.withResolvers<ResolveResult>();
    jest.mocked(searchShare).mockReturnValueOnce(response.promise);
    await openPlaceConfirm();
    await fireEvent.press(await screen.findByRole('button', { name: '다시 검색' }));
    await testRouter.push('/shares/share-2');
    await act(() =>
      response.resolve(resolved({ query: '늦은 검색 결과', suggestions: [suggestion('9')] })),
    );

    expect(screen).toHavePathname('/shares/share-2');
    await testRouter.back('/shares/share-1');
    expect(screen.getByRole('radio', { name: '○○커피 1점' })).toBeOnTheScreen();
    expect(screen.queryByText('○○커피 9점')).toBeNull();
    expect(screen.getByRole('button', { name: '다시 검색' })).toBeEnabled();
  });

  it('저장 실패 시 다시 검색하거나 나중에 확인할 수 있다', async () => {
    jest.mocked(confirmShare).mockRejectedValueOnce(new ApiError('PLACE_NOT_FOUND', 'gone', 422));
    await openPlaceConfirm();
    await choosePlace('○○커피 1점');
    await fireEvent.press(screen.getByRole('button', { name: '이 장소로 저장' }));

    expect(await screen.findByRole('alert')).toHaveTextContent(/다시 검색해 주세요/);
    expect(screen.getByRole('button', { name: '다시 검색' })).toBeEnabled();
    await fireEvent.press(screen.getByRole('button', { name: '나중에' }));
    expect(screen).toHavePathname('/');
  });

  it('같은 라우트에서 shareId가 바뀌면 이전 저장 응답을 무시한다', async () => {
    const response = Promise.withResolvers<ConfirmShareResult>();
    jest.mocked(confirmShare).mockReturnValueOnce(response.promise);
    jest
      .mocked(resolveShare)
      .mockResolvedValueOnce(resolved())
      .mockResolvedValueOnce(
        resolved({ share_id: 'share-2', query: '센텀 카페', suggestions: [suggestion('7')] }),
      );
    await openPlaceConfirm();
    await choosePlace('○○커피 1점');
    await fireEvent.press(screen.getByRole('button', { name: '이 장소로 저장' }));
    await testRouter.setParams({ shareId: 'share-2' });

    expect(await screen.findByText('○○커피 7점')).toBeOnTheScreen();
    await act(() => response.resolve(created));
    expect(screen).toHavePathname('/shares/share-2');
    expect(screen.queryByText('후보에 저장했어요')).toBeNull();
    expect(screen.getByLabelText('검색어')).toHaveDisplayValue('센텀 카페');
  });

  it('해석 중 나중에를 누른 뒤 이전 응답이 새 화면을 덮어쓰지 않는다', async () => {
    const response = Promise.withResolvers<ResolveResult>();
    jest.mocked(resolveShare).mockReturnValueOnce(response.promise);
    await openPlaceConfirm();
    await fireEvent.press(screen.getByRole('button', { name: '나중에' }));
    await testRouter.push('/shares/share-2');
    await act(() => response.resolve(resolved({ suggestions: [suggestion('9')] })));

    expect(screen).toHavePathname('/shares/share-2');
    expect(await screen.findByText('○○커피 1점')).toBeOnTheScreen();
    expect(screen.queryByText('○○커피 9점')).toBeNull();
  });
});

describe('S6 장소 확인: AI로 다시 찾기 (FR-007, D25)', () => {
  const AI_FAILED = 'AI도 찾지 못했어요. 직접 검색해 주세요.';

  it('AI로 다시 찾는 동안 진행을 표시하고 버튼을 잠근 뒤, 찾으면 결과를 바꾼다', async () => {
    const response = Promise.withResolvers<ResolveResult>();
    jest
      .mocked(resolveShare)
      .mockResolvedValueOnce(resolved())
      .mockReturnValueOnce(response.promise);
    await openPlaceConfirm();
    await fireEvent.press(await screen.findByRole('button', { name: 'AI로 다시 찾기' }));

    expect(resolveShare).toHaveBeenLastCalledWith('share-1', 'ai');
    expect(screen.getByLabelText('AI로 다시 찾는 중')).toBeOnTheScreen();
    expect(screen.getByRole('button', { name: 'AI로 다시 찾기' })).toBeDisabled();
    expect(screen.getByRole('button', { name: '다시 검색' })).toBeDisabled();
    expect(screen.getByRole('button', { name: '나중에' })).toBeEnabled();
    await fireEvent.press(screen.getByRole('button', { name: 'AI로 다시 찾기' }));
    expect(resolveShare).toHaveBeenCalledTimes(2);

    await act(() =>
      response.resolve(
        resolved({
          query: '△△베이커리 광안점',
          clues: [{ name: '△△베이커리', branch: '광안점', region: null }],
          suggestions: [suggestion('7', { name: '△△베이커리 광안점' })],
        }),
      ),
    );

    expect(await screen.findByRole('radio', { name: '△△베이커리 광안점' })).toBeOnTheScreen();
    expect(screen.queryByText('○○커피 1점')).toBeNull();
    expect(screen.getByText('단서: △△베이커리 · 광안점')).toBeOnTheScreen();
    expect(screen.getByLabelText('검색어')).toHaveDisplayValue('△△베이커리 광안점');
    expect(screen.queryByLabelText('AI로 다시 찾는 중')).toBeNull();
    expect(screen.getByRole('button', { name: 'AI로 다시 찾기' })).toBeEnabled();
  });

  it('AI_NO_RESULT면 보던 결과와 고른 장소를 그대로 두고 직접 검색을 안내한다', async () => {
    jest
      .mocked(resolveShare)
      .mockResolvedValueOnce(resolved())
      .mockRejectedValueOnce(new ApiError('AI_NO_RESULT', '', 422));
    jest.mocked(searchShare).mockResolvedValueOnce(resolved({ suggestions: [suggestion('9')] }));
    await openPlaceConfirm();
    await choosePlace('○○커피 2점');
    await fireEvent.press(screen.getByRole('button', { name: 'AI로 다시 찾기' }));

    expect(await screen.findByRole('alert')).toHaveTextContent(AI_FAILED);
    expect(screen.getByText('인스타그램 링크에서 찾았어요')).toBeOnTheScreen();
    expect(screen.getByRole('radio', { name: '○○커피 1점' })).toBeOnTheScreen();
    expect(screen.getByRole('radio', { name: '○○커피 2점' })).toBeChecked();
    expect(screen.getByRole('button', { name: '이 장소로 저장' })).toBeEnabled();
    const input = screen.getByLabelText('검색어');
    expect(input).toHaveDisplayValue('○○커피 해운대점');

    await fireEvent.changeText(input, '○○커피 센텀점');
    await fireEvent.press(screen.getByRole('button', { name: '다시 검색' }));
    expect(searchShare).toHaveBeenCalledWith('share-1', { query: '○○커피 센텀점' });
    expect(await screen.findByRole('radio', { name: '○○커피 9점' })).toBeOnTheScreen();
    expect(screen.queryByText(AI_FAILED)).toBeNull();
  });

  it('결과가 없던 항목도 AI가 못 찾으면 그대로 두고 직접 검색을 안내한다', async () => {
    jest
      .mocked(resolveShare)
      .mockResolvedValueOnce(
        resolved({
          status: 'NEEDS_INPUT',
          query: null,
          clues: [],
          suggestions: [],
          fail_reason: 'NO_CLUE',
        }),
      )
      .mockRejectedValueOnce(new ApiError('AI_NO_RESULT', '', 422));
    await openPlaceConfirm();
    await fireEvent.press(await screen.findByRole('button', { name: 'AI로 다시 찾기' }));

    expect(await screen.findByRole('alert')).toHaveTextContent(AI_FAILED);
    expect(screen.getByText('장소를 찾지 못했어요')).toBeOnTheScreen();
    expect(screen.getByText('장소 단서를 찾지 못했어요.')).toBeOnTheScreen();
    expect(screen.getByLabelText('검색어')).toHaveDisplayValue('');
    expect(screen.getByRole('button', { name: '다시 검색' })).toBeEnabled();
  });

  it.each([
    ['서버에 닿지 못함', new ApiError('NETWORK_ERROR', 'offline', null)],
    ['외부 장애', new ApiError('EXTERNAL_UNAVAILABLE', '', 503)],
    ['서버 오류', new ApiError('INTERNAL_ERROR', '', 500)],
    ['계약 밖 응답', new ApiError('UNEXPECTED_RESPONSE', '', 502)],
  ])('%s도 보던 결과를 두고 직접 검색을 안내한다', async (_case, error) => {
    jest.mocked(resolveShare).mockResolvedValueOnce(resolved()).mockRejectedValueOnce(error);
    await openPlaceConfirm();
    await fireEvent.press(await screen.findByRole('button', { name: 'AI로 다시 찾기' }));

    expect(await screen.findByRole('alert')).toHaveTextContent(AI_FAILED);
    expect(screen.getByRole('radio', { name: '○○커피 2점' })).toBeOnTheScreen();
    expect(screen.getByRole('button', { name: '다시 검색' })).toBeEnabled();
  });

  it('응답이 제한 시간 안에 오지 않으면 직접 검색을 안내하고 늦은 응답은 반영하지 않는다 (NFR-001)', async () => {
    const response = Promise.withResolvers<ResolveResult>();
    jest
      .mocked(resolveShare)
      .mockResolvedValueOnce(resolved())
      .mockReturnValueOnce(response.promise);
    await openPlaceConfirm();
    const aiButton = await screen.findByRole('button', { name: 'AI로 다시 찾기' });
    jest.useFakeTimers();
    try {
      await fireEvent.press(aiButton);
      await act(() => jest.advanceTimersByTime(AI_WAIT_MS - 1));
      expect(screen.getByLabelText('AI로 다시 찾는 중')).toBeOnTheScreen();

      await act(() => jest.advanceTimersByTime(1));
      expect(screen.getByRole('alert')).toHaveTextContent(AI_FAILED);
      expect(screen.queryByLabelText('AI로 다시 찾는 중')).toBeNull();
      expect(screen.getByRole('button', { name: '다시 검색' })).toBeEnabled();
    } finally {
      jest.useRealTimers();
    }

    await act(() => response.resolve(resolved({ suggestions: [suggestion('9')] })));
    expect(screen.getByRole('radio', { name: '○○커피 1점' })).toBeOnTheScreen();
    expect(screen.queryByText('○○커피 9점')).toBeNull();
    expect(screen.getByRole('alert')).toHaveTextContent(AI_FAILED);
  });

  it('호출 한도에 걸리면 Retry-After만큼 기다리라고 안내하고 보던 결과를 둔다', async () => {
    jest
      .mocked(resolveShare)
      .mockResolvedValueOnce(resolved())
      .mockRejectedValueOnce(new ApiError('RATE_LIMITED', '', 429, null, 20));
    await openPlaceConfirm();
    await fireEvent.press(await screen.findByRole('button', { name: 'AI로 다시 찾기' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('20초 뒤에 다시 시도해 주세요.');
    expect(screen.getByRole('radio', { name: '○○커피 1점' })).toBeOnTheScreen();
  });

  it.each([
    [
      '인증이 끝내 실패하면(UNAUTHORIZED)',
      new ApiError('UNAUTHORIZED', '', 401),
      '다시 시작해 주세요.',
    ],
    [
      '입력값 오류면(INVALID_INPUT)',
      new ApiError('INVALID_INPUT', '', 422),
      '입력값을 확인해 주세요.',
    ],
  ])(
    '%s AI 실패가 아니라 공통 안내를 보여 주고 보던 결과를 둔다 (D48)',
    async (_case, error, guidance) => {
      jest.mocked(resolveShare).mockResolvedValueOnce(resolved()).mockRejectedValueOnce(error);
      await openPlaceConfirm();
      await fireEvent.press(await screen.findByRole('button', { name: 'AI로 다시 찾기' }));

      expect(await screen.findByRole('alert')).toHaveTextContent(guidance);
      expect(screen.queryByText(AI_FAILED)).toBeNull();
      expect(screen.getByRole('radio', { name: '○○커피 1점' })).toBeOnTheScreen();
    },
  );

  it('AI 실패 안내 뒤 빈 검색어로 다시 검색하면 검색어 안내만 남긴다', async () => {
    jest
      .mocked(resolveShare)
      .mockResolvedValueOnce(resolved())
      .mockRejectedValueOnce(new ApiError('AI_NO_RESULT', '', 422));
    await openPlaceConfirm();
    await fireEvent.press(await screen.findByRole('button', { name: 'AI로 다시 찾기' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(AI_FAILED);

    await fireEvent.changeText(screen.getByLabelText('검색어'), '  ');
    await fireEvent.press(screen.getByRole('button', { name: '다시 검색' }));

    expect(screen.getAllByRole('alert')).toHaveLength(1);
    expect(screen.queryByText(AI_FAILED)).toBeNull();
    expect(searchShare).not.toHaveBeenCalled();
  });

  it('AI 재해석 중 화면을 떠나면 제한 시간 타이머를 지워 복귀 뒤에도 실패를 안내하지 않는다', async () => {
    const response = Promise.withResolvers<ResolveResult>();
    jest
      .mocked(resolveShare)
      .mockResolvedValueOnce(resolved())
      .mockReturnValueOnce(response.promise);
    await openPlaceConfirm();
    const aiButton = await screen.findByRole('button', { name: 'AI로 다시 찾기' });
    jest.useFakeTimers();
    const setTimeoutSpy = jest.spyOn(globalThis, 'setTimeout');
    const clearTimeoutSpy = jest.spyOn(globalThis, 'clearTimeout');
    try {
      await fireEvent.press(aiButton);
      const index = setTimeoutSpy.mock.calls.findIndex(([, ms]) => ms === AI_WAIT_MS);
      const aiTimer = setTimeoutSpy.mock.results[index].value as unknown;
      expect(clearTimeoutSpy).not.toHaveBeenCalledWith(aiTimer);

      await testRouter.push('/');
      expect(clearTimeoutSpy).toHaveBeenCalledWith(aiTimer);
      await act(() => jest.advanceTimersByTime(AI_WAIT_MS));
      await testRouter.back();
      await act(() => jest.advanceTimersByTime(AI_WAIT_MS));
    } finally {
      setTimeoutSpy.mockRestore();
      clearTimeoutSpy.mockRestore();
      jest.useRealTimers();
    }

    expect(await screen.findByRole('radio', { name: '○○커피 1점' })).toBeOnTheScreen();
    expect(screen.queryByRole('alert')).toBeNull();
    expect(screen.getByRole('button', { name: 'AI로 다시 찾기' })).toBeEnabled();
  });

  it('다시 해도 안 되는 오류면 돌아가기만 둔다', async () => {
    jest
      .mocked(resolveShare)
      .mockResolvedValueOnce(resolved())
      .mockRejectedValueOnce(new ApiError('INVALID_STATE', '', 409));
    await openPlaceConfirm();
    await fireEvent.press(await screen.findByRole('button', { name: 'AI로 다시 찾기' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('이미 처리된 항목이에요.');
    expect(screen.queryByRole('button', { name: 'AI로 다시 찾기' })).toBeNull();
    expect(screen.getByRole('button', { name: '돌아가기' })).toBeOnTheScreen();
  });

  it('한 프레임 안에 AI로 다시 찾기 뒤 다시 검색·저장을 눌러도 AI 재해석만 진행한다', async () => {
    const response = Promise.withResolvers<ResolveResult>();
    jest
      .mocked(resolveShare)
      .mockResolvedValueOnce(resolved())
      .mockReturnValueOnce(response.promise);
    await openPlaceConfirm();
    await choosePlace('○○커피 1점');

    await pressInOneFrame(
      screen.getByRole('button', { name: 'AI로 다시 찾기' }),
      screen.getByRole('button', { name: 'AI로 다시 찾기' }),
      screen.getByRole('button', { name: '다시 검색' }),
      screen.getByRole('button', { name: '이 장소로 저장' }),
    );
    await act(() => response.resolve(resolved({ suggestions: [suggestion('9')] })));

    expect(resolveShare).toHaveBeenCalledTimes(2);
    expect(searchShare).not.toHaveBeenCalled();
    expect(confirmShare).not.toHaveBeenCalled();
    expect(await screen.findByRole('radio', { name: '○○커피 9점' })).toBeOnTheScreen();
  });

  it('가려진 화면의 AI 응답은 복귀 후에도 표시하지 않는다', async () => {
    const response = Promise.withResolvers<ResolveResult>();
    jest
      .mocked(resolveShare)
      .mockResolvedValueOnce(resolved())
      .mockReturnValueOnce(response.promise);
    await openPlaceConfirm();
    await fireEvent.press(await screen.findByRole('button', { name: 'AI로 다시 찾기' }));
    await testRouter.push('/');
    await act(() => response.resolve(resolved({ suggestions: [suggestion('9')] })));
    await testRouter.back();

    expect(await screen.findByRole('radio', { name: '○○커피 1점' })).toBeOnTheScreen();
    expect(screen.queryByText('○○커피 9점')).toBeNull();
    expect(screen.getByRole('button', { name: 'AI로 다시 찾기' })).toBeEnabled();
  });
});
