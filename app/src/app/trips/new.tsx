import { Stack, useRouter } from 'expo-router';

import { CreateTripForm } from '@/trips/create-trip-form';

export default function NewTripScreen() {
  const router = useRouter();

  return (
    <>
      <Stack.Screen options={{ headerShown: true, title: '여행방 만들기' }} />
      <CreateTripForm onCreated={() => router.dismissTo('/')} />
    </>
  );
}
