import { File, Paths } from 'expo-file-system';
import { launchImageLibraryAsync, type ImagePickerResult } from 'expo-image-picker';
import { Stack } from 'expo-router';
import { act, fireEvent, renderRouter, screen, testRouter } from 'expo-router/testing-library';
import { AppState } from 'react-native';

import { uploadScreenshot } from '@/api/endpoints';
import { ApiError } from '@/api/errors';
import type { ResolveResult } from '@/api/types';
import ShareScreen from '@/app/share';
import PlaceConfirmScreen from '@/app/shares/[shareId]';
import { getDeviceToken } from '@/auth/device-token';
import { SCREENSHOT_MAX_BYTES } from '@/share/screenshot';
import { fakeFetch, jsonResponse, requestLines } from '@/test-utils/fake-fetch';

jest.mock('expo-secure-store', () => jest.requireActual('@/test-utils/fake-secure-store'));
jest.mock('expo-file-system', () => jest.requireActual('@/test-utils/fake-file-system'));
jest.mock('expo-sharing', () => ({ getSharedPayloads: () => [], clearSharedPayloads() {} }));
jest.mock('expo-network', () => ({ addNetworkStateListener: () => ({ remove() {} }) }));
jest.mock('expo-image-picker', () => ({ launchImageLibraryAsync: jest.fn() }));
// 업로드 요청의 multipart 본문은 api-endpoints.test.ts가 확인한다. 여기서는 화면 처리만 본다.
jest.mock('@/api/endpoints', () => ({
  ...jest.requireActual('@/api/endpoints'),
  uploadScreenshot: jest.fn(),
}));

const BASE_URL = 'https://api.test';
process.env.EXPO_PUBLIC_API_BASE_URL = BASE_URL;

const TRIPS = 'GET /v1/trips';
const TRIP_ID = '00000000-0000-4000-8000-000000000001';
const SHARE_ID = '00000000-0000-4000-8000-000000000002';
const IMAGE_URI = 'file:///cache/ImagePicker/screenshot.png';
const IMAGE_GUIDANCE = '이미지는 JPG·PNG 10MB 이하만 올릴 수 있어요.';
const UNAVAILABLE =
  '스크린샷의 글자를 읽지 못했어요. 같은 이미지를 다시 올리거나 장소명을 입력해 주세요.';

const TRIP = {
  trip_id: TRIP_ID,
  name: '부산 2박 3일',
  region_name: '부산',
  start_date: null,
  end_date: null,
  my_role: 'HOST',
  member_count: 2,
  candidate_count: 0,
  unresolved_count: 0,
  created_at: '2026-12-01T10:00:00Z',
};

function resolveResult(overrides: Partial<ResolveResult> = {}): ResolveResult {
  return {
    share_id: SHARE_ID,
    status: 'NEEDS_CONFIRMATION',
    source_type: 'SCREENSHOT',
    query: '○○커피 해운대점',
    clues: [{ name: '○○커피', branch: '해운대점', region: null }],
    suggestions: [
      {
        provider: 'KAKAO',
        provider_place_id: '12345678',
        name: '○○커피 해운대점',
        address: '부산 해운대구 ○○동 00-0',
        road_address: '부산 해운대구 ○○로 00',
        lat: 35.158,
        lng: 129.16,
        category_group_code: 'CE7',
        category_hint: ['CAFE'],
        place_url: 'https://place.map.kakao.com/12345678',
      },
    ],
    fail_reason: null,
    ...overrides,
  };
}

const NO_CLUE = resolveResult({
  status: 'NEEDS_INPUT',
  query: null,
  clues: [],
  suggestions: [],
  fail_reason: 'NO_CLUE',
});

const OTHER_TRIP = {
  ...TRIP,
  trip_id: '00000000-0000-4000-8000-000000000009',
  name: '제주 3박 4일',
  region_name: '제주',
};

function picked(asset: { mimeType?: string; fileSize?: number } = {}): ImagePickerResult {
  return {
    canceled: false,
    assets: [
      {
        uri: IMAGE_URI,
        width: 1170,
        height: 2532,
        mimeType: 'image/png',
        fileSize: 1_200_000,
        ...asset,
      },
    ],
  };
}

