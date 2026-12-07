import { Stack, useRoute, useRouter } from 'expo-router';

import { ExpiredInvite, JoinForm } from '@/join/join-form';

// 앱은 토큰 형식을 해석하지 않는다(api.md 6.3). 경로를 나누거나(/, \, ?, #) 이중 인코딩(%)·공백·제어 문자가
// 든 값만 막고, 나머지는 서버가 판단하게 보낸다.
const UNSAFE_TOKEN = /[/\\?#%\p{White_Space}\p{Cc}]/u;

// 초대 딥링크 vamos://join/{token}이 여는 화면이다. 초대 안내 페이지(GET /i/{token})가 이 주소로 앱을 연다.
export default function JoinScreen() {
  // URL에서 한 번 디코딩된 라우트 값을 읽어, 이중 인코딩에 남은 %를 검사한다.
  const { params } = useRoute();
  const token = params && 'token' in params ? params.token : undefined;
  const router = useRouter();

  return (
    <>
      <Stack.Screen options={{ headerShown: true, title: '여행방 참여' }} />
      {typeof token === 'string' && token !== '' && !UNSAFE_TOKEN.test(token) ? (
        <JoinForm
          // 토큰이 바뀌면 입력과 진행 중인 요청을 이전 초대와 섞지 않도록 폼을 새로 만든다.
          key={token}
          token={token}
          onJoined={(trip) => {
            // 참여하면 여행방 화면(S7)으로 간다(설계서 14.3). 뒤로 가기로 참여 화면에 돌아오지 않게 바꾼다.
            router.replace({ pathname: '/trips/[tripId]', params: { tripId: trip.trip_id } });
          }}
        />
      ) : (
        <ExpiredInvite />
      )}
    </>
  );
}
