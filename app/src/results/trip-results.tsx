import { Link, useFocusEffect } from 'expo-router';
import { useCallback, useState, type ReactNode } from 'react';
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
  needsReload,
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

/** 어려워요나 미투표자가 있으면 확정 전에 확인을 받는다(설계서 10.3, TC-21). */
function needsConfirmation(item: ResultItem): boolean {
  return item.hard > 0 || item.not_voted > 0;
}

export function TripResults({ tripId }: { tripId: string }) {
  const [state, setState] = useState<ScreenState>({ kind: 'loading' });
  const [lowInterestOpen, setLowInterestOpen] = useState(false);
  const [confirming, setConfirming] = useState<ResultItem | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const pending = usePendingDecisions();
  const begin = useLatestRequest();

  const load = useCallback(() => {
    const isCurrent = begin();
    // 다시 읽으면 이전 확정·확정 취소 실패 안내는 지운다.
    setActionError(null);
    setState({ kind: 'loading' });
    Promise.all([getTrip(tripId), getResults(tripId)]).then(
      ([trip, results]) => {
        if (!isCurrent()) return;
        setState({ kind: 'ready', data: { role: trip.my_role, results, memos: {} } });

        // 조율 필요 후보의 메모는 후보 상세에서 가져온다(D16, 작성자 없음).
        for (const { candidate_id } of results.needs_discussion) {
          getCandidate(candidate_id)
            .then(
              ({ hard_memos }) => hard_memos,
              () => null,
            )
            .then((memos) => {
              if (!isCurrent()) return;
              setState((previous) => {
                if (previous.kind !== 'ready') return previous;
                return {
                  kind: 'ready',
                  data: {
                    ...previous.data,
                    memos: { ...previous.data.memos, [candidate_id]: memos },
                  },
                };
              });
            });
        }
      },
      (error: unknown) => {
        if (isCurrent()) setState({ kind: 'failed', message: errorGuidance(error) });
      },
    );
  }, [begin, tripId]);

  useFocusEffect(
    useCallback(() => {
      const unsubscribe = onDecisionSettled((settledTripId, outcome) => {
        if (settledTripId !== tripId) return;
        // 연결 실패처럼 서버 상태가 그대로인 실패는 지금 목록을 둔 채 안내만 한다.
        // load()가 이전 안내를 지우므로 이번 실패 안내는 load() 뒤에 둔다.
        if (needsReload(outcome)) load();
        if (!outcome.ok) setActionError(errorGuidance(outcome.error));
      });
      load();
      return () => {
        unsubscribe();
        setConfirming(null);
      };
    }, [load, tripId]),
  );

  function decide(item: ResultItem, action: DecisionAction) {
    setConfirming(null);
    setActionError(null);
    sendDecision(tripId, item.candidate_id, action);
  }

  const isHost = state.kind === 'ready' && state.data.role === 'HOST';

  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
      <Link href={{ pathname: '/trips/[tripId]/decisions', params: { tripId } }} asChild>
        <Pressable accessibilityRole="link">
          <Text style={styles.link}>확정 목록 보기</Text>
        </Pressable>
      </Link>
      {/* 다시 읽기가 실패하면 그 안내와 '다시 시도'만 보여 준다. */}
      {actionError && state.kind !== 'failed' ? (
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
                {/* 합의 가능은 맨 위에 두고 확정을 추천한다(설계서 10.3). */}
                {key === 'agreeable' ? <Text style={styles.details}>확정 추천</Text> : null}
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
