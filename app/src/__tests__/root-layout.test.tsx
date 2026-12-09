import { useFonts } from 'expo-font';
import { Stack } from 'expo-router';
import { renderRouter, screen, waitFor } from 'expo-router/testing-library';
import * as SplashScreen from 'expo-splash-screen';
import { Text } from 'react-native';
import type { ReactTestRendererJSON } from 'react-test-renderer';

import RootLayout from '@/app/_layout';
import { getDeviceToken } from '@/auth/device-token';
import { fakeFetch, jsonResponse, requestLines } from '@/test-utils/fake-fetch';
import { items } from '@/test-utils/fake-secure-store';

jest.mock('expo-secure-store', () => jest.requireActual('@/test-utils/fake-secure-store'));
jest.mock('expo-file-system', () => jest.requireActual('@/test-utils/fake-file-system'));
// iOS 26의 Liquid Glass를 쓸 수 있는 기기로 가정한다. 헤더 테스트의 실패 조건이 jest-expo 기본 목 값에 기대지 않게 한다.
jest.mock('expo-glass-effect', () => ({
  ...jest.requireActual('expo-glass-effect'),
  isLiquidGlassAvailable: () => true,
}));

// 글꼴을 불러오는 중, 다 불러옴, 실패의 세 경우를 테스트가 정한다. 기본은 다 불러온 상태다.
jest.mock('expo-font', () => ({
  ...jest.requireActual('expo-font'),
  useFonts: jest.fn(),
}));
jest.mock('expo-splash-screen', () => ({
  preventAutoHideAsync: jest.fn(async () => true),
  hideAsync: jest.fn(async () => undefined),
}));

const BASE_URL = 'https://api.test';
process.env.EXPO_PUBLIC_API_BASE_URL = BASE_URL;

beforeEach(() => {
  jest.mocked(useFonts).mockReturnValue([true, null]);
  jest.mocked(SplashScreen.hideAsync).mockClear();
});

afterEach(() => {
  jest.restoreAllMocks();
});

type RenderedNode = ReactTestRendererJSON | ReactTestRendererJSON[] | null;

/** 렌더링된 트리에서 네이티브 헤더 설정(RNSScreenStackHeaderConfig)의 props를 찾는다. */
function headerConfigProps(node: RenderedNode): Record<string, unknown> | undefined {
  if (node === null) return undefined;
  if (Array.isArray(node)) {
    for (const child of node) {
      const found = headerConfigProps(child);
      if (found) return found;
    }
    return undefined;
  }
  if (node.type === 'RNSScreenStackHeaderConfig') return node.props;
  return headerConfigProps((node.children ?? []).filter((child) => typeof child !== 'string'));
}

describe('앱 레이아웃', () => {
  it('앱을 처음 열면 기기를 등록하고 토큰을 보안 저장소에 둔다', async () => {
    const requests = fakeFetch(BASE_URL, {
      'POST /v1/devices': [jsonResponse(201, { user_id: 'user-1', device_token: 'token-1' })],
    });

    await renderRouter({ _layout: RootLayout, index: () => <Text>첫 화면</Text> });

    expect(screen.getByText('첫 화면')).toBeOnTheScreen();
    await waitFor(() => expect(requestLines(requests)).toEqual(['POST /v1/devices']));
    await expect(getDeviceToken()).resolves.toBe('token-1');
    expect([...items.values()]).toEqual([expect.stringMatching(/:token-1$/)]);
    expect(requestLines(requests)).toEqual(['POST /v1/devices']);
  });

  it('헤더를 켠 화면은 불투명 헤더라 본문이 헤더 아래에 가려지지 않는다', async () => {
    fakeFetch(BASE_URL, {
      'POST /v1/devices': [jsonResponse(201, { user_id: 'user-1', device_token: 'token-1' })],
    });

    await renderRouter({
      _layout: RootLayout,
      index: () => (
        <>
          <Stack.Screen options={{ headerShown: true, title: '여행방' }} />
          <Text>첫 화면</Text>
        </>
      ),
    });

    // iOS 26의 Liquid Glass 헤더는 기본이 반투명이라 본문이 헤더 밑에서 시작한다(Q-04 E2E에서 발견).
    // 불투명 헤더여야 react-native-screens가 본문을 헤더 아래로 내린다.
    expect(headerConfigProps(screen.toJSON())).toEqual(
      expect.objectContaining({ hidden: false, title: '여행방', translucent: false }),
    );
  });
});

describe('앱 레이아웃의 글꼴 불러오기', () => {
  const routes = {
    _layout: RootLayout,
    index: () => (
      <>
        <Stack.Screen options={{ headerShown: true, title: '여행방' }} />
        <Text>첫 화면</Text>
      </>
    ),
  };

  beforeEach(() => {
    fakeFetch(BASE_URL, {
      'POST /v1/devices': [jsonResponse(201, { user_id: 'user-1', device_token: 'token-1' })],
    });
  });

  it('글꼴을 불러오는 동안에는 화면을 그리지 않고 스플래시를 그대로 둔다', async () => {
    jest.mocked(useFonts).mockReturnValue([false, null]);

    await renderRouter(routes);

    expect(screen.queryByText('첫 화면')).toBeNull();
    expect(headerConfigProps(screen.toJSON())).toBeUndefined();
    expect(SplashScreen.hideAsync).not.toHaveBeenCalled();
  });

  it('글꼴을 다 불러오면 화면을 열고 스플래시를 닫는다', async () => {
    jest.mocked(useFonts).mockReturnValue([true, null]);

    await renderRouter(routes);

    expect(screen.getByText('첫 화면')).toBeOnTheScreen();
    expect(SplashScreen.hideAsync).toHaveBeenCalledTimes(1);
  });

  it('글꼴을 불러오지 못해도 시스템 글꼴로 화면과 헤더를 열고 스플래시를 닫는다', async () => {
    jest.mocked(useFonts).mockReturnValue([false, new Error('글꼴 파일을 읽지 못함')]);

    await renderRouter(routes);

    expect(screen.getByText('첫 화면')).toBeOnTheScreen();
    expect(headerConfigProps(screen.toJSON())).toEqual(
      expect.objectContaining({ hidden: false, title: '여행방', translucent: false }),
    );
    expect(SplashScreen.hideAsync).toHaveBeenCalledTimes(1);
  });
});
