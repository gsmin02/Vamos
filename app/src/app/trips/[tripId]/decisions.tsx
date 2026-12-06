import { Stack, useLocalSearchParams } from 'expo-router';

import { TripDecisions } from '@/results/trip-decisions';

export default function DecisionsScreen() {
  const { tripId } = useLocalSearchParams<{ tripId: string }>();

  return (
    <>
      <Stack.Screen options={{ headerShown: true, title: '확정 목록' }} />
      <TripDecisions key={tripId} tripId={tripId} />
    </>
  );
}
