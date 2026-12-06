import { Stack, useLocalSearchParams } from 'expo-router';

import { TripResults } from '@/results/trip-results';

export default function ResultsScreen() {
  const { tripId } = useLocalSearchParams<{ tripId: string }>();

  return (
    <>
      <Stack.Screen options={{ headerShown: true, title: '결과' }} />
      <TripResults key={tripId} tripId={tripId} />
    </>
  );
}
