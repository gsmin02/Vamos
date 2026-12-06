import { useRouter } from 'expo-router';
import { useCallback, useEffect, useState } from 'react';
import {
  ActivityIndicator,
  Button,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';

import { listTrips } from '@/api/endpoints';
import { errorGuidance } from '@/api/error-guidance';
import type { CreatedShare, TripSummary } from '@/api/types';

import {
  addToOutbox,
  flushOutbox,
  listOutbox,
  startOutboxSync,
  type OutboxItem,
  type SendResult,
} from './outbox';

type Mode = 'link' | 'place';

const MODES: { mode: Mode; label: string; placeholder: string }[] = [
  { mode: 'link', label: '링크', placeholder: '링크를 붙여넣어 주세요' },
  { mode: 'place', label: '장소명', placeholder: '예: ○○커피 해운대점' },
];

type TripsState = { trips: TripSummary[] } | { error: string } | null;

/** S5 공유 받기: 여행방을 고르고 링크를 붙여넣거나 장소명을 입력해 저장한다(FR-002). */
export function ShareForm({ initialTripId }: { initialTripId?: string }) {
  const [tripsState, setTripsState] = useState<TripsState>(null);
  const [tripsAttempt, setTripsAttempt] = useState(0);
  const [tripId, setTripId] = useState(initialTripId ?? null);
  const [mode, setMode] = useState<Mode>('link');
  const [input, setInput] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState<OutboxItem[]>(listOutbox);
  const [saved, setSaved] = useState<CreatedShare | null>(null);
  const router = useRouter();

  useEffect(() => {
    let active = true;
    listTrips().then(
      ({ trips }) => {
        if (active) setTripsState({ trips });
      },
      (reason: unknown) => {
        if (active) setTripsState({ error: errorGuidance(reason) });
      },
    );
    return () => {
      active = false;
    };
  }, [tripsAttempt]);

  const showResults = useCallback((results: SendResult[]) => {
    setPending(listOutbox());
    for (const result of results) {
      if (result.outcome === 'saved') {
        setSaved(result.share);
      } else if (result.outcome === 'rejected') {
        // 거절된 요청은 보관함에서 빠졌으므로 입력란으로 되돌려 잃지 않게 한다.
        // 링크가 아니면(INVALID_URL) 입력한 글자를 장소명으로 옮겨 장소명 검색을 안내한다(TC-11).
        const notLink = result.error.code === 'INVALID_URL';
        setError(errorGuidance(result.error));
        setTripId(result.item.trip_id);
        setMode(notLink || result.item.url === null ? 'place' : 'link');
        setInput(result.item.url ?? result.item.text ?? '');
      }
    }
  }, []);

  // 화면을 열면 보관함에 남은 요청을 보내고, 화면이 열린 동안 네트워크가 돌아오면 다시 보낸다.
  useEffect(() => startOutboxSync(showResults), [showResults]);

  const value = input.trim();
  const canSave = tripId !== null && value.length > 0;

  function save() {
    if (tripId === null) return;
    addToOutbox(tripId, mode === 'link' ? { url: value } : { text: value });
    setInput('');
    setError(null);
    setSaved(null);
    setPending(listOutbox());
    flushOutbox().then(showResults);
  }

  const current = MODES.find((item) => item.mode === mode) ?? MODES[0];

  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
      <Text style={styles.label}>여행방</Text>
      {tripsState === null ? (
        <ActivityIndicator accessibilityLabel="여행방 불러오는 중" />
      ) : 'error' in tripsState ? (
        <View>
          <Text accessibilityRole="alert">{tripsState.error}</Text>
          <Button
            title="다시 시도"
            onPress={() => {
              setTripsState(null);
              setTripsAttempt(tripsAttempt + 1);
            }}
          />
        </View>
      ) : tripsState.trips.length === 0 ? (
        <Text style={styles.hint}>아직 여행방이 없어요. 여행방을 먼저 만들어 주세요.</Text>
      ) : (
        <View style={styles.chips} accessibilityRole="radiogroup">
          {tripsState.trips.map((trip) => {
            const selected = trip.trip_id === tripId;
            return (
              <Pressable
                key={trip.trip_id}
                accessibilityRole="radio"
                accessibilityState={{ checked: selected }}
                onPress={() => setTripId(trip.trip_id)}
                style={[styles.chip, selected && styles.chipSelected]}
              >
                <Text style={[styles.chipLabel, selected && styles.chipLabelSelected]}>
                  {trip.name}
                </Text>
              </Pressable>
            );
          })}
        </View>
      )}

      <View style={styles.tabs} accessibilityRole="tablist">
        {MODES.map((item) => {
          const selected = item.mode === mode;
          return (
            <Pressable
              key={item.mode}
              accessibilityRole="tab"
              accessibilityState={{ selected }}
              onPress={() => setMode(item.mode)}
              style={[styles.tab, selected && styles.tabSelected]}
            >
              <Text style={[styles.tabLabel, selected && styles.tabLabelSelected]}>
                {item.label}
              </Text>
            </Pressable>
          );
        })}
      </View>
      <TextInput
        accessibilityLabel={current.label}
        placeholder={current.placeholder}
        value={input}
        onChangeText={setInput}
        autoCapitalize="none"
        autoCorrect={false}
        keyboardType={mode === 'link' ? 'url' : 'default'}
        style={styles.input}
      />
      {error ? (
        <Text accessibilityRole="alert" style={styles.error}>
          {error}
        </Text>
      ) : null}
      <Button title="저장" onPress={save} disabled={!canSave} />

      {saved ? (
        <View style={styles.card} accessibilityLiveRegion="polite">
          {saved.status === 'CONFIRMED' && saved.candidate_id !== null ? (
            // 이미 후보가 된 링크를 다시 공유했다. 확정된 항목은 다시 해석하지 않고 후보 상세로 안내한다(D22).
            <>
              <Text style={styles.cardTitle}>이미 후보에 있어요</Text>
              <Text style={styles.hint} numberOfLines={1}>
                {saved.source_url ?? saved.shared_text}
              </Text>
              <Button
                title="후보 보기"
                onPress={() =>
                  router.push({
                    pathname: '/candidates/[candidateId]',
                    params: { candidateId: saved.candidate_id },
                  })
                }
              />
            </>
          ) : (
            <>
              <Text style={styles.cardTitle}>저장했어요</Text>
              <Text style={styles.hint} numberOfLines={1}>
                {saved.source_url ?? saved.shared_text}
              </Text>
              <Button
                title="장소 확인하기"
                onPress={() =>
                  router.push({
                    pathname: '/shares/[shareId]',
                    params: { shareId: saved.share_id },
                  })
                }
              />
            </>
          )}
        </View>
      ) : null}

      {pending.length > 0 ? (
        <View style={styles.card}>
          <Text style={styles.cardTitle}>연결되면 자동으로 저장할게요.</Text>
          {pending.map((item) => (
            <Text key={item.client_request_id} style={styles.hint} numberOfLines={1}>
              {item.url ?? item.text}
            </Text>
          ))}
          <Button title="다시 보내기" onPress={() => flushOutbox().then(showResults)} />
        </View>
      ) : null}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: '#f3f6fa' },
  content: { gap: 12, padding: 20 },
  label: { fontSize: 15, fontWeight: '700', color: '#182a40' },
  hint: { fontSize: 14, color: '#475b72' },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  chip: {
    minHeight: 44,
    justifyContent: 'center',
    paddingHorizontal: 14,
    borderWidth: 1,
    borderColor: '#dce4ee',
    borderRadius: 22,
    backgroundColor: '#fff',
  },
  chipSelected: { borderColor: '#1456ad', backgroundColor: '#1456ad' },
  chipLabel: { fontSize: 15, color: '#182a40' },
  chipLabelSelected: { color: '#fff', fontWeight: '700' },
  tabs: { flexDirection: 'row', marginTop: 8, borderRadius: 10, backgroundColor: '#e3e9f1' },
  tab: { flex: 1, minHeight: 44, alignItems: 'center', justifyContent: 'center', borderRadius: 10 },
  tabSelected: { backgroundColor: '#fff' },
  tabLabel: { fontSize: 15, color: '#475b72' },
  tabLabelSelected: { color: '#182a40', fontWeight: '700' },
  input: {
    minHeight: 48,
    paddingHorizontal: 12,
    borderWidth: 1,
    borderColor: '#dce4ee',
    borderRadius: 10,
    backgroundColor: '#fff',
    fontSize: 16,
  },
  error: { fontSize: 14, color: '#b3261e' },
  card: {
    gap: 8,
    padding: 16,
    borderWidth: 1,
    borderColor: '#dce4ee',
    borderRadius: 12,
    backgroundColor: '#fff',
  },
  cardTitle: { fontSize: 16, fontWeight: '700', color: '#182a40' },
});
