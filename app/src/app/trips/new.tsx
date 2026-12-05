import { Stack, useRouter } from 'expo-router';

import { CreateTripForm } from '@/trips/create-trip-form';
import { saveRecentInvite } from '@/trips/recent-invite';

export default function NewTripScreen() {
  const router = useRouter();

  return (
    <>
      <Stack.Screen options={{ headerShown: true, title: '여행방 만들기' }} />
      <CreateTripForm
        onCreated={async ({ trip, invite }) => {
          await saveRecentInvite(trip.trip_id, invite);
          router.replace({
            pathname: '/trips/[tripId]/invite',
            params: { tripId: trip.trip_id },
          });
        }}
      />
    </>
  );
}
