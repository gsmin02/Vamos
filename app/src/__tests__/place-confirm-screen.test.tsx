import { act, fireEvent, renderRouter, screen, testRouter } from 'expo-router/testing-library';
import { Text } from 'react-native';

import { resolveShare, searchShare } from '@/api/endpoints';
import { ApiError } from '@/api/errors';
import type { PlaceSuggestion, ResolveResult } from '@/api/types';
import PlaceConfirmScreen from '@/app/shares/[shareId]';

jest.mock('@/api/endpoints', () => ({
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

async function openPlaceConfirm(shareId = 'share-1') {
  await renderRouter(
    { index: () => <Text>목록</Text>, 'shares/[shareId]': PlaceConfirmScreen },
    { initialUrl: '/' },
  );
  await testRouter.push(`/shares/${shareId}`);
}

beforeEach(() => {
  jest.resetAllMocks();
  jest.mocked(resolveShare).mockResolvedValue(resolved());
});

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
    await fireEvent.press(screen.getByRole('button', { name: '다시 시도' }));
    expect(await screen.findByText('○○커피 1점')).toBeOnTheScreen();
    expect(resolveShare).toHaveBeenCalledTimes(2);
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
