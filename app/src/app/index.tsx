import { Stack } from 'expo-router';

import { TripList } from '@/trips/trip-list';

export default function HomeScreen() {
  return (
    <>
      <Stack.Screen options={{ headerShown: true, title: '여행방' }} />
      <TripList />
    </>
  );
}
