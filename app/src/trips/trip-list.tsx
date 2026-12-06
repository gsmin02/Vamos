import { Link, useIsFocused } from 'expo-router';
import { useEffect, useState } from 'react';
import {
  ActivityIndicator,
  Button,
  FlatList,
  Pressable,
  StyleSheet,
  Text,
  View,
} from 'react-native';

import { listTrips } from '@/api/endpoints';
import { errorGuidance } from '@/api/error-guidance';
import type { TripSummary } from '@/api/types';

type TripListState = { trips: TripSummary[] } | { error: string } | null;

export function TripList() {
  const [state, setState] = useState<TripListState>(null);
  const [attempt, setAttempt] = useState(0);
  const focused = useIsFocused();

  useEffect(() => {
    if (!focused) return;
    let active = true;
    listTrips().then(
      ({ trips }) => {
        if (active) setState({ trips });
      },
      (error: unknown) => {
        if (active) setState({ error: errorGuidance(error) });
      },
    );
    return () => {
      active = false;
    };
  }, [focused, attempt]);

  const trips = state && 'trips' in state ? state.trips : [];

  return (
    <FlatList
      data={trips}
      keyExtractor={(trip) => trip.trip_id}
      style={styles.screen}
      contentContainerStyle={styles.content}
      ListHeaderComponent={
        <View style={styles.actions}>
          <Link href="/trips/new" asChild>
            <Pressable style={styles.createButton}>
              <Text style={styles.createLabel}>새 여행방</Text>
            </Pressable>
          </Link>
          <Link href="/share" asChild>
            <Pressable style={styles.createButton}>
              <Text style={styles.createLabel}>공유 추가</Text>
            </Pressable>
          </Link>
        </View>
      }
      ListEmptyComponent={
        state === null ? (
          <ActivityIndicator accessibilityLabel="여행방 불러오는 중" />
        ) : 'error' in state ? (
          <View>
            <Text accessibilityRole="alert">{state.error}</Text>
            <Button
              title="다시 시도"
              onPress={() => {
                setState(null);
                setAttempt(attempt + 1);
              }}
            />
          </View>
        ) : (
          <Text style={styles.empty}>아직 여행방이 없어요.</Text>
        )
      }
      renderItem={({ item: trip }) => {
        const dates = [trip.start_date, trip.end_date].filter(Boolean).join(' ~ ');
        return (
          <View style={styles.card}>
            <View style={styles.cardHeading}>
              {/* 주 영역은 후보 목록(S7)을 연다. 미확인 배지와 초대 공유는 이 링크 밖의 형제 링크라 누름이 겹치지 않는다. */}
              <Link
                href={{ pathname: '/trips/[tripId]', params: { tripId: trip.trip_id } }}
                asChild
              >
                <Pressable style={styles.cardMain}>
                  <Text style={styles.name} accessibilityRole="header">
                    {trip.name}
                  </Text>
                  <Text style={styles.details}>{trip.region_name}</Text>
                  {dates ? <Text style={styles.details}>{dates}</Text> : null}
                </Pressable>
              </Link>
              <Link
                href={{ pathname: '/trips/[tripId]/unresolved', params: { tripId: trip.trip_id } }}
                style={styles.badge}
              >
                미확인 {trip.unresolved_count}
              </Link>
            </View>
            {trip.my_role === 'HOST' ? (
              <Link
                href={{ pathname: '/trips/[tripId]/invite', params: { tripId: trip.trip_id } }}
                asChild
              >
                <Pressable style={styles.inviteLink}>
                  <Text style={styles.inviteLabel}>초대 공유</Text>
                </Pressable>
              </Link>
            ) : null}
          </View>
        );
      }}
    />
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: '#f3f6fa' },
  content: { gap: 12, padding: 20 },
  actions: { gap: 8 },
  createButton: {
    alignItems: 'center',
    backgroundColor: '#1456ad',
    borderRadius: 12,
    padding: 14,
  },
  createLabel: { color: '#fff', fontSize: 16, fontWeight: '700' },
  card: {
    gap: 8,
    padding: 16,
    borderWidth: 1,
    borderColor: '#dce4ee',
    borderRadius: 12,
    backgroundColor: '#fff',
  },
  cardHeading: { flexDirection: 'row', alignItems: 'flex-start', gap: 8 },
  cardMain: { flex: 1, gap: 8 },
  name: { fontSize: 18, fontWeight: '700', color: '#182a40' },
  details: { fontSize: 14, color: '#475b72' },
  inviteLink: { alignSelf: 'flex-start', justifyContent: 'center', minHeight: 44 },
  inviteLabel: { color: '#1456ad', fontSize: 15, fontWeight: '600' },
  badge: {
    overflow: 'hidden',
    borderRadius: 8,
    backgroundColor: '#fff0cc',
    color: '#70470a',
    paddingHorizontal: 8,
    paddingVertical: 4,
    fontWeight: '600',
  },
  empty: { color: '#475b72', textAlign: 'center', paddingVertical: 24 },
});
