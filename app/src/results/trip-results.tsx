import { Link, useFocusEffect } from 'expo-router';
import { useCallback, useState, type ReactNode } from 'react';
import { ActivityIndicator, Modal, ScrollView, StyleSheet, Text, View } from 'react-native';

import { getCandidate, getResults, getTrip } from '@/api/endpoints';
import { errorGuidance } from '@/api/error-guidance';
import type { HardMemo, ResultItem, Results, Role } from '@/api/types';
import { CATEGORY_LABELS } from '@/resolve/labels';
import { useLatestRequest } from '@/resolve/latest-request';
import {
  colors,
  radius,
  resultColors,
  spacing,
  touchTarget,
  typography,
  voteColors,
} from '@/theme/tokens';
import { Badge } from '@/ui/badge';
import { Button } from '@/ui/button';
import { Card } from '@/ui/card';
import { EmptyState } from '@/ui/empty-state';
import { Notice } from '@/ui/notice';
import { SectionHeader } from '@/ui/section-header';
import { layoutStyles, textStyles } from '@/ui/styles';
import { Touchable } from '@/ui/touchable';
import { VoteBar } from '@/ui/vote-bar';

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
    <ScrollView style={layoutStyles.screen} contentContainerStyle={layoutStyles.content}>
      <Link href={{ pathname: '/trips/[tripId]/decisions', params: { tripId } }} asChild>
        <Touchable accessibilityRole="link" style={styles.topLink}>
          <Text style={textStyles.link}>확정 목록 보기</Text>
        </Touchable>
      </Link>
      {/* 다시 읽기가 실패하면 그 안내와 '다시 시도'만 보여 준다. */}
      {actionError && state.kind !== 'failed' ? (
        <Notice accessibilityRole="alert">{actionError}</Notice>
      ) : null}
      {state.kind === 'loading' ? (
        <ActivityIndicator
          accessibilityLabel="결과 불러오는 중"
          color={colors.primary}
          style={styles.loading}
        />
      ) : state.kind === 'failed' ? (
        <View style={styles.section}>
          <Notice accessibilityRole="alert">{state.message}</Notice>
          <Button title="다시 시도" variant="secondary" onPress={load} />
        </View>
      ) : isEmpty(state.data.results) ? (
        <EmptyState title="아직 후보가 없어요." />
      ) : (
        RESULT_GROUPS.map(({ key, label }) => {
          const items = state.data.results[key];
          const collapsible = key === 'low_interest';
          const open = !collapsible || lowInterestOpen;
          return (
            <View key={key} style={styles.section}>
              {/* 묶음은 제목 앞 막대의 색으로도 구분한다. 합의 가능은 녹색, 조율 필요는 주황, 관심 낮음은 회녹색이다. */}
              <SectionHeader title={`${label} ${items.length}`} markerColor={resultColors[key]}>
                {/* 합의 가능은 맨 위에 두고 확정을 추천한다(설계서 10.3). */}
                {key === 'agreeable' ? <Badge label="확정 추천" /> : null}
                {collapsible && items.length > 0 ? (
                  <Button
                    title={open ? '접기' : '펼치기'}
                    variant="ghost"
                    accessibilityLabel={`${label} ${open ? '접기' : '펼치기'}`}
                    onPress={() => setLowInterestOpen(!open)}
                    style={styles.toggle}
                  />
                ) : null}
              </SectionHeader>
              {items.length === 0 ? <Text style={textStyles.secondary}>후보가 없어요.</Text> : null}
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
                          recommended={key === 'agreeable'}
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
    <Card>
      <View style={styles.cardHeading}>
        <Link
          href={{
            pathname: '/candidates/[candidateId]',
            params: { candidateId: item.candidate_id },
          }}
          asChild
        >
          <Touchable
            accessibilityRole="link"
            accessibilityHint="후보 상세 보기"
            style={styles.nameLink}
          >
            <Text style={styles.name}>{item.name}</Text>
          </Touchable>
        </Link>
        {item.status === 'CONFIRMED' ? <Badge label="확정됨" /> : null}
      </View>
      {/* 범주와 참여 현황은 한 줄에 둔다. 폭이 모자라면 참여 현황이 다음 줄로 넘어간다. */}
      <View style={styles.meta}>
        <Text style={textStyles.caption}>
          {item.categories.map((category) => CATEGORY_LABELS[category]).join(' · ')}
        </Text>
        <Text style={textStyles.caption}>
          {`의사 표시 ${item.voted}/${memberCount}명 · 미투표 ${item.not_voted}명`}
        </Text>
      </View>
      <View style={styles.votes}>
        <VoteBar
          want={item.want}
          neutral={item.neutral}
          hard={item.hard}
          notVoted={item.not_voted}
        />
        {/* 한 문장으로 읽히도록 글자 하나에 두고, 의사 종류만 막대와 같은 색으로 나눈다. */}
        {/* 0명인 의사는 강조하지 않는다. 어려워요가 없는데 주의 색이 보이면 잘못된 신호가 된다. */}
        <Text style={styles.voteCounts}>
          <Text style={item.want > 0 ? styles.voteWant : null}>{`가고 싶어요 ${item.want}`}</Text>
          {' · '}
          <Text style={item.neutral > 0 ? styles.voteNeutral : null}>
            {`상관없어요 ${item.neutral}`}
          </Text>
          {' · '}
          <Text style={item.hard > 0 ? styles.voteHard : null}>{`어려워요 ${item.hard}`}</Text>
        </Text>
      </View>
      {item.hard > 0 ? <Text style={styles.hard}>{hardText(item)}</Text> : null}
      {memos === null ? <Text style={textStyles.secondary}>메모를 불러오지 못했어요.</Text> : null}
      {memos?.map((memo, index) => (
        <Text key={index} style={styles.memo}>
          {`${HARD_REASON_LABELS[memo.reason]}: ${memo.memo}`}
        </Text>
      ))}
      {children}
    </Card>
  );
}

/** 방장에게만 보이는 확정·확정 취소 버튼. 같은 후보의 요청이 끝날 때까지 잠근다. */
function DecisionButton({
  item,
  recommended,
  pending,
  onConfirm,
  onUnconfirm,
}: {
  item: ResultItem;
  /** 확정을 추천하는 묶음(합의 가능)이면 확정을 주요 버튼으로 강조한다. */
  recommended: boolean;
  pending: boolean;
  onConfirm: () => void;
  onUnconfirm: () => void;
}) {
  return item.status === 'CONFIRMED' ? (
    <Button
      title={pending ? '처리하는 중' : '확정 취소'}
      variant="danger"
      accessibilityLabel={`${item.name} 확정 취소`}
      disabled={pending}
      onPress={onUnconfirm}
    />
  ) : (
    <Button
      title={pending ? '처리하는 중' : '확정'}
      variant={recommended ? 'primary' : 'secondary'}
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
          <Text style={textStyles.heading} accessibilityRole="header">
            이 후보를 확정할까요?
          </Text>
          <Text style={textStyles.subheading}>{item.name}</Text>
          {item.hard > 0 ? <Text style={styles.hard}>{hardText(item)}</Text> : null}
          {item.not_voted > 0 ? (
            <Text style={textStyles.secondary}>
              {`아직 의사를 표시하지 않은 사람이 ${item.not_voted}명 있어요.`}
            </Text>
          ) : null}
          <View style={styles.dialogButtons}>
            <Button title="취소" variant="secondary" onPress={onCancel} style={layoutStyles.flex} />
            <Button
              title="그래도 확정"
              disabled={pending}
              onPress={onConfirm}
              style={layoutStyles.flex}
            />
          </View>
        </View>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  loading: { paddingVertical: spacing.xxxl },
  section: { gap: spacing.sm },
  // 세 묶음이 한 화면에 들어오도록 줄 높이를 글자 높이로 줄인다. 누름 영역(44pt)은 그대로 두고,
  // 글자보다 큰 만큼을 음수 여백으로 둘레의 빈 곳(화면·카드의 안쪽 여백, 줄 사이 간격)에 겹친다.
  // 겹치는 곳에 다른 요소가 없으므로 누름 영역은 줄지 않는다.
  topLink: { ...layoutStyles.linkRow, alignSelf: 'flex-end', marginVertical: -spacing.sm },
  // 제목이 남는 폭을 차지하지 않으므로 접기·펼치기 버튼을 오른쪽 끝으로 민다.
  toggle: { marginLeft: 'auto', marginVertical: -spacing.sm, paddingHorizontal: spacing.sm },
  cardHeading: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm },
  nameLink: {
    flex: 1,
    minHeight: touchTarget,
    justifyContent: 'center',
    marginTop: -spacing.md,
    marginBottom: -spacing.sm,
  },
  name: { ...textStyles.subheading, textDecorationLine: 'underline' },
  meta: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    justifyContent: 'space-between',
    columnGap: spacing.md,
  },
  votes: { gap: spacing.xs },
  // 0명인 의사는 보조 글자색으로 두고, 0명이 아닌 의사만 그 의사의 색과 굵은 글자로 강조한다.
  voteCounts: { ...typography.detail, color: colors.textSecondary },
  voteWant: { ...typography.detailStrong, color: voteColors.want.text },
  voteNeutral: { ...typography.detailStrong, color: voteColors.neutral.text },
  voteHard: { ...typography.detailStrong, color: voteColors.hard.text },
  hard: { ...typography.bodyStrong, color: colors.accentText },
  /** 어려워요 메모. 주의 면 위에 주의 글자색으로 둔다. */
  memo: {
    ...typography.body,
    overflow: 'hidden',
    paddingHorizontal: spacing.md,
    paddingVertical: spacing.sm,
    borderRadius: radius.sm,
    backgroundColor: colors.accentSoft,
    color: colors.accentText,
  },
  backdrop: {
    flex: 1,
    justifyContent: 'center',
    padding: spacing.xxl,
    backgroundColor: colors.overlay,
  },
  dialog: {
    gap: spacing.md,
    padding: spacing.xl,
    borderRadius: radius.lg,
    backgroundColor: colors.surface,
  },
  dialogButtons: { flexDirection: 'row', gap: spacing.sm, paddingTop: spacing.sm },
});
