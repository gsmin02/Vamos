import { Stack } from 'expo-router';
import { useEffect } from 'react';

import { getDeviceToken } from '@/auth/device-token';

export default function RootLayout() {
  useEffect(() => {
    // 첫 실행이면 기기를 등록해 둔다. 실패해도 첫 API 요청이 다시 등록한다.
    getDeviceToken().catch(() => undefined);
  }, []);

  return <Stack screenOptions={{ headerShown: false }} />;
}
