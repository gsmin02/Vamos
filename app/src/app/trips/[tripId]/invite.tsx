import { Stack, useLocalSearchParams } from 'expo-router';

import { errorGuidance } from '@/api/error-guidance';
import { ApiError } from '@/api/errors';
import { TripInvite, TripUnavailable } from '@/trips/trip-invite';

// 여행방 ID는 서버가 발급한 UUID다(설계서 13.2). 딥링크로 들어온 다른 값은 조회하지 않는다.
const TRIP_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export default function InviteScreen() {
  const { tripId } = useLocalSearchParams<{ tripId: string }>();

  return (
    <>
      <Stack.Screen options={{ headerShown: true, title: '초대 공유' }} />
      {typeof tripId === 'string' && TRIP_ID.test(tripId) ? (
        <TripInvite key={tripId} tripId={tripId} />
      ) : (
        <TripUnavailable message={errorGuidance(new ApiError('NOT_FOUND', '', null))} />
      )}
    </>
  );
}
