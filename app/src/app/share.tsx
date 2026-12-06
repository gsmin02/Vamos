import { Stack, useCanGoBack, useLocalSearchParams, useRouter } from 'expo-router';
import { Button } from 'react-native';

import { ShareForm } from '@/share/share-form';

export default function ShareScreen() {
  const router = useRouter();
  // 공유 메뉴로 콜드 스타트하면 S5만 쌓여 뒤로 갈 화면이 없다. 이때 여행방 목록으로 나갈 수 있게 한다.
  const canGoBack = useCanGoBack();
  // 여행방 화면에서 들어오면 그 여행방을 미리 고른다.
  const { tripId } = useLocalSearchParams<{ tripId?: string }>();

  return (
    <>
      <Stack.Screen options={{ headerShown: true, title: '공유 받기' }} />
      {canGoBack ? null : <Button title="여행방 목록으로" onPress={() => router.replace('/')} />}
      <ShareForm initialTripId={tripId} />
    </>
  );
}
