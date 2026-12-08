import { Stack } from 'expo-router';
import { useEffect } from 'react';

import { getDeviceToken } from '@/auth/device-token';

export default function RootLayout() {
  useEffect(() => {
    // 첫 실행이면 기기를 등록해 둔다. 실패해도 첫 API 요청이 다시 등록한다.
    getDeviceToken().catch(() => undefined);
  }, []);

  // iOS 26의 Liquid Glass 헤더는 기본이 반투명이라 본문이 헤더 밑에서 시작한다. 불투명으로 두어 본문을 헤더 아래에 둔다.
  return <Stack screenOptions={{ headerShown: false, headerTransparent: false }} />;
}
