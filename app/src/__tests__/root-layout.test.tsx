import { renderRouter, screen, waitFor } from 'expo-router/testing-library';
import { Text } from 'react-native';

import RootLayout from '@/app/_layout';
import { getDeviceToken } from '@/auth/device-token';
import { fakeFetch, jsonResponse, requestLines } from '@/test-utils/fake-fetch';
import { items } from '@/test-utils/fake-secure-store';

jest.mock('expo-secure-store', () => jest.requireActual('@/test-utils/fake-secure-store'));
jest.mock('expo-file-system', () => jest.requireActual('@/test-utils/fake-file-system'));

const BASE_URL = 'https://api.test';
process.env.EXPO_PUBLIC_API_BASE_URL = BASE_URL;

afterEach(() => {
  jest.restoreAllMocks();
});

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
});
