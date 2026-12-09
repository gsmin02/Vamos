import { Stack, useCanGoBack, useLocalSearchParams, useRouter } from 'expo-router';

import { ShareForm } from '@/share/share-form';
import { TopAction } from '@/ui/top-action';

export default function ShareScreen() {
  const router = useRouter();
  // 공유 메뉴로 콜드 스타트하면 S5만 쌓여 뒤로 갈 화면이 없다. 이때 여행방 목록으로 나갈 수 있게 한다.
  const canGoBack = useCanGoBack();
  // 여행방 화면에서 들어오면 그 여행방을 미리 고른다.
  // 같은 이름의 쿼리가 여러 번 오면 배열이다. 하나를 정할 수 없으므로 미리 고르지 않는다.
  const { tripId } = useLocalSearchParams<{ tripId?: string | string[] }>();

  return (
    <>
      <Stack.Screen options={{ headerShown: true, title: '공유 받기' }} />
      {canGoBack ? null : <TopAction title="여행방 목록으로" onPress={() => router.replace('/')} />}
      <ShareForm initialTripId={typeof tripId === 'string' ? tripId : undefined} />
    </>
  );
}
