import { Stack, useLocalSearchParams } from 'expo-router';

import { TripInvite } from '@/trips/trip-invite';

export default function InviteScreen() {
  const { tripId } = useLocalSearchParams<{ tripId: string }>();

  return (
    <>
      <Stack.Screen options={{ headerShown: true, title: '초대 공유' }} />
      <TripInvite key={tripId} tripId={tripId} />
    </>
  );
}
