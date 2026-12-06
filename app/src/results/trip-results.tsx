import { Link, useFocusEffect } from 'expo-router';
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';
import {
  ActivityIndicator,
  Button,
  Modal,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from 'react-native';

import { getCandidate, getResults, getTrip } from '@/api/endpoints';
import { errorGuidance } from '@/api/error-guidance';
import type { HardMemo, ResultItem, Results, Role } from '@/api/types';
import { CATEGORY_LABELS } from '@/resolve/labels';
import { useLatestRequest } from '@/resolve/latest-request';

import {
  onDecisionSettled,
  sendDecision,
  usePendingDecisions,
  type DecisionAction,
} from './decision-requests';
import { HARD_REASON_LABELS, RESULT_GROUPS, hardReasonText } from './labels';

type Loaded = {
  role: Role;
  results: Results;
  /** 조율 필요 후보의 '어려워요' 메모. 불러오지 못했으면 null이다. */
  memos: Record<string, HardMemo[] | null>;
};

type ScreenState =
  { kind: 'loading' } | { kind: 'failed'; message: string } | { kind: 'ready'; data: Loaded };

/**
 * 방장 여부(여행방 상세)와 집계 결과를 함께 불러온다.
 * 집계 결과에는 메모가 없으므로 조율 필요 후보의 메모는 후보 상세에서 가져온다(D16, 작성자 없음).
 */
async function loadResults(tripId: string): Promise<Loaded> {
  const [trip, results] = await Promise.all([getTrip(tripId), getResults(tripId)]);
  const details = await Promise.allSettled(
    results.needs_discussion.map((item) => getCandidate(item.candidate_id)),
  );
  const memos = Object.fromEntries(
    results.needs_discussion.map((item, index) => {
      const detail = details[index];
      return [item.candidate_id, detail.status === 'fulfilled' ? detail.value.hard_memos : null];
    }),
  );
  return { role: trip.my_role, results, memos };
}

/** 어려워요나 미투표자가 있으면 확정 전에 확인을 받는다(설계서 10.3, TC-21). */
function needsConfirmation(item: ResultItem): boolean {
  return item.hard > 0 || item.not_voted > 0;
}

export function TripResults({ tripId }: { tripId: string }) {
  const [state, setState] = useState<ScreenState>({ kind: 'loading' });
  const [lowInterestOpen, setLowInterestOpen] = useState(false);
  const [confirming, setConfirming] = useState<ResultItem | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const focused = useRef(false);
  const pending = usePendingDecisions();
  const begin = useLatestRequest();

  const load = useCallback(() => {
    const isCurrent = begin();
    setState({ kind: 'loading' });
    loadResults(tripId).then(
      (data) => {
        if (isCurrent()) setState({ kind: 'ready', data });
      },
      (error: unknown) => {
        if (isCurrent()) setState({ kind: 'failed', message: errorGuidance(error) });
      },
    );
  }, [begin, tripId]);

  useFocusEffect(
    useCallback(() => {
      focused.current = true;
      setActionError(null);
      load();
      return () => {
        focused.current = false;
        setConfirming(null);
      };
    }, [load]),
  );

  // 확정·확정 취소가 끝나면(이 화면이 보낸 요청이 아니어도) 최신 결과를 다시 불러온다.
  useEffect(
    () =>
      onDecisionSettled((settledTripId) => {
        if (settledTripId === tripId && focused.current) load();
      }),
    [load, tripId],
  );

  function decide(item: ResultItem, action: DecisionAction) {
    setConfirming(null);
    setActionError(null);
    sendDecision(tripId, item.candidate_id, action)?.catch((error: unknown) => {
      setActionError(errorGuidance(error));
    });
  }

  const isHost = state.kind === 'ready' && state.data.role === 'HOST';

  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
      <Link href={{ pathname: '/trips/[tripId]/decisions', params: { tripId } }} asChild>
        <Pressable accessibilityRole="link">
          <Text style={styles.link}>확정 목록 보기</Text>
        </Pressable>
      </Link>
      {actionError ? (
        <Text style={styles.error} accessibilityRole="alert">
          {actionError}
        </Text>
      ) : null}
      {state.kind === 'loading' ? (
        <ActivityIndicator accessibilityLabel="결과 불러오는 중" />
      ) : state.kind === 'failed' ? (
        <View style={styles.section}>
          <Text style={styles.error} accessibilityRole="alert">
            {state.message}
          </Text>
          <Button title="다시 시도" onPress={load} />
        </View>
      ) : isEmpty(state.data.results) ? (
        <Text style={styles.details}>아직 후보가 없어요.</Text>
      ) : (
        RESULT_GROUPS.map(({ key, label }) => {
          const items = state.data.results[key];
          const collapsible = key === 'low_interest';
          const open = !collapsible || lowInterestOpen;
          return (
            <View key={key} style={styles.section}>
              <View style={styles.groupHeader}>
                <Text style={styles.heading} accessibilityRole="header">
                  {`${label} ${items.length}`}
                </Text>
                {collapsible && items.length > 0 ? (
                  <Button
                    title={open ? '접기' : '펼치기'}
                    accessibilityLabel={`${label} ${open ? '접기' : '펼치기'}`}
                    onPress={() => setLowInterestOpen(!open)}
                  />
                ) : null}
              </View>
              {items.length === 0 ? <Text style={styles.details}>후보가 없어요.</Text> : null}
              {open
                ? items.map((item) => (
                    <ResultCard
                      key={item.candidate_id}
                      item={item}
                      memberCount={state.data.results.member_count}
                      memos={
                        key === 'needs_discussion' ? state.data.memos[item.candidate_id] : undefined
                      }
                    >
                      {isHost ? (
                        <DecisionButton
                          item={item}
                          pending={pending.has(item.candidate_id)}
                          onConfirm={() =>
                            needsConfirmation(item) ? setConfirming(item) : decide(item, 'confirm')
                          }
                          onUnconfirm={() => decide(item, 'unconfirm')}
                        />
                      ) : null}
                    </ResultCard>
                  ))
                : null}
            </View>
          );
        })
      )}
      {confirming ? (
        <ConfirmDialog
          item={confirming}
          pending={pending.has(confirming.candidate_id)}
          onConfirm={() => decide(confirming, 'confirm')}
          onCancel={() => setConfirming(null)}
        />
      ) : null}
    </ScrollView>
  );
}

