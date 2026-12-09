import { Link, useIsFocused } from 'expo-router';
import { useEffect, useState } from 'react';
import { ActivityIndicator, FlatList, ScrollView, StyleSheet, Text, View } from 'react-native';

import { getTrip, listCandidates } from '@/api/endpoints';
import { errorGuidance } from '@/api/error-guidance';
import type { CandidateListOptions, CandidateSummary, Category, Trip } from '@/api/types';
import { colors, spacing, touchTarget, typography, voteColors } from '@/theme/tokens';
import { Badge } from '@/ui/badge';
import { Button, buttonLabelStyles, buttonStyles } from '@/ui/button';
import { Card, cardStyles } from '@/ui/card';
import { Chip } from '@/ui/chip';
import { EmptyState } from '@/ui/empty-state';
import { Notice } from '@/ui/notice';
import { layoutStyles, textStyles } from '@/ui/styles';
import { Touchable } from '@/ui/touchable';
import { VoteBar } from '@/ui/vote-bar';

import { CATEGORIES, CATEGORY_LABELS, CHOICE_LABELS } from './labels';

type Sort = NonNullable<CandidateListOptions['sort']>;

/** 화면이 고른 조회 조건. 바꿀 때마다 새 객체를 만들어 응답이 어느 조건의 것인지 구분한다. */
type Query = { category: Category | undefined; sort: Sort };

type TripState = Trip | { error: string } | null;
type ListState = { query: Query; candidates: CandidateSummary[] } | { query: Query; error: string };

const SORTS: { value: Sort; label: string }[] = [
  { value: 'votes', label: '투표순' },
  { value: 'created', label: '등록순' },
];

/** 라우트가 key={tripId}로 다시 마운트한다는 전제로, 여행방이 바뀌어도 이전 상태를 따로 비우지 않는다. */
export function CandidateList({ tripId }: { tripId: string }) {
  const [query, setQuery] = useState<Query>({ category: undefined, sort: 'votes' });
  const [tripState, setTripState] = useState<TripState>(null);
  const [listState, setListState] = useState<ListState | null>(null);
  const [attempt, setAttempt] = useState(0);
  const focused = useIsFocused();

  // 포커스가 풀리거나 조건이 바뀌면 정리 함수가 이전 요청의 응답을 버린다.
  useEffect(() => {
    if (!focused) return;
    let active = true;
    getTrip(tripId).then(
      (trip) => {
        if (active) setTripState(trip);
      },
      (error: unknown) => {
        if (active) setTripState({ error: errorGuidance(error) });
      },
    );
    return () => {
      active = false;
    };
  }, [tripId, focused, attempt]);

  useEffect(() => {
    if (!focused) return;
    let active = true;
    listCandidates(tripId, { category: query.category, sort: query.sort }).then(
      ({ candidates }) => {
        if (active) setListState({ query, candidates });
      },
      (error: unknown) => {
        if (active) setListState({ query, error: errorGuidance(error) });
      },
    );
    return () => {
      active = false;
    };
  }, [tripId, focused, query, attempt]);

  // 다른 조건의 결과는 보여 주지 않고 새 조건의 응답을 기다린다.
  const current = listState?.query === query ? listState : null;
  const trip = tripState && !('error' in tripState) ? tripState : null;
  const error =
    (tripState && 'error' in tripState ? tripState.error : null) ??
    (current && 'error' in current ? current.error : null);

  function retry() {
    if (tripState && 'error' in tripState) setTripState(null);
    if (current && 'error' in current) setListState(null);
    setAttempt(attempt + 1);
  }

  return (
    <FlatList
      data={current && 'candidates' in current ? current.candidates : []}
      keyExtractor={(candidate) => candidate.candidate_id}
      style={layoutStyles.screen}
      contentContainerStyle={layoutStyles.content}
      ListHeaderComponent={
        <View style={styles.header}>
          {trip ? <TripHeader trip={trip} /> : null}
          {error ? (
            <View style={styles.errorBox}>
              <Notice accessibilityRole="alert">{error}</Notice>
              <Button title="다시 시도" variant="secondary" onPress={retry} />
            </View>
          ) : null}
          {/* 범주 칩은 화면 양끝까지 흐르게 본문 여백만큼 밖으로 뺀다. */}
          <ScrollView
            horizontal
            showsHorizontalScrollIndicator={false}
            accessibilityRole="tablist"
            style={styles.chipScroll}
            contentContainerStyle={styles.chips}
          >
            {[undefined, ...CATEGORIES].map((category) => {
              const label = category ? CATEGORY_LABELS[category] : '전체';
              const selected = query.category === category;
              return (
                <Chip
                  key={label}
                  label={label}
                  selected={selected}
                  accessibilityRole="tab"
                  accessibilityLabel={label}
                  accessibilityState={{ selected }}
                  onPress={() => {
                    if (!selected) setQuery({ ...query, category });
                  }}
                />
              );
            })}
          </ScrollView>
          <View style={styles.sorts}>
            {SORTS.map(({ value, label }) => {
              const selected = query.sort === value;
              return (
                <Touchable
                  key={value}
                  accessibilityRole="button"
                  accessibilityLabel={label}
                  accessibilityState={{ selected }}
                  style={styles.sort}
                  onPress={() => {
                    if (!selected) setQuery({ ...query, sort: value });
                  }}
                >
                  <Text style={[styles.sortLabel, selected && styles.sortLabelSelected]}>
                    {label}
                  </Text>
                </Touchable>
              );
            })}
          </View>
        </View>
      }
      ListEmptyComponent={
        current === null ? (
          <ActivityIndicator
            accessibilityLabel="후보 불러오는 중"
            color={colors.primary}
            style={styles.loading}
          />
        ) : 'error' in current ? undefined : (
          <EmptyState
            title={
              query.category
                ? `${CATEGORY_LABELS[query.category]} 후보가 없어요.`
                : '아직 후보가 없어요. 공유 추가로 장소를 담아 보세요.'
            }
          />
        )
      }
      renderItem={({ item }) => <CandidateCard candidate={item} />}
    />
  );
}

