import { Stack, useLocalSearchParams } from 'expo-router';

import { ShareForm } from '@/share/share-form';

export default function ShareScreen() {
  // 여행방 화면에서 들어오면 그 여행방을 미리 고른다.
  const { tripId } = useLocalSearchParams<{ tripId?: string }>();

  return (
    <>
      <Stack.Screen options={{ headerShown: true, title: '공유 받기' }} />
      <ShareForm initialTripId={tripId} />
    </>
  );
}
