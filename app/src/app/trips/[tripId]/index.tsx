import { Stack, useCanGoBack, useLocalSearchParams, useRouter } from 'expo-router';

import { CandidateList } from '@/candidate-list/candidate-list';
import { TopAction } from '@/ui/top-action';

export default function CandidateListScreen() {
  const { tripId } = useLocalSearchParams<{ tripId: string }>();
  const router = useRouter();
  // 초대 딥링크로 콜드 스타트해 참여하면 S7만 쌓여 뒤로 갈 화면이 없다. 이때 여행방 목록으로 나갈 수 있게 한다.
  const canGoBack = useCanGoBack();

  return (
    <>
      <Stack.Screen options={{ headerShown: true, title: '후보 목록' }} />
      {canGoBack ? null : <TopAction title="여행방 목록으로" onPress={() => router.replace('/')} />}
      <CandidateList key={tripId} tripId={tripId} />
    </>
  );
}
