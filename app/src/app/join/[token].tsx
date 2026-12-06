import { Stack, useLocalSearchParams } from 'expo-router';

import { JoinForm } from '@/join/join-form';

// 초대 딥링크 vamos://join/{token}이 여는 화면이다. 초대 안내 페이지(GET /i/{token})가 이 주소로 앱을 연다.
export default function JoinScreen() {
  const { token } = useLocalSearchParams<{ token: string }>();

  return (
    <>
      <Stack.Screen options={{ headerShown: true, title: '여행방 참여' }} />
      <JoinForm token={token} />
    </>
  );
}
