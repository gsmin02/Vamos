import { Link, useFocusEffect } from 'expo-router';
import { useCallback, useRef, useState } from 'react';
import {
  ActivityIndicator,
  Button,
  FlatList,
  Pressable,
  StyleSheet,
  Text,
  View,
} from 'react-native';

import { discardShare, listShares } from '@/api/endpoints';
import { errorGuidance } from '@/api/error-guidance';
import type { Share } from '@/api/types';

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
      style={styles.screen}
      contentContainerStyle={styles.content}
      ListEmptyComponent={
        state.kind === 'loading' ? (
          <ActivityIndicator accessibilityLabel="미확인 항목 불러오는 중" />
        ) : state.kind === 'failed' ? (
          <View>
            <Text style={styles.error} accessibilityRole="alert">
              {state.message}
            </Text>
            <Button title="다시 시도" onPress={load} />
          </View>
        ) : (
          <Text style={styles.details}>미확인 항목이 없어요.</Text>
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
          <Pressable
            accessibilityRole="link"
            accessibilityHint="장소 확인 화면에서 다시 시도"
            disabled={locked}
          >
            <Text numberOfLines={2} style={styles.title}>
              {title}
            </Text>
            {share.source_url && share.source_url !== title ? (
              <Text numberOfLines={1} style={styles.details}>
                {share.source_url}
              </Text>
            ) : null}
            <Text style={styles.details}>
              {SOURCE_LABELS[share.source_type]}
              {status ? ` · ${UNRESOLVED_STATUS_LABELS[status]}` : ''}
            </Text>
          </Pressable>
        );

        return (
          <View style={styles.card}>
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
            {confirming ? (
              <>
                <Text style={styles.details}>이 공유 항목을 버릴까요?</Text>
                {discardError ? (
                  <Text style={styles.error} accessibilityRole="alert">
                    {discardError}
                  </Text>
                ) : null}
                <Button
                  title={discarding ? '버리는 중' : '항목 버리기'}
                  color="#b3261e"
                  disabled={discarding}
                  onPress={() => discard(share.share_id)}
                />
                <Button title="취소" disabled={discarding} onPress={() => setDiscardId(null)} />
              </>
            ) : (
              <Button
                title="버리기"
                accessibilityLabel={`${shortLabel(title)} 버리기`}
                disabled={discarding}
                onPress={() => {
                  setDiscardError(null);
                  setDiscardId(share.share_id);
                }}
              />
            )}
          </View>
        );
      }}
    />
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: '#f3f6fa' },
  content: { gap: 12, padding: 20 },
  card: {
    gap: 8,
    padding: 16,
    borderWidth: 1,
    borderColor: '#dce4ee',
    borderRadius: 12,
    backgroundColor: '#fff',
  },
  title: { fontSize: 16, fontWeight: '700', color: '#1456ad' },
  details: { fontSize: 14, color: '#475b72' },
  error: { fontSize: 14, color: '#b3261e' },
});
