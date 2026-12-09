import { Link, useFocusEffect } from 'expo-router';
import { useCallback, useRef, useState } from 'react';
import { ActivityIndicator, FlatList, StyleSheet, Text, View } from 'react-native';

import { discardShare, listShares } from '@/api/endpoints';
import { errorGuidance } from '@/api/error-guidance';
import type { Share } from '@/api/types';
import { colors, spacing, touchTarget } from '@/theme/tokens';
import { Button } from '@/ui/button';
import { Card } from '@/ui/card';
import { EmptyState } from '@/ui/empty-state';
import { Notice } from '@/ui/notice';
import { layoutStyles, textStyles } from '@/ui/styles';
import { Touchable } from '@/ui/touchable';

import { SOURCE_LABELS, UNRESOLVED_STATUS_LABELS } from './labels';
import { useLatestRequest } from './latest-request';
import { shortLabel } from './text';

const STATUSES = ['RECEIVED', 'NEEDS_CONFIRMATION', 'NEEDS_INPUT'] as const;

type ListState =
  { kind: 'loading' } | { kind: 'failed'; message: string } | { kind: 'ready'; shares: Share[] };

export function UnresolvedList({ tripId }: { tripId: string }) {
  const [state, setState] = useState<ListState>({ kind: 'loading' });
  const [discardId, setDiscardId] = useState<string | null>(null);
  const [discarding, setDiscarding] = useState(false);
  const [discardError, setDiscardError] = useState<string | null>(null);
  const discardPending = useRef(false);
  const focused = useRef(false);
  const begin = useLatestRequest();

  const load = useCallback(() => {
    const isCurrent = begin();
    setState({ kind: 'loading' });
    if (!discardPending.current) {
      setDiscardId(null);
      setDiscardError(null);
    }
    listShares(tripId, STATUSES).then(
      ({ shares }) => {
        if (isCurrent()) setState({ kind: 'ready', shares });
      },
      (error: unknown) => {
        if (isCurrent()) setState({ kind: 'failed', message: errorGuidance(error) });
      },
    );
  }, [begin, tripId]);

  useFocusEffect(
    useCallback(() => {
      focused.current = true;
      load();
      return () => {
        focused.current = false;
      };
    }, [load]),
  );

  function discard(shareId: string) {
    if (discardPending.current) return;
    discardPending.current = true;
    const isCurrent = begin();
    setDiscarding(true);
    setDiscardError(null);
    discardShare(shareId).then(
      () => {
        discardPending.current = false;
        setDiscarding(false);
        if (!focused.current) return;
        if (!isCurrent()) {
          // 복귀하며 시작한 조회가 버리기 전 목록을 받았을 수 있다.
          load();
          return;
        }
        setState((current) =>
          current.kind === 'ready'
            ? {
                kind: 'ready',
                shares: current.shares.filter((share) => share.share_id !== shareId),
              }
            : current,
        );
        setDiscardId(null);
      },
      (error: unknown) => {
        discardPending.current = false;
        setDiscarding(false);
        if (focused.current) setDiscardError(errorGuidance(error));
      },
    );
  }

  return (
    <FlatList
      data={state.kind === 'ready' ? state.shares : []}
      keyExtractor={(share) => share.share_id}
      style={layoutStyles.screen}
      contentContainerStyle={layoutStyles.content}
      ListEmptyComponent={
        state.kind === 'loading' ? (
          <ActivityIndicator
            accessibilityLabel="미확인 항목 불러오는 중"
            color={colors.primary}
            style={styles.loading}
          />
        ) : state.kind === 'failed' ? (
          <View style={styles.failed}>
            <Notice accessibilityRole="alert">{state.message}</Notice>
            <Button title="다시 시도" variant="secondary" onPress={load} />
          </View>
        ) : (
          <EmptyState title="미확인 항목이 없어요." />
        )
      }
      renderItem={({ item: share }) => {
        const title =
          share.meta_title ||
          share.shared_text ||
          share.source_url ||
          SOURCE_LABELS[share.source_type];
        const status = STATUSES.find((value) => value === share.status);
        const confirming = discardId === share.share_id;
        const locked = confirming && discarding;
        const row = (
          <Touchable
            accessibilityRole="link"
            accessibilityHint="장소 확인 화면에서 다시 시도"
            disabled={locked}
            style={styles.row}
          >
            <Text numberOfLines={2} style={styles.title}>
              {title}
            </Text>
            {share.source_url && share.source_url !== title ? (
              <Text numberOfLines={1} style={textStyles.secondary}>
                {share.source_url}
              </Text>
            ) : null}
            <Text style={textStyles.caption}>
              {SOURCE_LABELS[share.source_type]}
              {status ? ` · ${UNRESOLVED_STATUS_LABELS[status]}` : ''}
            </Text>
          </Touchable>
        );

        return (
          <Card>
            {/* 버리기는 내용 오른쪽에 두어 카드가 한 줄 높이로 끝나게 한다. */}
            <View style={styles.top}>
              {locked ? (
                row
              ) : (
                <Link
                  href={{ pathname: '/shares/[shareId]', params: { shareId: share.share_id } }}
                  asChild
                >
                  {row}
                </Link>
              )}
              {confirming ? null : (
                <Button
                  title="버리기"
                  variant="ghost"
                  accessibilityLabel={`${shortLabel(title)} 버리기`}
                  disabled={discarding}
                  onPress={() => {
                    setDiscardError(null);
                    setDiscardId(share.share_id);
                  }}
                  style={styles.discard}
                />
              )}
            </View>
            {confirming ? (
              <View style={styles.confirm}>
                <Text style={textStyles.label}>이 공유 항목을 버릴까요?</Text>
                {discardError ? <Notice accessibilityRole="alert">{discardError}</Notice> : null}
                <View style={layoutStyles.buttonRow}>
                  <Button
                    title="취소"
                    variant="secondary"
                    disabled={discarding}
                    onPress={() => setDiscardId(null)}
                    style={layoutStyles.flex}
                  />
                  <Button
                    title={discarding ? '버리는 중' : '항목 버리기'}
                    variant="danger"
                    disabled={discarding}
                    onPress={() => discard(share.share_id)}
                    style={layoutStyles.flex}
                  />
                </View>
              </View>
            ) : null}
          </Card>
        );
      }}
    />
  );
}

const styles = StyleSheet.create({
  loading: { paddingVertical: spacing.xxxl },
  failed: { gap: spacing.md },
  // 카드의 주 영역 전체가 장소 확인으로 가는 링크다.
  top: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm },
  row: { flex: 1, gap: spacing.xs, minHeight: touchTarget, justifyContent: 'center' },
  // 제목에 밑줄을 두어 '버리기'만이 아니라 줄 전체를 누를 수 있음을 알린다(S9·S10의 후보 이름과 같다).
  title: { ...textStyles.subheading, textDecorationLine: 'underline' },
  confirm: {
    gap: spacing.sm,
    paddingTop: spacing.md,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: colors.border,
  },
  discard: { paddingHorizontal: spacing.sm },
});
