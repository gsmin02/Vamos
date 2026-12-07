import { Stack, useRouter } from 'expo-router';

import { CreateTripForm } from '@/trips/create-trip-form';
import { saveRecentInvite } from '@/trips/recent-invite';

export default function NewTripScreen() {
  const router = useRouter();

  return (
    <>
      <Stack.Screen options={{ headerShown: true, title: '여행방 만들기' }} />
      <CreateTripForm
        onCreated={async ({ trip, invite }, isCurrent) => {
          // 화면을 떠났어도 링크는 저장해 초대 화면에서 다시 쓸 수 있게 한다.
          await saveRecentInvite(trip.trip_id, invite);
          if (!isCurrent()) return;
          router.replace({
            pathname: '/trips/[tripId]/invite',
            params: { tripId: trip.trip_id },
          });
        }}
      />
    </>
  );
}
