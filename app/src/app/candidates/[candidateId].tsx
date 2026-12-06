import { Stack, useLocalSearchParams } from 'expo-router';

import { CandidateDetailScreen } from '@/candidate-detail/candidate-detail-screen';

export default function CandidateRoute() {
  const { candidateId } = useLocalSearchParams<{ candidateId: string }>();

  return (
    <>
      <Stack.Screen options={{ headerShown: true, title: '후보 상세' }} />
      <CandidateDetailScreen key={candidateId} candidateId={candidateId} />
    </>
  );
}
