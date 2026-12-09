import { useFonts } from 'expo-font';
import { Stack } from 'expo-router';
import * as SplashScreen from 'expo-splash-screen';
import { StatusBar } from 'expo-status-bar';
import { useEffect } from 'react';

import { getDeviceToken } from '@/auth/device-token';
import { fontSources } from '@/theme/fonts';
import { stackScreenOptions } from '@/theme/navigation';

// 글꼴을 불러올 때까지 스플래시 화면을 둔다. 시스템 글꼴로 먼저 그렸다가 바뀌는 깜빡임을 막는다.
SplashScreen.preventAutoHideAsync();

export default function RootLayout() {
  const [fontsLoaded, fontError] = useFonts(fontSources);
  // 글꼴을 불러오지 못해도 앱은 시스템 글꼴로 연다.
  const ready = fontsLoaded || fontError !== null;

  useEffect(() => {
    // 첫 실행이면 기기를 등록해 둔다. 실패해도 첫 API 요청이 다시 등록한다.
    getDeviceToken().catch(() => undefined);
  }, []);

  useEffect(() => {
    if (ready) SplashScreen.hideAsync();
  }, [ready]);

  if (!ready) return null;

  return (
    <>
      {/* 화면이 밝은 배경 하나뿐이라 상태 표시줄 글자를 어둡게 고정한다. */}
      <StatusBar style="dark" />
      {/* iOS 26의 Liquid Glass 헤더는 기본이 반투명이라 본문이 헤더 밑에서 시작한다. 불투명으로 두어 본문을 헤더 아래에 둔다. */}
      <Stack
        screenOptions={{ ...stackScreenOptions, headerShown: false, headerTransparent: false }}
      />
    </>
  );
}