beforeAll(async () => {
  fakeFetch(BASE_URL, {
    'POST /v1/devices': [jsonResponse(201, { user_id: 'user-1', device_token: 'device-token-1' })],
  });
  await getDeviceToken();
});

beforeEach(() => {
  jest.mocked(launchImageLibraryAsync).mockReset().mockResolvedValue(picked());
  jest.mocked(uploadScreenshot).mockReset().mockResolvedValue(resolveResult());
  AppState.currentState = 'active';
  new File(Paths.document, 'vamos.share-outbox.json').writeSync('[]');
});

afterEach(() => {
  jest.restoreAllMocks();
});

async function renderShareScreen(initialUrl = `/share?tripId=${TRIP_ID}`, trips = [TRIP]) {
  const requests = fakeFetch(BASE_URL, {
    [TRIPS]: [jsonResponse(200, { trips })],
    [`POST /v1/shares/${SHARE_ID}/resolve`]: [jsonResponse(200, NO_CLUE)],
  });
  await renderRouter(
    {
      _layout: () => <Stack />,
      share: ShareScreen,
      'shares/[shareId]': PlaceConfirmScreen,
    },
    { initialUrl },
  );
  await screen.findByRole('radio', { name: TRIP.name });
  return requests;
}

function chooseButton() {
  return screen.getByRole('button', { name: '스크린샷 고르기' });
}

/** 업로드에 넘긴 이미지. 고른 uri로 만든 expo-file-system의 File이다. */
function uploadedImages() {
  return jest.mocked(uploadScreenshot).mock.calls.map(([tripId, image]) => ({
    tripId,
    uri: (image as unknown as { uri: string }).uri,
  }));
}

