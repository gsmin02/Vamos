import { Stack, useLocalSearchParams } from 'expo-router';

import { CandidateList } from '@/candidate-list/candidate-list';

export default function CandidateListScreen() {
  const { tripId } = useLocalSearchParams<{ tripId: string }>();

  return (
    <>
      <Stack.Screen options={{ headerShown: true, title: '후보 목록' }} />
      <CandidateList key={tripId} tripId={tripId} />
    </>
  );
}