function TripHeader({ trip }: { trip: Trip }) {
  const dates = [trip.start_date, trip.end_date].filter(Boolean).join(' ~ ');
  const details = [trip.region_name, dates, `멤버 ${trip.members.length}명`]
    .filter(Boolean)
    .join(' · ');
  const params = { tripId: trip.trip_id };

  return (
    <Card style={styles.tripCard}>
      <View style={styles.tripHeading}>
        <Text style={textStyles.title} accessibilityRole="header">
          {trip.name}
        </Text>
        <Text style={textStyles.secondary}>{details}</Text>
      </View>
      {/* 이 화면의 주요 행동은 공유 추가 하나다. 나머지 이동은 아래 줄에 같은 크기로 나눈다. */}
      <Link href={{ pathname: '/share', params }} asChild>
        <Touchable style={buttonStyles.primary}>
          <Text style={buttonLabelStyles.primary}>공유 추가</Text>
        </Touchable>
      </Link>
      <View style={styles.nav}>
        <Link href={{ pathname: '/trips/[tripId]/unresolved', params }} asChild>
          <Touchable style={styles.navLink}>
            {/* 확인할 항목이 있을 때만 주의 색으로 알린다. */}
            <Text style={trip.unresolved_count > 0 ? styles.navLabelAccent : styles.navLabel}>
              미확인 {trip.unresolved_count}
            </Text>
          </Touchable>
        </Link>
        <Link href={{ pathname: '/trips/[tripId]/results', params }} asChild>
          <Touchable style={styles.navLink}>
            <Text style={styles.navLabel}>결과 보기</Text>
          </Touchable>
        </Link>
        <Link href={{ pathname: '/trips/[tripId]/decisions', params }} asChild>
          <Touchable style={styles.navLink}>
            <Text style={styles.navLabel}>확정 목록</Text>
          </Touchable>
        </Link>
        {trip.my_role === 'HOST' ? (
          <Link href={{ pathname: '/trips/[tripId]/invite', params }} asChild>
            <Touchable style={styles.navLink}>
              <Text style={styles.navLabel}>초대 공유</Text>
            </Touchable>
          </Link>
        ) : null}
      </View>
    </Card>
  );
}

