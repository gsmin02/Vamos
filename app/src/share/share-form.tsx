import { addEventListener } from 'expo-linking';
import { useFocusEffect, useRouter } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, AppState, ScrollView, StyleSheet, Text, View } from 'react-native';

import { listShares, listTrips } from '@/api/endpoints';
import { errorGuidance } from '@/api/error-guidance';
import { ApiError } from '@/api/errors';
import type { CreatedShare, CreateTripResponse, Trip, TripSummary } from '@/api/types';
import { shortLabel } from '@/resolve/text';
import { colors, radius, spacing, touchTarget, typography } from '@/theme/tokens';
import { CreateTripForm } from '@/trips/create-trip-form';
import { saveRecentInvite } from '@/trips/recent-invite';
import { Button } from '@/ui/button';
import { Card } from '@/ui/card';
import { Chip } from '@/ui/chip';
import { Notice } from '@/ui/notice';
import { layoutStyles, textStyles } from '@/ui/styles';
import { TextField } from '@/ui/text-field';
import { Touchable } from '@/ui/touchable';

import {
  clearIncomingShare,
  isShareIntentPath,
  takeIncomingShare,
  type IncomingShare,
} from './incoming';
import {
  addToOutbox,
  readOutbox,
  removeFromOutbox,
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
  /** 공유 메뉴로 시작했다. 저장되면 바로 S6 장소 확인으로 이어 간다(NFR-003). */
  fromShareMenu?: boolean;
  /** OS가 `text`로 넘긴 원문 그대로다. 탭과 관계없이 `text`로 보낸다. */
  fromSharedText?: boolean;
  /** 받은 값을 보관한 항목(여행방 없음)의 요청 ID. 저장하면 이 항목을 교체한다(D48). */
  received?: string;
  editing?: OutboxItem;
};

// 공백이 든 입력은 링크 하나가 아니므로 text로 보낸다. 그 안에 링크가 있으면 서버가 글에서 찾는다(api.md 7.10, D42).
function isText(value: string): boolean {
  return /\s/.test(value);
}

