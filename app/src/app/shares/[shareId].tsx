import { Stack, useLocalSearchParams } from 'expo-router';

import { PlaceResolver } from '@/resolve/place-resolver';

export default function PlaceConfirmScreen() {
  const { shareId } = useLocalSearchParams<{ shareId: string }>();

  return (
    <>
      <Stack.Screen options={{ headerShown: true, title: '장소 확인' }} />
      <PlaceResolver key={shareId} shareId={shareId} />
    </>
  );
}