function CandidateCard({ candidate }: { candidate: CandidateSummary }) {
  const { place, votes, my_vote: myVote } = candidate;
  const address = place.road_address ?? place.address;

  return (
    <Link
      href={{
        pathname: '/candidates/[candidateId]',
        params: { candidateId: candidate.candidate_id },
      }}
      asChild
    >
      <Touchable accessibilityRole="link" style={cardStyles.card}>
        <View style={styles.cardHeading}>
          <Text style={styles.name}>{place.name}</Text>
          {candidate.status === 'CONFIRMED' ? <Badge label="확정" /> : null}
        </View>
        {address ? <Text style={textStyles.secondary}>{address}</Text> : null}
        <Text style={textStyles.caption}>
          {candidate.categories.map((category) => CATEGORY_LABELS[category]).join(' · ')}
        </Text>
        <View style={styles.votes}>
          <VoteBar
            want={votes.want}
            neutral={votes.neutral}
            hard={votes.hard}
            notVoted={votes.not_voted}
          />
          {/* 한 문장으로 읽히도록 글자 하나에 두고, 의사 종류만 막대와 같은 색으로 나눈다. */}
          {/* 0명인 의사는 강조하지 않는다. 어려워요가 없는데 주의 색이 보이면 잘못된 신호가 된다. */}
          <Text style={styles.voteCounts}>
            <Text style={votes.want > 0 ? styles.voteWant : null}>
              {`가고 싶어요 ${votes.want}`}
            </Text>
            {' · '}
            <Text style={styles.voteNeutral}>{`상관없어요 ${votes.neutral}`}</Text>
            {' · '}
            <Text style={votes.hard > 0 ? styles.voteHard : null}>{`어려워요 ${votes.hard}`}</Text>
            {` · 미투표 ${votes.not_voted}`}
          </Text>
        </View>
        <Text style={textStyles.caption}>
          {`내 의사: ${myVote ? CHOICE_LABELS[myVote.choice] : '아직 표시하지 않았어요'}`}
        </Text>
      </Touchable>
    </Link>
  );
}

const styles = StyleSheet.create({
  header: { gap: spacing.md },
  loading: { paddingVertical: spacing.xxxl },
  tripCard: { gap: spacing.md },
  tripHeading: { gap: spacing.xs },
  nav: {
    flexDirection: 'row',
    marginBottom: -spacing.sm,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: colors.border,
  },
  navLink: { flex: 1, minHeight: touchTarget, alignItems: 'center', justifyContent: 'center' },
  navLabel: { ...typography.captionStrong, color: colors.primary },
  navLabelAccent: { ...typography.captionStrong, color: colors.accentText },
  errorBox: { gap: spacing.sm },
  chipScroll: { marginHorizontal: -spacing.xl },
  chips: { gap: spacing.sm, paddingHorizontal: spacing.xl },
  sorts: { flexDirection: 'row', justifyContent: 'flex-end', gap: spacing.xs },
  sort: { justifyContent: 'center', minHeight: touchTarget, paddingHorizontal: spacing.sm },
  sortLabel: { ...typography.caption, color: colors.textSecondary },
  sortLabelSelected: {
    ...typography.captionStrong,
    color: colors.text,
    textDecorationLine: 'underline',
  },
  cardHeading: { flexDirection: 'row', alignItems: 'flex-start', gap: spacing.sm },
  name: { ...textStyles.heading, flex: 1 },
  votes: { gap: spacing.sm, paddingTop: spacing.xs },
  voteCounts: { ...typography.caption, color: voteColors.notVoted.text },
  voteWant: { ...typography.captionStrong, color: voteColors.want.text },
  voteNeutral: { color: voteColors.neutral.text },
  voteHard: { ...typography.captionStrong, color: voteColors.hard.text },
});