describe('S5 스크린샷 올리기 (FR-008, US-06)', () => {
  it('이미지 형식·용량을 안내하고, 여행방을 골라야 올릴 수 있다', async () => {
    await renderShareScreen('/share');

    expect(
      screen.getByText('장소명이 보이는 JPG·PNG 이미지(10MB 이하)를 올려 주세요.'),
    ).toBeOnTheScreen();
    expect(chooseButton()).toBeDisabled();

    await fireEvent.press(screen.getByRole('radio', { name: TRIP.name }));
    expect(chooseButton()).toBeEnabled();
  });

  it('글자를 읽는 동안 진행을 표시하고, 찾으면 S6 장소 확인으로 이어 간다', async () => {
    const response = Promise.withResolvers<ResolveResult>();
    jest.mocked(uploadScreenshot).mockReturnValueOnce(response.promise);
    await renderShareScreen();
    await fireEvent.press(chooseButton());

    expect(launchImageLibraryAsync).toHaveBeenCalledWith({ mediaTypes: ['images'] });
    expect(uploadedImages()).toEqual([{ tripId: TRIP_ID, uri: IMAGE_URI }]);
    expect(screen.getByLabelText('스크린샷을 읽는 중')).toBeOnTheScreen();
    expect(chooseButton()).toBeDisabled();

    await act(() => response.resolve(resolveResult()));

    expect(screen).toHavePathname(`/shares/${SHARE_ID}`);
    await testRouter.back();
    expect(await screen.findByText('스크린샷을 저장했어요.')).toBeOnTheScreen();
    await fireEvent.press(screen.getByRole('button', { name: '장소 확인하기' }));
    expect(screen).toHavePathname(`/shares/${SHARE_ID}`);
  });

  it('글자나 단서가 없으면(NO_CLUE) S6에서 장소 이름으로 직접 검색하게 안내한다 (D27)', async () => {
    jest.mocked(uploadScreenshot).mockResolvedValueOnce(NO_CLUE);
    const requests = await renderShareScreen();
    await fireEvent.press(chooseButton());

    expect(screen).toHavePathname(`/shares/${SHARE_ID}`);
    expect(await screen.findByText('장소를 찾지 못했어요')).toBeOnTheScreen();
    expect(screen.getByText('장소 단서를 찾지 못했어요.')).toBeOnTheScreen();
    expect(screen.getByText(/장소 이름으로 다시 검색하거나/)).toBeOnTheScreen();
    expect(screen.getByLabelText('검색어')).toHaveDisplayValue('');
    expect(requestLines(requests)).toContain(`POST /v1/shares/${SHARE_ID}/resolve`);

    await testRouter.back();
    expect(
      await screen.findByText(
        '스크린샷에서 글자나 장소 단서를 찾지 못했어요. 장소 확인에서 장소 이름으로 직접 검색해 주세요.',
      ),
    ).toBeOnTheScreen();
    await fireEvent.press(screen.getByRole('button', { name: '직접 검색하기' }));
    expect(screen).toHavePathname(`/shares/${SHARE_ID}`);
  });

  it.each([
    ['형식이 JPG·PNG가 아니면', { mimeType: 'image/heic' }],
    ['10MB를 넘으면', { fileSize: SCREENSHOT_MAX_BYTES + 1 }],
  ])('%s 올리지 않고 형식·용량을 안내한다', async (_case, asset) => {
    jest.mocked(launchImageLibraryAsync).mockResolvedValueOnce(picked(asset));
    await renderShareScreen();
    await fireEvent.press(chooseButton());

    expect(await screen.findByRole('alert')).toHaveTextContent(IMAGE_GUIDANCE);
    expect(uploadScreenshot).not.toHaveBeenCalled();
    expect(screen.queryByRole('button', { name: '같은 이미지 다시 올리기' })).toBeNull();
    expect(chooseButton()).toBeEnabled();
  });

  it.each([
    ['정확히 10MB인 JPG', { mimeType: 'image/jpeg', fileSize: SCREENSHOT_MAX_BYTES }],
    ['형식과 용량을 알 수 없는 이미지', { mimeType: undefined, fileSize: undefined }],
  ])('%s는 올려 서버가 검사하게 한다', async (_case, asset) => {
    jest.mocked(launchImageLibraryAsync).mockResolvedValueOnce(picked(asset));
    await renderShareScreen();
    await fireEvent.press(chooseButton());

    expect(uploadedImages()).toHaveLength(1);
    expect(screen).toHavePathname(`/shares/${SHARE_ID}`);
  });

  it('서버가 이미지를 거절하면(INVALID_IMAGE) 형식·용량을 안내하고 다른 이미지를 고르게 한다', async () => {
    jest
      .mocked(uploadScreenshot)
      .mockRejectedValueOnce(new ApiError('INVALID_IMAGE', '', 422, 'image'));
    await renderShareScreen();
    await fireEvent.press(chooseButton());

    expect(await screen.findByRole('alert')).toHaveTextContent(IMAGE_GUIDANCE);
    expect(screen.queryByRole('button', { name: '같은 이미지 다시 올리기' })).toBeNull();
    expect(screen).toHavePathname('/share');
  });

  it('글자 인식 장애(503)면 같은 이미지를 다시 올리거나 장소명을 입력하게 안내한다 (D27)', async () => {
    jest
      .mocked(uploadScreenshot)
      .mockRejectedValueOnce(new ApiError('EXTERNAL_UNAVAILABLE', '', 503))
      .mockResolvedValueOnce(resolveResult());
    await renderShareScreen();
    await fireEvent.press(chooseButton());

    expect(await screen.findByRole('alert')).toHaveTextContent(UNAVAILABLE);
    expect(screen).toHavePathname('/share');

    await fireEvent.press(screen.getByRole('button', { name: '같은 이미지 다시 올리기' }));

    expect(launchImageLibraryAsync).toHaveBeenCalledTimes(1);
    expect(uploadedImages()).toEqual([
      { tripId: TRIP_ID, uri: IMAGE_URI },
      { tripId: TRIP_ID, uri: IMAGE_URI },
    ]);
    expect(jest.mocked(uploadScreenshot).mock.calls[1][1]).toBe(
      jest.mocked(uploadScreenshot).mock.calls[0][1],
    );
    expect(screen).toHavePathname(`/shares/${SHARE_ID}`);
  });

  it('글자 인식 장애 뒤 장소명 입력하기를 누르면 장소명 탭으로 옮긴다', async () => {
    jest
      .mocked(uploadScreenshot)
      .mockRejectedValueOnce(new ApiError('EXTERNAL_UNAVAILABLE', '', 503));
    await renderShareScreen();
    await fireEvent.press(chooseButton());
    await fireEvent.press(await screen.findByRole('button', { name: '장소명 입력하기' }));

    expect(screen.getByRole('tab', { name: '장소명' })).toBeSelected();
    expect(screen.getByLabelText('장소명')).toBeOnTheScreen();
    expect(screen.queryByText(UNAVAILABLE)).toBeNull();
  });

  it('서버에 닿지 못하면 연결을 안내하고 같은 이미지를 다시 올릴 수 있다', async () => {
    jest
      .mocked(uploadScreenshot)
      .mockRejectedValueOnce(new ApiError('NETWORK_ERROR', 'offline', null));
    await renderShareScreen();
    await fireEvent.press(chooseButton());

    expect(await screen.findByRole('alert')).toHaveTextContent(/서버에 연결하지 못했어요/);
    expect(screen.getByRole('button', { name: '같은 이미지 다시 올리기' })).toBeEnabled();
    expect(screen.queryByRole('button', { name: '장소명 입력하기' })).toBeNull();
  });

  it('호출 한도에 걸리면 Retry-After만큼 기다리라고 안내한다', async () => {
    jest
      .mocked(uploadScreenshot)
      .mockRejectedValueOnce(new ApiError('RATE_LIMITED', '', 429, null, 15));
    await renderShareScreen();
    await fireEvent.press(chooseButton());

    expect(await screen.findByRole('alert')).toHaveTextContent('15초 뒤에 다시 시도해 주세요.');
    expect(screen.getByRole('button', { name: '같은 이미지 다시 올리기' })).toBeEnabled();
    expect(screen.queryByRole('button', { name: '장소명 입력하기' })).toBeNull();
  });

  it.each([
    ['여행방이 없으면(NOT_FOUND)', new ApiError('NOT_FOUND', '', 404), '찾을 수 없어요.'],
    [
      '여행방 멤버가 아니면(NOT_A_MEMBER)',
      new ApiError('NOT_A_MEMBER', '', 403),
      '여행방 멤버만 볼 수 있어요. 방장에게 초대 링크를 요청해 주세요.',
    ],
  ])('%s 안내하고 같은 이미지 다시 올리기를 두지 않는다 (D49)', async (_case, error, guidance) => {
    jest.mocked(uploadScreenshot).mockRejectedValueOnce(error);
    await renderShareScreen();
    await fireEvent.press(chooseButton());

    expect(await screen.findByRole('alert')).toHaveTextContent(guidance);
    expect(screen.queryByRole('button', { name: '같은 이미지 다시 올리기' })).toBeNull();
    expect(screen.queryByRole('button', { name: '장소명 입력하기' })).toBeNull();
    expect(screen).toHavePathname('/share');
  });

  it('이미지 고르기를 취소하면 아무것도 올리지 않는다', async () => {
    jest.mocked(launchImageLibraryAsync).mockResolvedValueOnce({ canceled: true, assets: null });
    await renderShareScreen();
    await fireEvent.press(chooseButton());

    expect(uploadScreenshot).not.toHaveBeenCalled();
    expect(screen.queryByRole('alert')).toBeNull();
    expect(chooseButton()).toBeEnabled();
  });

  it('이미지를 열지 못하면 다시 시도하게 안내한다', async () => {
    jest.mocked(launchImageLibraryAsync).mockRejectedValueOnce(new Error('picker failed'));
    await renderShareScreen();
    await fireEvent.press(chooseButton());

    expect(await screen.findByRole('alert')).toHaveTextContent(
      '이미지를 열지 못했어요. 다시 시도해 주세요.',
    );
    expect(uploadScreenshot).not.toHaveBeenCalled();
  });

  it('한 프레임 안에 두 번 눌러도 피커를 한 번만 연다', async () => {
    await renderShareScreen();
    const button = chooseButton();
    type Fiber = { memoizedProps?: { onPress?: unknown }; return: Fiber | null };
    let fiber = button.unstable_fiber as Fiber | null;
    while (fiber && typeof fiber.memoizedProps?.onPress !== 'function') fiber = fiber.return;
    const onPress = fiber?.memoizedProps?.onPress as () => void;
    await act(() => {
      onPress();
      onPress();
    });

    expect(launchImageLibraryAsync).toHaveBeenCalledTimes(1);
    expect(uploadScreenshot).toHaveBeenCalledTimes(1);
  });

  it('화면을 떠난 뒤 받은 응답이면 S6로 옮기지 않고 저장했다고만 알린다', async () => {
    const response = Promise.withResolvers<ResolveResult>();
    jest.mocked(uploadScreenshot).mockReturnValueOnce(response.promise);
    await renderShareScreen();
    await fireEvent.press(chooseButton());
    await testRouter.push(`/shares/${SHARE_ID}`);
    await testRouter.back();
    await act(() => response.resolve(resolveResult()));

    expect(screen).toHavePathname('/share');
    expect(await screen.findByText('스크린샷을 저장했어요.')).toBeOnTheScreen();
  });

  it('다른 화면에 머무는 동안 응답이 와도 그 화면을 유지하고, 돌아오면 저장했다고 알린다', async () => {
    const OTHER_SHARE = '00000000-0000-4000-8000-000000000003';
    const response = Promise.withResolvers<ResolveResult>();
    jest.mocked(uploadScreenshot).mockReturnValueOnce(response.promise);
    await renderShareScreen();
    await fireEvent.press(chooseButton());
    await testRouter.push(`/shares/${OTHER_SHARE}`);
    await act(() => response.resolve(resolveResult()));

    expect(screen).toHavePathname(`/shares/${OTHER_SHARE}`);
    await testRouter.back();
    expect(screen).toHavePathname('/share');
    expect(await screen.findByText('스크린샷을 저장했어요.')).toBeOnTheScreen();
  });

  describe('여행방을 바꾸면 이전 여행방의 업로드 상태를 지운다', () => {
    function retryButton() {
      return screen.queryByRole('button', { name: '같은 이미지 다시 올리기' });
    }

    it('실패 안내와 다시 올릴 이미지를 지우고, 원래 여행방으로 돌아와도 되살리지 않는다', async () => {
      jest
        .mocked(uploadScreenshot)
        .mockRejectedValueOnce(new ApiError('EXTERNAL_UNAVAILABLE', '', 503));
      await renderShareScreen(undefined, [TRIP, OTHER_TRIP]);
      await fireEvent.press(chooseButton());
      expect(await screen.findByRole('alert')).toHaveTextContent(UNAVAILABLE);

      await fireEvent.press(screen.getByRole('radio', { name: OTHER_TRIP.name }));
      expect(screen.queryByText(UNAVAILABLE)).toBeNull();
      expect(retryButton()).toBeNull();
      expect(screen.queryByRole('button', { name: '장소명 입력하기' })).toBeNull();

      await fireEvent.press(screen.getByRole('radio', { name: TRIP.name }));
      expect(screen.queryByText(UNAVAILABLE)).toBeNull();
      expect(retryButton()).toBeNull();
      expect(uploadScreenshot).toHaveBeenCalledTimes(1);
    });

    it('저장 카드를 지운다', async () => {
      await renderShareScreen(undefined, [TRIP, OTHER_TRIP]);
      await fireEvent.press(chooseButton());
      await testRouter.back();
      expect(await screen.findByText('스크린샷을 저장했어요.')).toBeOnTheScreen();

      await fireEvent.press(screen.getByRole('radio', { name: OTHER_TRIP.name }));
      expect(screen.queryByText('스크린샷을 저장했어요.')).toBeNull();
    });

    it('올리는 동안 바꿨다면 이전 여행방의 실패를 새 여행방에 보여 주지 않는다', async () => {
      const response = Promise.withResolvers<ResolveResult>();
      jest.mocked(uploadScreenshot).mockReturnValueOnce(response.promise);
      await renderShareScreen(undefined, [TRIP, OTHER_TRIP]);
      await fireEvent.press(chooseButton());
      await fireEvent.press(screen.getByRole('radio', { name: OTHER_TRIP.name }));
      await act(() => response.reject(new ApiError('EXTERNAL_UNAVAILABLE', '', 503)));

      expect(screen.queryByText(UNAVAILABLE)).toBeNull();
      expect(retryButton()).toBeNull();
      expect(chooseButton()).toBeEnabled();
      expect(uploadedImages()).toEqual([{ tripId: TRIP_ID, uri: IMAGE_URI }]);
    });
  });
});
