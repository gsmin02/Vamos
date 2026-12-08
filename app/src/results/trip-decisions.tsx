import { Link, useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import {
  ActivityIndicator,
  Button,
  Linking,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from 'react-native';

import { getDecisions } from '@/api/endpoints';
import { errorGuidance } from '@/api/error-guidance';
import type { DecidedCandidate, DecisionGroup } from '@/api/types';
import { CATEGORIES, CATEGORY_LABELS } from '@/resolve/labels';
import { useLatestRequest } from '@/resolve/latest-request';

import { needsReload, onDecisionSettled } from './decision-requests';
import { SOURCE_NAMES, isSafeLink } from './labels';

type ScreenState =
  | { kind: 'loading' }
  | { kind: 'failed'; message: string }
  | { kind: 'ready'; groups: DecisionGroup['groups'] };

/** 묶음을 범주 표시 순서(api.md 4장)로 놓는다. 서버도 이 순서로 주지만 화면이 순서를 보장한다. */
function byCategoryOrder(groups: DecisionGroup['groups']): DecisionGroup['groups'] {
  return [...groups].sort(
    (a, b) => CATEGORIES.indexOf(a.category) - CATEGORIES.indexOf(b.category),
  );
}

export function TripDecisions({ tripId }: { tripId: string }) {
  const [state, setState] = useState<ScreenState>({ kind: 'loading' });
  const [linkError, setLinkError] = useState<string | null>(null);
  const begin = useLatestRequest();

  const load = useCallback(() => {
    const isCurrent = begin();
    setState({ kind: 'loading' });
    getDecisions(tripId).then(
      ({ groups }) => {
        if (isCurrent()) setState({ kind: 'ready', groups: byCategoryOrder(groups) });
      },
      (error: unknown) => {
        if (isCurrent()) setState({ kind: 'failed', message: errorGuidance(error) });
      },
    );
  }, [begin, tripId]);

  useFocusEffect(
    useCallback(() => {
      setLinkError(null);
      // 이 여행방의 요청이 성공했거나 서버 상태와 어긋났을 때만 다시 읽는다.
      const unsubscribe = onDecisionSettled((settledTripId, outcome) => {
        if (settledTripId === tripId && needsReload(outcome)) load();
      });
      load();
      return unsubscribe;
    }, [load, tripId]),
  );

  function open(url: string) {
    setLinkError(null);
    Linking.openURL(url).catch(() => setLinkError('링크를 열지 못했어요.'));
  }

  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
      <Link href={{ pathname: '/trips/[tripId]/results', params: { tripId } }} asChild>
        <Pressable accessibilityRole="link">
          <Text style={styles.link}>결과 보기</Text>
        </Pressable>
      </Link>
      {linkError ? (
        <Text style={styles.error} accessibilityRole="alert">
          {linkError}
        </Text>
      ) : null}
      {state.kind === 'loading' ? (
        <ActivityIndicator accessibilityLabel="확정 목록 불러오는 중" />
      ) : state.kind === 'failed' ? (
        <View style={styles.section}>
          <Text style={styles.error} accessibilityRole="alert">
            {state.message}
          </Text>
          <Button title="다시 시도" onPress={load} />
        </View>
      ) : state.groups.length === 0 ? (
        <Text style={styles.details}>아직 확정한 장소가 없어요.</Text>
      ) : (
        state.groups.map(({ category, candidates }) => (
          <View key={category} style={styles.section}>
            <Text style={styles.heading} accessibilityRole="header">
              {CATEGORY_LABELS[category]}
            </Text>
            {candidates.map((candidate) => (
              <DecidedCard key={candidate.candidate_id} candidate={candidate} onOpen={open} />
            ))}
          </View>
        ))
      )}
    </ScrollView>
  );
}

function DecidedCard({
  candidate,
  onOpen,
}: {
  candidate: DecidedCandidate;
  onOpen: (url: string) => void;
}) {
  const address = candidate.road_address ?? candidate.address;
  const placeUrl = candidate.place_url;
  return (
    <View style={styles.card}>
      <Link
        href={{
          pathname: '/candidates/[candidateId]',
          params: { candidateId: candidate.candidate_id },
        }}
        asChild
      >
        <Pressable accessibilityRole="link" accessibilityHint="후보 상세 보기">
          <Text style={styles.title}>{candidate.name}</Text>
        </Pressable>
      </Link>
      {address ? <Text style={styles.details}>{address}</Text> : null}
      {isSafeLink(placeUrl) ? (
        <Pressable accessibilityRole="link" onPress={() => onOpen(placeUrl)}>
          <Text style={styles.link}>카카오맵에서 보기</Text>
        </Pressable>
      ) : null}
      {candidate.sources.map(({ source_type, source_url }, index) =>
        isSafeLink(source_url) ? (
          <Pressable key={index} accessibilityRole="link" onPress={() => onOpen(source_url)}>
            <Text style={styles.link}>{`${SOURCE_NAMES[source_type]} 원문 열기`}</Text>
          </Pressable>
        ) : null,
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: '#f3f6fa' },
  content: { gap: 16, padding: 20 },
  section: { gap: 8 },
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
  error: { fontSize: 14, color: '#b3261e' },
});