function isEmpty(results: Results): boolean {
  return RESULT_GROUPS.every(({ key }) => results[key].length === 0);
}

function hardText(item: ResultItem): string {
  return `어려워요 ${item.hard}명: ${hardReasonText(item.hard_reasons)}`;
}

function ResultCard({
  item,
  memberCount,
  memos,
  children,
}: {
  item: ResultItem;
  memberCount: number;
  /** 조율 필요 묶음에서만 준다. null은 메모를 불러오지 못했다는 뜻이다. */
  memos?: HardMemo[] | null;
  children?: ReactNode;
}) {
  return (
    <View style={styles.card}>
      <Link
        href={{ pathname: '/candidates/[candidateId]', params: { candidateId: item.candidate_id } }}
        asChild
      >
        <Pressable accessibilityRole="link" accessibilityHint="후보 상세 보기">
          <Text style={styles.title}>{item.name}</Text>
        </Pressable>
      </Link>
      <Text style={styles.details}>
        {item.categories.map((category) => CATEGORY_LABELS[category]).join(' · ')}
        {item.status === 'CONFIRMED' ? ' · 확정됨' : ''}
      </Text>
      <Text style={styles.details}>
        {`가고 싶어요 ${item.want} · 상관없어요 ${item.neutral} · 어려워요 ${item.hard}`}
      </Text>
      <Text style={styles.details}>
        {`의사 표시 ${item.voted}/${memberCount}명 · 미투표 ${item.not_voted}명`}
      </Text>
      {item.hard > 0 ? <Text style={styles.hard}>{hardText(item)}</Text> : null}
      {memos === null ? <Text style={styles.details}>메모를 불러오지 못했어요.</Text> : null}
      {memos?.map((memo, index) => (
        <Text key={index} style={styles.memo}>
          {`${HARD_REASON_LABELS[memo.reason]}: ${memo.memo}`}
        </Text>
      ))}
      {children}
    </View>
  );
}

/** 방장에게만 보이는 확정·확정 취소 버튼. 같은 후보의 요청이 끝날 때까지 잠근다. */
function DecisionButton({
  item,
  pending,
  onConfirm,
  onUnconfirm,
}: {
  item: ResultItem;
  pending: boolean;
  onConfirm: () => void;
  onUnconfirm: () => void;
}) {
  return item.status === 'CONFIRMED' ? (
    <Button
      title={pending ? '처리하는 중' : '확정 취소'}
      accessibilityLabel={`${item.name} 확정 취소`}
      color="#b3261e"
      disabled={pending}
      onPress={onUnconfirm}
    />
  ) : (
    <Button
      title={pending ? '처리하는 중' : '확정'}
      accessibilityLabel={`${item.name} 확정`}
      disabled={pending}
      onPress={onConfirm}
    />
  );
}

/** 조율 필요 후보는 어려워요 사유를, 미투표자가 있는 후보는 미투표 인원을 다시 보여 준다. */
function ConfirmDialog({
  item,
  pending,
  onConfirm,
  onCancel,
}: {
  item: ResultItem;
  pending: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  return (
    <Modal visible transparent animationType="fade" onRequestClose={onCancel}>
      <View style={styles.backdrop}>
        <View style={styles.dialog} accessibilityViewIsModal>
          <Text style={styles.heading} accessibilityRole="header">
            이 후보를 확정할까요?
          </Text>
          <Text style={styles.title}>{item.name}</Text>
          {item.hard > 0 ? <Text style={styles.hard}>{hardText(item)}</Text> : null}
          {item.not_voted > 0 ? (
            <Text style={styles.details}>
              {`아직 의사를 표시하지 않은 사람이 ${item.not_voted}명 있어요.`}
            </Text>
          ) : null}
          <Button title="그래도 확정" disabled={pending} onPress={onConfirm} />
          <Button title="취소" onPress={onCancel} />
        </View>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: '#f3f6fa' },
  content: { gap: 16, padding: 20 },
  section: { gap: 8 },
  groupHeader: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  heading: { fontSize: 18, fontWeight: '700', color: '#1f2d3d' },
  card: {
    gap: 6,
    padding: 16,
    borderWidth: 1,
    borderColor: '#dce4ee',
    borderRadius: 12,
    backgroundColor: '#fff',
  },
  title: { fontSize: 16, fontWeight: '700', color: '#1456ad' },
  link: { fontSize: 15, fontWeight: '600', color: '#1456ad' },
  details: { fontSize: 14, color: '#475b72' },
  hard: { fontSize: 14, fontWeight: '600', color: '#8a4b00' },
  memo: { fontSize: 14, color: '#475b72', paddingLeft: 8 },
  error: { fontSize: 14, color: '#b3261e' },
  backdrop: {
    flex: 1,
    justifyContent: 'center',
    padding: 24,
    backgroundColor: 'rgba(0, 0, 0, 0.4)',
  },
  dialog: { gap: 10, padding: 20, borderRadius: 12, backgroundColor: '#fff' },
});
