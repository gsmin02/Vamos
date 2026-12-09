import { Link, useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { ActivityIndicator, Linking, ScrollView, StyleSheet, Text, View } from 'react-native';

import { getDecisions } from '@/api/endpoints';
import { errorGuidance } from '@/api/error-guidance';
import type { DecidedCandidate, DecisionGroup } from '@/api/types';
import { CATEGORIES, CATEGORY_LABELS } from '@/resolve/labels';
import { useLatestRequest } from '@/resolve/latest-request';
import { colors, spacing, touchTarget } from '@/theme/tokens';
import { Button } from '@/ui/button';
import { Card } from '@/ui/card';
import { EmptyState } from '@/ui/empty-state';
import { Notice } from '@/ui/notice';
import { SectionHeader } from '@/ui/section-header';
import { layoutStyles, textStyles } from '@/ui/styles';
import { Touchable } from '@/ui/touchable';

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
    <ScrollView style={layoutStyles.screen} contentContainerStyle={layoutStyles.content}>
      <Link href={{ pathname: '/trips/[tripId]/results', params: { tripId } }} asChild>
        <Touchable accessibilityRole="link" style={styles.topLink}>
          <Text style={textStyles.link}>결과 보기</Text>
        </Touchable>
      </Link>
      {linkError ? <Notice accessibilityRole="alert">{linkError}</Notice> : null}
      {state.kind === 'loading' ? (
        <ActivityIndicator
          accessibilityLabel="확정 목록 불러오는 중"
          color={colors.primary}
          style={styles.loading}
        />
      ) : state.kind === 'failed' ? (
        <View style={styles.section}>
          <Notice accessibilityRole="alert">{state.message}</Notice>
          <Button title="다시 시도" variant="secondary" onPress={load} />
        </View>
      ) : state.groups.length === 0 ? (
        <EmptyState title="아직 확정한 장소가 없어요." />
      ) : (
        state.groups.map(({ category, candidates }) => (
          <View key={category} style={styles.section}>
            <SectionHeader title={CATEGORY_LABELS[category]} />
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
    <Card style={styles.card}>
      <Link
        href={{
          pathname: '/candidates/[candidateId]',
          params: { candidateId: candidate.candidate_id },
        }}
        asChild
      >
        <Touchable
          accessibilityRole="link"
          accessibilityHint="후보 상세 보기"
          style={styles.nameLink}
        >
          <Text style={styles.name}>{candidate.name}</Text>
        </Touchable>
      </Link>
      {address ? <Text style={textStyles.secondary}>{address}</Text> : null}
      {/* 앱 밖으로 나가는 링크는 카드 아래쪽에 모은다. 링크마다 누름 영역은 44pt다. */}
      <View style={styles.links}>
        {isSafeLink(placeUrl) ? (
          <Touchable
            accessibilityRole="link"
            onPress={() => onOpen(placeUrl)}
            style={layoutStyles.linkRow}
          >
            <Text style={textStyles.link}>카카오맵에서 보기</Text>
          </Touchable>
        ) : null}
        {candidate.sources.map(({ source_type, source_url }, index) =>
          isSafeLink(source_url) ? (
            <Touchable
              key={index}
              accessibilityRole="link"
              onPress={() => onOpen(source_url)}
              style={layoutStyles.linkRow}
            >
              <Text style={textStyles.link}>{`${SOURCE_NAMES[source_type]} 원문 열기`}</Text>
            </Touchable>
          ) : null,
        )}
      </View>
    </Card>
  );
}

const styles = StyleSheet.create({
  loading: { paddingVertical: spacing.xxxl },
  section: { gap: spacing.sm },
  topLink: { minHeight: touchTarget, justifyContent: 'center', alignSelf: 'flex-end' },
  card: { gap: spacing.xs },
  nameLink: { minHeight: touchTarget, justifyContent: 'center', alignSelf: 'flex-start' },
  name: { ...textStyles.heading, textDecorationLine: 'underline' },
  links: { flexDirection: 'row', flexWrap: 'wrap', columnGap: spacing.lg },
});
