import { Stack, useFocusEffect, useRouter } from 'expo-router';
import { useCallback, useRef } from 'react';

import { CreateTripForm } from '@/trips/create-trip-form';
import { saveRecentInvite } from '@/trips/recent-invite';

export default function NewTripScreen() {
  const router = useRouter();
  const focused = useRef(false);

  useFocusEffect(
    useCallback(() => {
      focused.current = true;
      return () => {
        focused.current = false;
      };
    }, []),
  );

  return (
    <>
      <Stack.Screen options={{ headerShown: true, title: '여행방 만들기' }} />
      <CreateTripForm
        onCreated={async ({ trip, invite }) => {
          await saveRecentInvite(trip.trip_id, invite);
          if (!focused.current) return;
          router.replace({
            pathname: '/trips/[tripId]/invite',
            params: { tripId: trip.trip_id },
          });
        }}
      />
    </>
  );
}
