import { Stack, useLocalSearchParams, useRouter } from 'expo-router';

import { JoinForm } from '@/join/join-form';

// 초대 딥링크 vamos://join/{token}이 여는 화면이다. 초대 안내 페이지(GET /i/{token})가 이 주소로 앱을 연다.
export default function JoinScreen() {
  const { token } = useLocalSearchParams<{ token: string }>();
  const router = useRouter();

  return (
    <>
      <Stack.Screen options={{ headerShown: true, title: '여행방 참여' }} />
      {/* 초대 토큰이 바뀌면 입력과 진행 중인 요청을 이전 초대와 섞지 않도록 폼을 새로 만든다. */}
      <JoinForm
        key={token}
        token={token}
        onJoined={(trip) => {
          // 참여하면 여행방 화면(S7)으로 간다(설계서 14.3). 뒤로 가기로 참여 화면에 돌아오지 않게 바꾼다.
          router.replace({ pathname: '/trips/[tripId]', params: { tripId: trip.trip_id } });
        }}
      />
    </>
  );
}
