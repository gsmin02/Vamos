import { act, fireEvent, renderRouter, screen, testRouter } from 'expo-router/testing-library';
import { Text } from 'react-native';

import { resolveShare } from '@/api/endpoints';
import { ApiError } from '@/api/errors';
import type { PlaceSuggestion, ResolveResult } from '@/api/types';
import PlaceConfirmScreen from '@/app/shares/[shareId]';

jest.mock('@/api/endpoints', () => ({
  resolveShare: jest.fn(),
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
