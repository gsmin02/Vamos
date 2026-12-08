import { Stack } from 'expo-router';
import { renderRouter, screen, waitFor } from 'expo-router/testing-library';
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

const BASE_URL = 'https://api.test';
process.env.EXPO_PUBLIC_API_BASE_URL = BASE_URL;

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
