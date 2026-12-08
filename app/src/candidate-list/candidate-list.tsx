import { Link, useIsFocused } from 'expo-router';
import { useEffect, useState } from 'react';
import {
  ActivityIndicator,
  Button,
  FlatList,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from 'react-native';

import { getTrip, listCandidates } from '@/api/endpoints';
import { errorGuidance } from '@/api/error-guidance';
import type { CandidateListOptions, CandidateSummary, Category, Trip } from '@/api/types';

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
      style={styles.screen}
      contentContainerStyle={styles.content}
      ListHeaderComponent={
        <View style={styles.header}>
          {trip ? <TripHeader trip={trip} /> : null}
          {error ? (
            <View style={styles.errorBox}>
              <Text style={styles.error} accessibilityRole="alert">
                {error}
              </Text>
              <Button title="다시 시도" onPress={retry} />
            </View>
          ) : null}
          <ScrollView
            horizontal
            showsHorizontalScrollIndicator={false}
            accessibilityRole="tablist"
            contentContainerStyle={styles.chips}
          >
            {[undefined, ...CATEGORIES].map((category) => {
              const label = category ? CATEGORY_LABELS[category] : '전체';
              const selected = query.category === category;
              return (
                <Pressable
                  key={label}
                  accessibilityRole="tab"
                  accessibilityLabel={label}
                  accessibilityState={{ selected }}
                  style={[styles.chip, selected && styles.chipSelected]}
                  onPress={() => {
                    if (!selected) setQuery({ ...query, category });
                  }}
                >
                  <Text style={[styles.chipLabel, selected && styles.chipLabelSelected]}>
                    {label}
                  </Text>
                </Pressable>
              );
            })}
          </ScrollView>
          <View style={styles.sorts}>
            {SORTS.map(({ value, label }) => {
              const selected = query.sort === value;
              return (
                <Pressable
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
                </Pressable>
              );
            })}
          </View>
        </View>
      }
      ListEmptyComponent={
        current === null ? (
          <ActivityIndicator accessibilityLabel="후보 불러오는 중" />
        ) : 'error' in current ? undefined : (
          <Text style={styles.empty}>
            {query.category
              ? `${CATEGORY_LABELS[query.category]} 후보가 없어요.`
              : '아직 후보가 없어요. 공유 추가로 장소를 담아 보세요.'}
          </Text>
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
    <View style={styles.tripCard}>
      <Text style={styles.tripName} accessibilityRole="header">
        {trip.name}
      </Text>
      <Text style={styles.details}>{details}</Text>
      <View style={styles.links}>
        <Link href={{ pathname: '/share', params }} asChild>
          <Pressable style={styles.primaryLink}>
            <Text style={styles.primaryLabel}>공유 추가</Text>
          </Pressable>
        </Link>
        <Link href={{ pathname: '/trips/[tripId]/unresolved', params }} asChild>
          <Pressable style={styles.link}>
            <Text style={styles.linkLabel}>미확인 {trip.unresolved_count}</Text>
          </Pressable>
        </Link>
        <Link href={{ pathname: '/trips/[tripId]/results', params }} asChild>
          <Pressable style={styles.link}>
            <Text style={styles.linkLabel}>결과 보기</Text>
          </Pressable>
        </Link>
        <Link href={{ pathname: '/trips/[tripId]/decisions', params }} asChild>
          <Pressable style={styles.link}>
            <Text style={styles.linkLabel}>확정 목록</Text>
          </Pressable>
        </Link>
        {trip.my_role === 'HOST' ? (
          <Link href={{ pathname: '/trips/[tripId]/invite', params }} asChild>
            <Pressable style={styles.link}>
              <Text style={styles.linkLabel}>초대 공유</Text>
            </Pressable>
          </Link>
        ) : null}
      </View>
    </View>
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
      <Pressable accessibilityRole="link" style={styles.card}>
        <View style={styles.cardHeading}>
          <Text style={styles.name}>{place.name}</Text>
          {candidate.status === 'CONFIRMED' ? <Text style={styles.badge}>확정</Text> : null}
        </View>
        {address ? <Text style={styles.details}>{address}</Text> : null}
        <Text style={styles.details}>
          {candidate.categories.map((category) => CATEGORY_LABELS[category]).join(' · ')}
        </Text>
        <Text style={styles.votes}>
          {`가고 싶어요 ${votes.want} · 상관없어요 ${votes.neutral} · 어려워요 ${votes.hard} · 미투표 ${votes.not_voted}`}
        </Text>
        <Text style={styles.details}>
          {`내 의사: ${myVote ? CHOICE_LABELS[myVote.choice] : '아직 표시하지 않았어요'}`}
        </Text>
      </Pressable>
    </Link>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: '#f3f6fa' },
  content: { gap: 12, padding: 20 },
  header: { gap: 12 },
  tripCard: {
    gap: 8,
    padding: 16,
    borderWidth: 1,
    borderColor: '#dce4ee',
    borderRadius: 12,
    backgroundColor: '#fff',
  },
  tripName: { fontSize: 20, fontWeight: '700', color: '#182a40' },
  links: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: 8 },
  primaryLink: {
    justifyContent: 'center',
    minHeight: 44,
    paddingHorizontal: 14,
    borderRadius: 12,
    backgroundColor: '#1456ad',
  },
  primaryLabel: { color: '#fff', fontSize: 15, fontWeight: '700' },
  link: { justifyContent: 'center', minHeight: 44, paddingHorizontal: 8 },
  linkLabel: { color: '#1456ad', fontSize: 15, fontWeight: '600' },
  errorBox: { gap: 8 },
  error: { color: '#9d241f' },
  chips: { gap: 8 },
  chip: {
    justifyContent: 'center',
    minHeight: 44,
    paddingHorizontal: 14,
    borderWidth: 1,
    borderColor: '#dce4ee',
    borderRadius: 22,
    backgroundColor: '#fff',
  },
  chipSelected: { borderColor: '#1456ad', backgroundColor: '#1456ad' },
  chipLabel: { color: '#475b72', fontSize: 15 },
  chipLabelSelected: { color: '#fff', fontWeight: '700' },
  sorts: { flexDirection: 'row', justifyContent: 'flex-end', gap: 4 },
  sort: { justifyContent: 'center', minHeight: 44, paddingHorizontal: 8 },
  sortLabel: { color: '#475b72', fontSize: 14 },
  sortLabelSelected: { color: '#182a40', fontWeight: '700' },
  card: {
    gap: 6,
    padding: 16,
    borderWidth: 1,
    borderColor: '#dce4ee',
    borderRadius: 12,
    backgroundColor: '#fff',
  },
  cardHeading: { flexDirection: 'row', alignItems: 'flex-start', gap: 8 },
  name: { flex: 1, fontSize: 17, fontWeight: '700', color: '#182a40' },
  details: { fontSize: 14, color: '#475b72' },
  votes: { fontSize: 14, color: '#182a40' },
  badge: {
    overflow: 'hidden',
    borderRadius: 8,
    backgroundColor: '#dff3e4',
    color: '#1d5b2c',
    paddingHorizontal: 8,
    paddingVertical: 4,
    fontWeight: '600',
  },
  empty: { color: '#475b72', textAlign: 'center', paddingVertical: 24 },
});
