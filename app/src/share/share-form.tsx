import { useFocusEffect, useRouter } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';
import {
  ActivityIndicator,
  AppState,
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
import { ApiError } from '@/api/errors';
import type { CreatedShare, CreateTripResponse, Trip, TripSummary } from '@/api/types';
import { CreateTripForm } from '@/trips/create-trip-form';
import { saveRecentInvite } from '@/trips/recent-invite';

import { takeIncomingShare, type IncomingShare } from './incoming';
import {
  addToOutbox,
  readOutbox,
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
type Draft = {
  tripId: string | null;
  mode: Mode;
  input: string;
  /** 공유 메뉴로 링크와 함께 받은 글. 링크 저장 때 단서로 같이 보낸다. */
  sharedText?: string | null;
  /** 공유 메뉴로 받은 글에 링크가 없어 장소명으로 채웠다. */
  noLink?: boolean;
  editing?: OutboxItem;
  awaiting?: string;
};

// 공백이 든 입력은 링크 하나가 아니다. 그 안에 링크가 있으면 서버가 글에서 찾는다(api.md 7.10).
function isTextWithLink(value: string): boolean {
  return /\s/.test(value) && /https?:\/\//i.test(value);
}

function editDraft(item: OutboxItem): Draft {
  const invalidUrl = item.rejection === 'INVALID_URL';
  return {
    tripId: item.trip_id,
    mode: invalidUrl || item.url === null ? 'place' : 'link',
    input: (invalidUrl ? (item.text ?? item.url) : (item.url ?? item.text)) ?? '',
    editing: item,
  };
}

function incomingDraft({ url, text }: IncomingShare, tripId: string | null): Draft {
  if (url !== null) return { tripId, mode: 'link', input: url, sharedText: text };
  if (text !== null && /https?:\/\//i.test(text)) return { tripId, mode: 'link', input: text };
  // 서버도 http/https 링크만 찾으므로 링크가 없는 글은 장소명 검색으로 저장한다(TC-11).
  return { tripId, mode: 'place', input: text ?? '', noLink: true };
}

function tripSummary(trip: Trip): TripSummary {
  return {
    trip_id: trip.trip_id,
    name: trip.name,
    region_name: trip.region_name,
    start_date: trip.start_date,
    end_date: trip.end_date,
    my_role: trip.my_role,
    member_count: trip.members.length,
    candidate_count: trip.candidate_count,
    unresolved_count: trip.unresolved_count,
    created_at: trip.created_at,
  };
}

function shareRequest(mode: Mode, value: string, sharedText?: string | null) {
  if (mode === 'place' || isTextWithLink(value)) return { text: value };
  return { url: value, text: sharedText ?? null };
}

function rejectionGuidance(item: OutboxItem): string {
  return errorGuidance(new ApiError(item.rejection ?? 'INVALID_INPUT', '', null));
}

/** S5 공유 받기: 여행방을 고르고 링크를 붙여넣거나 장소명을 입력해 저장한다(FR-002). */
export function ShareForm({ initialTripId }: { initialTripId?: string }) {
  const [tripsState, setTripsState] = useState<TripsState>(null);
  const [tripsAttempt, setTripsAttempt] = useState(0);
  const [draft, setDraft] = useState<Draft>({
    tripId: initialTripId ?? null,
    mode: 'link',
    input: '',
  });
  const [outbox, setOutbox] = useState(readOutbox);
  const [storageFailed, setStorageFailed] = useState(false);
  const [savedByRequest, setSavedByRequest] = useState<Record<string, CreatedShare>>({});
  const sync = useRef<ReturnType<typeof startOutboxSync> | null>(null);
  const mounted = useRef(false);
  const router = useRouter();

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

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

  const showResult = useCallback((result: SendResult) => {
    setOutbox(readOutbox());
    if (result.outcome === 'saved') {
      setSavedByRequest((current) => ({
        ...current,
        [result.item.client_request_id]: result.share,
      }));
    } else if (
      result.outcome === 'rejected' &&
      result.item.rejection === 'INVALID_URL' &&
      sync.current
    ) {
      setDraft((current) =>
        current.awaiting === result.item.client_request_id ? editDraft(result.item) : current,
      );
    }
  }, []);

  useFocusEffect(
    useCallback(() => {
      setOutbox(readOutbox());
      // 공유 메뉴로 받은 값은 새 입력이다. 작성 중이던 입력과 기다리던 응답 대신 받은 값을 채운다.
      const receive = () => {
        const incoming = takeIncomingShare();
        if (incoming) setDraft((current) => incomingDraft(incoming, current.tripId));
      };
      receive();
      const subscription = startOutboxSync(showResult, (failed) => {
        setOutbox(readOutbox());
        setStorageFailed(failed);
      });
      sync.current = subscription;
      // 보관함은 S5가 보이는 동안에만 보낸다. 앱으로 돌아오면 남은 요청도 다시 보낸다(D41).
      const appState = AppState.addEventListener('change', (state) => {
        if (state !== 'active') return;
        receive();
        subscription.flush();
      });
      return () => {
        sync.current = null;
        appState.remove();
        subscription.stop();
        setDraft((current) => ({ ...current, awaiting: undefined }));
      };
    }, [showResult]),
  );

  const { tripId, mode, input, sharedText, editing } = draft;
  const value = input.trim();
  const canSave = tripId !== null && value.length > 0;
  const pending = outbox.items.filter((item) => item.rejection === undefined);
  const rejected = outbox.items.filter((item) => item.rejection !== undefined);
  const storageMessage =
    storageFailed || outbox.issue === 'io'
      ? '보관함 파일을 읽거나 저장하지 못했어요. 다시 시도해 주세요.'
      : outbox.issue === 'damaged'
        ? '보관함 파일이 손상됐어요. 읽을 수 있는 요청은 보관함에 남겨 두었어요.'
        : null;

  function changeDraft(changes: Partial<Draft>) {
    setDraft((current) => ({ ...current, ...changes, awaiting: undefined }));
  }

  function save() {
    if (tripId === null || !canSave) return;
    try {
      const item = addToOutbox(
        tripId,
        shareRequest(mode, value, sharedText),
        editing?.client_request_id,
      );
      setDraft({ tripId, mode, input: '', awaiting: item.client_request_id });
      setStorageFailed(false);
    } catch {
      setStorageFailed(true);
      setOutbox(readOutbox());
      return;
    }
    setOutbox(readOutbox());
    sync.current?.flush();
  }

  /** 같은 흐름에서 만든 여행방을 고른다. 작성 중인 입력은 그대로 둔다. */
  async function tripCreated({ trip, invite }: CreateTripResponse) {
    await saveRecentInvite(trip.trip_id, invite);
    if (!mounted.current) return;
    setTripsState({ trips: [tripSummary(trip)] });
    setDraft((current) => ({ ...current, tripId: trip.trip_id }));
  }

  if (tripsState !== null && 'trips' in tripsState && tripsState.trips.length === 0) {
    return (
      <View style={styles.screen}>
        <View style={styles.intro}>
          <Text style={styles.label}>공유를 담을 여행방을 먼저 만들어 주세요.</Text>
          {value ? (
            <Text style={styles.hint} numberOfLines={2}>
              {value}
            </Text>
          ) : null}
        </View>
        <CreateTripForm onCreated={tripCreated} />
      </View>
    );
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
      ) : (
        <View style={styles.chips} accessibilityRole="radiogroup">
          {tripsState.trips.map((trip) => {
            const selected = trip.trip_id === tripId;
            return (
              <Pressable
                key={trip.trip_id}
                accessibilityRole="radio"
                accessibilityState={{ checked: selected }}
                onPress={() => changeDraft({ tripId: trip.trip_id })}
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
              onPress={() => changeDraft({ mode: item.mode, noLink: false })}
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
        onChangeText={(text) => changeDraft({ input: text })}
        autoCapitalize="none"
        autoCorrect={false}
        multiline
        keyboardType={mode === 'link' ? 'url' : 'default'}
        style={styles.input}
      />
      {draft.noLink ? (
        <Text accessibilityRole="alert" style={styles.hint}>
          링크를 찾지 못했어요. 장소명으로 검색할게요.
        </Text>
      ) : null}
      {editing ? (
        <Text accessibilityRole="alert" style={styles.error}>
          {rejectionGuidance(editing)}
        </Text>
      ) : null}
      <Button title="저장" onPress={save} disabled={!canSave} />
      {editing ? (
        <Button title="수정 취소" onPress={() => changeDraft({ editing: undefined, input: '' })} />
      ) : null}

      {Object.entries(savedByRequest).map(([requestId, saved]) => (
        <View key={requestId} style={styles.card} accessibilityLiveRegion="polite">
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
      ))}

      {storageMessage ? (
        <Text accessibilityRole="alert" style={styles.error}>
          {storageMessage}
        </Text>
      ) : null}
      {pending.length > 0 || storageMessage ? (
        <View style={styles.card}>
          {pending.length > 0 ? (
            <Text style={styles.cardTitle}>연결되면 자동으로 저장할게요.</Text>
          ) : null}
          {pending.map((item) => (
            <Text key={item.client_request_id} style={styles.hint} numberOfLines={1}>
              {item.url ?? item.text}
            </Text>
          ))}
          <Button title="다시 보내기" onPress={() => sync.current?.flush()} />
        </View>
      ) : null}
      {rejected
        .filter((item) => item.client_request_id !== editing?.client_request_id)
        .map((item) => {
          const label = item.url ?? item.text;
          return (
            <View key={item.client_request_id} style={styles.card}>
              <Text style={styles.cardTitle}>{label}</Text>
              <Text style={styles.error}>{rejectionGuidance(item)}</Text>
              <Button
                title="수정하기"
                accessibilityLabel={`${label} 수정하기`}
                onPress={() => setDraft(editDraft(item))}
                disabled={input.length > 0 || editing !== undefined}
              />
            </View>
          );
        })}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: '#f3f6fa' },
  content: { gap: 12, padding: 20 },
  intro: { gap: 4, paddingHorizontal: 20, paddingTop: 20 },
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
