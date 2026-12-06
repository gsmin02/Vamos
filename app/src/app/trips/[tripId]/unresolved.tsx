import { Stack, useLocalSearchParams } from 'expo-router';

import { UnresolvedList } from '@/resolve/unresolved-list';

export default function UnresolvedScreen() {
  const { tripId } = useLocalSearchParams<{ tripId: string }>();

  return (
    <>
      <Stack.Screen options={{ headerShown: true, title: '미확인 목록' }} />
      <UnresolvedList key={tripId} tripId={tripId} />
    </>
  );
}