/** 자동 탭 선택용 후보 검사. 실제 링크 추출과 검사는 서버가 한다(api.md 7.10). */
function hasHttpUrl(text: string): boolean {
  for (const [candidate] of text.matchAll(/[a-z][a-z\d+.-]*:\/\/[^\s<>"]+/gi)) {
    const url = candidate.replace(/[.,:;!?')]+$/, '');
    if (url.length > 2048 || !/^https?:\/\/[^/?#\\@]+(?=[/?#]|$)/i.test(url)) continue;
    try {
      const { hostname, username, password } = new URL(url);
      if (hostname && !username && !password) return true;
    } catch {
      // 잘못된 주소는 건너뛰고 다음 후보를 확인한다.
    }
  }
  return false;
}

function editDraft(item: OutboxItem): Draft {
  const invalidUrl = item.rejection === 'INVALID_URL';
  const mode = invalidUrl || item.url === null ? 'place' : 'link';
  return {
    tripId: item.trip_id,
    mode,
    input: (invalidUrl ? (item.text ?? item.url) : (item.url ?? item.text)) ?? '',
    sharedText: mode === 'link' ? item.text : null,
    editing: item,
  };
}

function incomingDraft(
  { url, text }: IncomingShare,
  tripId: string | null,
  received: string | undefined,
): Draft {
  if (url !== null) {
    return { tripId, mode: 'link', input: url, sharedText: text, fromShareMenu: true, received };
  }
  const input = text ?? '';
  const hasLink = hasHttpUrl(input);
  return {
    tripId,
    mode: hasLink ? 'link' : 'place',
    input,
    fromShareMenu: true,
    fromSharedText: true,
    noLink: !hasLink,
    received,
  };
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
  if (mode === 'place' || isText(value)) return { text: value };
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
  // 받은 값을 보관함에 넣지 못했다. 동기화 결과와 따로 두어 다음 받기나 저장이 성공할 때까지 안내한다(D48).
  const [receiveFailed, setReceiveFailed] = useState(false);
  const [savedByRequest, setSavedByRequest] = useState<Record<string, CreatedShare>>({});
  const [staleTrips, setStaleTrips] = useState<ReadonlySet<string>>(new Set());
  const [refreshError, setRefreshError] = useState<string | null>(null);
  const tripsToRefresh = useRef(new Set<string>());
  const refreshGeneration = useRef(0);
  // 요청 ID마다 마지막으로 받은 저장 응답의 차례. 목록을 읽기 시작한 뒤 바뀐 카드를 가린다.
  const savedVersions = useRef(new Map<string, number>());
  const lastSavedVersion = useRef(0);
  const sync = useRef<ReturnType<typeof startOutboxSync> | null>(null);
  const awaiting = useRef<{ requestId: string; openPlace: boolean } | null>(null);
  // 저장한 입력. 다시 그리기 전에 같은 입력으로 또 누르면 새 요청 ID로 한 번 더 보관하지 않는다.
  const savedDraft = useRef<Draft | null>(null);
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

  const openPlace = useCallback(
    (share: CreatedShare) => {
      tripsToRefresh.current.add(share.trip_id);
      setStaleTrips(new Set(tripsToRefresh.current));
      router.push({ pathname: '/shares/[shareId]', params: { shareId: share.share_id } });
    },
    [router],
  );

  const showResult = useCallback(
    (result: SendResult) => {
      if (!mounted.current) return;
      setOutbox(readOutbox());
      const requestId = result.item.client_request_id;
      const pending = awaiting.current;
      const matches = sync.current !== null && pending?.requestId === requestId;
      if (matches && result.outcome !== 'kept') awaiting.current = null;
      if (result.outcome === 'saved') {
        savedVersions.current.set(requestId, ++lastSavedVersion.current);
        setSavedByRequest((current) => ({ ...current, [requestId]: result.share }));
        if (
          matches &&
          pending.openPlace &&
          AppState.currentState === 'active' &&
          result.share.status !== 'CONFIRMED' &&
          result.share.status !== 'DISCARDED'
        ) {
          openPlace(result.share);
        }
      } else if (
        matches &&
        result.outcome === 'rejected' &&
        result.item.rejection === 'INVALID_URL'
      ) {
        // 공유 메뉴로 시작한 입력이면 고쳐 저장한 뒤에도 S6으로 이어 간다(NFR-003).
        setDraft({ ...editDraft(result.item), fromShareMenu: pending.openPlace });
      }
    },
    [openPlace],
  );

  useFocusEffect(
    useCallback(() => {
      setOutbox(readOutbox());
      // 공유 메뉴로 받은 값은 새 입력이다. 작성 중이던 입력과 기다리던 응답 대신 받은 값을 채운다.
      // 받은 값은 기기 보관함에 먼저 넣는다(D48). 넣지 못했으면 OS 저장소에 남고 보관함 오류를 안내한다.
      const receive = () => {
        const incoming = takeIncomingShare();
        if (!incoming) return;
        awaiting.current = null;
        setOutbox(readOutbox());
        setReceiveFailed(incoming.requestId === null);
        setDraft((current) =>
          incomingDraft(incoming, current.tripId, incoming.requestId ?? undefined),
        );
      };
      receive();
      const linking = addEventListener('url', ({ url }) => {
        if (isShareIntentPath(url)) receive();
      });
      const subscription = startOutboxSync(
        showResult,
        (failed) => {
          setOutbox(readOutbox());
          setStorageFailed(failed);
        },
        () => AppState.currentState === 'active',
      );
      sync.current = subscription;
      // S5가 포커스된 채 앱으로 돌아오면 남은 요청도 다시 보낸다(D42).
      const appState = AppState.addEventListener('change', (state) => {
        if (state !== 'active') return;
        receive();
        subscription.flush();
      });
      return () => {
        sync.current = null;
        awaiting.current = null;
        linking.remove();
        appState.remove();
        subscription.stop();
      };
    }, [showResult]),
  );

  // S6에서 확정하고 돌아오면 카드가 낡은 장소 확인하기를 남기지 않게 공유 상태를 다시 읽는다.
  const refreshShares = useCallback(() => {
    const tripIds = [...tripsToRefresh.current];
    if (tripIds.length === 0) return;
    const generation = ++refreshGeneration.current;
    // 목록을 읽기 시작할 때의 카드만 응답으로 고친다.
    const versions = new Map(savedVersions.current);
    setRefreshError(null);
    Promise.all(tripIds.map((tripId) => listShares(tripId))).then(
      (responses) => {
        if (generation !== refreshGeneration.current) return;
        const shares = new Map(
          responses.flatMap(({ shares }) => shares.map((share) => [share.share_id, share])),
        );
        tripIds.forEach((tripId) => tripsToRefresh.current.delete(tripId));
        setStaleTrips(new Set(tripsToRefresh.current));
        // 목록은 버린 항목을 빼고 준다(api.md 7.11). 다시 읽은 여행방에 없는 항목은 버려진 것이다.
        // 읽기 시작한 뒤 새로 저장했거나 더 새 저장 응답을 받은 카드는 이 목록보다 최신이라 그대로 둔다.
        const discarded = (saved: CreatedShare) =>
          tripIds.includes(saved.trip_id) && !shares.has(saved.share_id);
        setSavedByRequest((current) =>
          Object.fromEntries(
            Object.entries(current).map(([requestId, saved]) => [
              requestId,
              versions.get(requestId) !== savedVersions.current.get(requestId)
                ? saved
                : discarded(saved)
                  ? { ...saved, status: 'DISCARDED' }
                  : { ...saved, ...shares.get(saved.share_id) },
            ]),
          ),
        );
      },
      (error: unknown) => {
        if (generation === refreshGeneration.current) setRefreshError(errorGuidance(error));
      },
    );
  }, []);

  useFocusEffect(
    useCallback(() => {
      refreshShares();
      return () => {
        refreshGeneration.current += 1;
      };
    }, [refreshShares]),
  );

  const { mode, input, sharedText, editing } = draft;
  // 목록을 읽는 동안에는 주소의 여행방이 내 여행방인지 모르므로 고르지 않은 것으로 본다.
  // 읽은 목록에 없는 여행방(잘못된 주소, 나간 여행방)도 고르지 않은 것으로 본다.
  // 목록을 읽지 못했으면 연결 없이도 보관할 수 있게 그대로 쓴다(D39).
  const tripId =
    tripsState === null ||
    ('trips' in tripsState && !tripsState.trips.some((trip) => trip.trip_id === draft.tripId))
      ? null
      : draft.tripId;
  const value = input.trim();
  const canSave = tripId !== null && value.length > 0;
  const pending = outbox.items.filter(
    (item) => item.rejection === undefined && item.trip_id !== null,
  );
  // 여행방을 고르지 않은 받은 공유. 입력에 채운 항목은 빼고 보여 주고, 입력을 지우면 다시 보여 준다.
  const unassigned = outbox.items.filter(
    (item) =>
      item.trip_id === null && !(item.client_request_id === draft.received && input.length > 0),
  );
  const rejected = outbox.items.filter((item) => item.rejection !== undefined);
  const storageMessage =
    storageFailed || receiveFailed || outbox.issue === 'io'
      ? '보관함 파일을 읽거나 저장하지 못했어요. 다시 시도해 주세요.'
      : outbox.issue === 'damaged'
        ? '보관함 파일이 손상됐어요. 읽을 수 있는 요청은 보관함에 남겨 두었어요.'
        : null;

  function changeDraft(changes: Partial<Draft>) {
    awaiting.current = null;
    setDraft((current) => ({ ...current, ...changes }));
  }

  function save() {
    if (tripId === null || !canSave || savedDraft.current === draft) return;
    try {
      const item = addToOutbox(
        tripId,
        draft.fromSharedText ? { text: input } : shareRequest(mode, value, sharedText),
        editing?.client_request_id ?? draft.received,
      );
      savedDraft.current = draft;
      awaiting.current = {
        requestId: item.client_request_id,
        openPlace: draft.fromShareMenu === true,
      };
      // 보관하지 못해 OS 저장소에 남긴 받은 값을 이제 보관했으니 지운다. 다음 실행에서 다시 받지 않는다(D48).
      if (draft.fromShareMenu && draft.received === undefined) clearIncomingShare();
      setDraft({ tripId, mode, input: '' });
      setStorageFailed(false);
      setReceiveFailed(false);
    } catch {
      setStorageFailed(true);
      setOutbox(readOutbox());
      return;
    }
    setOutbox(readOutbox());
    sync.current?.flush();
  }

  function remove(item: OutboxItem) {
    try {
      removeFromOutbox(item.client_request_id);
      setStorageFailed(false);
    } catch {
      setStorageFailed(true);
    }
    setOutbox(readOutbox());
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
      <View style={layoutStyles.screen}>
        <View style={styles.intro}>
          <Text style={textStyles.subheading}>공유를 담을 여행방을 먼저 만들어 주세요.</Text>
          {value ? (
            <Text style={textStyles.secondary} numberOfLines={2}>
              {value}
            </Text>
          ) : null}
        </View>
        <CreateTripForm onCreated={tripCreated} />
      </View>
    );
  }

  const current = MODES.find((item) => item.mode === mode) ?? MODES[0];
  // 주요 버튼이 카드마다 붙지 않도록 가장 최근에 저장한 항목의 '장소 확인하기'만 강조한다.
  const latestSavedId = Object.entries(savedByRequest)
    .filter(
      ([, saved]) =>
        saved.status !== 'DISCARDED' &&
        !(saved.status === 'CONFIRMED' && saved.candidate_id !== null),
    )
    .pop()?.[0];

  return (
    <ScrollView style={layoutStyles.screen} contentContainerStyle={layoutStyles.content}>
      <View style={styles.group}>
        <Text style={textStyles.label}>여행방</Text>
        {tripsState === null ? (
          <ActivityIndicator accessibilityLabel="여행방 불러오는 중" color={colors.primary} />
        ) : 'error' in tripsState ? (
          <View style={styles.group}>
            <Notice accessibilityRole="alert">{tripsState.error}</Notice>
            <Button
              title="다시 시도"
              variant="secondary"
              onPress={() => {
                setTripsState(null);
                setTripsAttempt(tripsAttempt + 1);
              }}
            />
          </View>
        ) : (
          <View style={layoutStyles.chips} accessibilityRole="radiogroup">
            {tripsState.trips.map((trip) => {
              const selected = trip.trip_id === tripId;
              return (
                <Chip
                  key={trip.trip_id}
                  label={trip.name}
                  selected={selected}
                  accessibilityRole="radio"
                  accessibilityState={{ checked: selected }}
                  onPress={() => changeDraft({ tripId: trip.trip_id })}
                />
              );
            })}
          </View>
        )}
      </View>

      <View style={styles.tabs} accessibilityRole="tablist">
        {MODES.map((item) => {
          const selected = item.mode === mode;
          return (
            <Touchable
              key={item.mode}
              accessibilityRole="tab"
              accessibilityState={{ selected }}
              onPress={() => changeDraft({ mode: item.mode, noLink: false })}
              style={[styles.tab, selected && styles.tabSelected]}
            >
              <Text style={[styles.tabLabel, selected && styles.tabLabelSelected]}>
                {item.label}
              </Text>
            </Touchable>
          );
        })}
      </View>
      <TextField
        accessibilityLabel={current.label}
        placeholder={current.placeholder}
        value={input}
        // 고친 입력은 더 이상 OS가 넘긴 원문이 아니므로 붙여넣기와 같은 규칙으로 보낸다.
        onChangeText={(text) => changeDraft({ input: text, fromSharedText: false })}
        autoCapitalize="none"
        autoCorrect={false}
        multiline
        keyboardType={mode === 'link' ? 'url' : 'default'}
        invalid={editing !== undefined}
      />
      {mode === 'link' && sharedText ? (
        // 링크와 함께 받은 글은 저장할 때 단서로 같이 보낸다(D42). 보내기 전에 보고 지울 수 있게 한다.
        <Card>
          <Text style={textStyles.label}>함께 받은 글</Text>
          <Text style={textStyles.secondary} numberOfLines={3}>
            {sharedText}
          </Text>
          <Button
            title="함께 받은 글 지우기"
            variant="ghost"
            onPress={() => changeDraft({ sharedText: null })}
          />
        </Card>
      ) : null}
      {draft.noLink ? (
        <Notice tone="info" accessibilityRole="alert">
          링크를 찾지 못했어요. 장소명으로 검색할게요.
        </Notice>
      ) : null}
      {editing ? <Notice accessibilityRole="alert">{rejectionGuidance(editing)}</Notice> : null}
      <Button
        title={draft.fromShareMenu ? '장소 확인' : '저장'}
        onPress={save}
        disabled={!canSave}
      />
      {editing ? (
        <Button
          title="수정 취소"
          variant="ghost"
          onPress={() => changeDraft({ editing: undefined, input: '', sharedText: null })}
        />
      ) : null}

      {refreshError ? (
        <View style={styles.group}>
          <Notice accessibilityRole="alert">{refreshError}</Notice>
          <Button title="공유 상태 다시 불러오기" variant="secondary" onPress={refreshShares} />
        </View>
      ) : null}
      {Object.entries(savedByRequest).map(([requestId, saved]) => {
        // 클로저 안에서도 null이 아님을 유지하도록 지역 상수로 받는다.
        const candidateId = saved.candidate_id;
        return (
          <Card key={requestId} accessibilityLiveRegion="polite">
            {saved.status === 'CONFIRMED' && candidateId !== null ? (
              // 이미 후보가 된 링크를 다시 공유했다. 확정된 항목은 다시 해석하지 않고 후보 상세로 안내한다(D22).
              <>
                <Text style={textStyles.subheading}>이미 후보에 있어요</Text>
                <Text style={textStyles.secondary} numberOfLines={1}>
                  {saved.source_url ?? saved.shared_text}
                </Text>
                <Button
                  title="후보 보기"
                  variant="secondary"
                  onPress={() =>
                    router.push({
                      pathname: '/candidates/[candidateId]',
                      params: { candidateId },
                    })
                  }
                />
              </>
            ) : saved.status === 'DISCARDED' ? (
              // 버린 항목은 해석·확정할 수 없다(api.md 8.1). 장소 확인하기를 두지 않는다.
              <>
                <Text style={textStyles.subheading}>버린 공유 항목이에요</Text>
                <Text style={textStyles.secondary} numberOfLines={1}>
                  {saved.source_url ?? saved.shared_text}
                </Text>
              </>
            ) : (
              <>
                <Text style={textStyles.subheading}>저장했어요</Text>
                <Text style={textStyles.secondary} numberOfLines={1}>
                  {saved.source_url ?? saved.shared_text}
                </Text>
                <Button
                  title="장소 확인하기"
                  variant={requestId === latestSavedId ? 'primary' : 'secondary'}
                  disabled={staleTrips.has(saved.trip_id)}
                  onPress={() => openPlace(saved)}
                />
              </>
            )}
          </Card>
        );
      })}

      {storageMessage ? <Notice accessibilityRole="alert">{storageMessage}</Notice> : null}
      {pending.length > 0 || storageMessage ? (
        <Card>
          {pending.length > 0 ? (
            <Text style={textStyles.subheading}>연결되면 자동으로 저장할게요.</Text>
          ) : null}
          {pending.map((item) => (
            <Text key={item.client_request_id} style={textStyles.secondary} numberOfLines={1}>
              {item.url ?? item.text}
            </Text>
          ))}
          <Button title="다시 보내기" variant="secondary" onPress={() => sync.current?.flush()} />
        </Card>
      ) : null}
      {unassigned.map((item) => {
        const label = item.url ?? item.text;
        const name = shortLabel(label ?? '');
        return (
          <Card key={item.client_request_id}>
            <Text style={textStyles.subheading}>여행방을 고르지 않은 공유</Text>
            <Text style={textStyles.secondary} numberOfLines={2}>
              {label}
            </Text>
            <View style={layoutStyles.buttonRow}>
              <Button
                title="이어서 쓰기"
                variant="secondary"
                accessibilityLabel={`${name} 이어서 쓰기`}
                onPress={() => {
                  awaiting.current = null;
                  setDraft((current) =>
                    incomingDraft(item, current.tripId, item.client_request_id),
                  );
                }}
                disabled={input.length > 0 || editing !== undefined}
                style={layoutStyles.flex}
              />
              <Button
                title="삭제"
                variant="danger"
                accessibilityLabel={`${name} 삭제`}
                onPress={() => remove(item)}
                style={layoutStyles.flex}
              />
            </View>
          </Card>
        );
      })}
      {rejected
        .filter((item) => item.client_request_id !== editing?.client_request_id)
        .map((item) => {
          const label = item.url ?? item.text;
          const name = shortLabel(label ?? '');
          return (
            <Card key={item.client_request_id}>
              <Text style={textStyles.subheading}>{label}</Text>
              <Text style={textStyles.fieldError}>{rejectionGuidance(item)}</Text>
              <View style={layoutStyles.buttonRow}>
                <Button
                  title="수정하기"
                  variant="secondary"
                  accessibilityLabel={`${name} 수정하기`}
                  onPress={() => {
                    awaiting.current = null;
                    setDraft(editDraft(item));
                  }}
                  disabled={input.length > 0 || editing !== undefined}
                  style={layoutStyles.flex}
                />
                <Button
                  title="삭제"
                  variant="danger"
                  accessibilityLabel={`${name} 삭제`}
                  onPress={() => remove(item)}
                  style={layoutStyles.flex}
                />
              </View>
            </Card>
          );
        })}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  intro: { gap: spacing.xs, paddingHorizontal: spacing.xl, paddingTop: spacing.xl },
  group: { gap: spacing.sm },
  /** 링크·장소명 전환 탭. 고른 탭은 고른 칩과 같이 기본 색 면에 흰 글자로 둔다(탭 바탕과 10.39:1). */
  tabs: {
    flexDirection: 'row',
    padding: spacing.xs,
    borderRadius: radius.md,
    backgroundColor: colors.surfaceMuted,
  },
  tab: {
    flex: 1,
    minHeight: touchTarget,
    alignItems: 'center',
    justifyContent: 'center',
    borderRadius: radius.sm,
  },
  tabSelected: { backgroundColor: colors.primary },
  // 보조 글자색은 옅은 녹색 면에서 4.5:1에 못 미쳐 고르지 않은 탭도 기본 글자색을 쓴다.
  tabLabel: { ...typography.body, color: colors.text },
  tabLabelSelected: { ...typography.bodyStrong, color: colors.onPrimary },
});
