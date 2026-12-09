import { Link, useIsFocused } from 'expo-router';
import { useEffect, useState } from 'react';
import { ActivityIndicator, FlatList, StyleSheet, Text, View } from 'react-native';

import { listTrips } from '@/api/endpoints';
import { errorGuidance } from '@/api/error-guidance';
import type { TripSummary } from '@/api/types';
import { colors, spacing, touchTarget } from '@/theme/tokens';
import { badgeStyles } from '@/ui/badge';
import { Button, buttonLabelStyles, buttonStyles } from '@/ui/button';
import { cardStyles } from '@/ui/card';
import { EmptyState } from '@/ui/empty-state';
import { Notice } from '@/ui/notice';
import { layoutStyles, textStyles } from '@/ui/styles';
import { Touchable } from '@/ui/touchable';

type TripListState = { trips: TripSummary[] } | { error: string } | null;

export function TripList() {
  const [state, setState] = useState<TripListState>(null);
  const [attempt, setAttempt] = useState(0);
  const focused = useIsFocused();

  useEffect(() => {
    if (!focused) return;
    let active = true;
    listTrips().then(
      ({ trips }) => {
        if (active) setState({ trips });
      },
      (error: unknown) => {
        if (active) setState({ error: errorGuidance(error) });
      },
    );
    return () => {
      active = false;
    };
  }, [focused, attempt]);

  const trips = state && 'trips' in state ? state.trips : [];

  return (
    <FlatList
      data={trips}
      keyExtractor={(trip) => trip.trip_id}
      style={layoutStyles.screen}
      contentContainerStyle={layoutStyles.content}
      ListHeaderComponent={
        // 주요 행동은 새 여행방 하나만 채운 버튼으로 두고, 공유 추가는 테두리 버튼으로 둔다.
        <View style={layoutStyles.buttonRow}>
          <Link href="/trips/new" asChild>
            <Touchable style={styles.createButton}>
              <Text style={buttonLabelStyles.primary}>새 여행방</Text>
            </Touchable>
          </Link>
          <Link href="/share" asChild>
            <Touchable style={styles.shareButton}>
              <Text style={buttonLabelStyles.secondary}>공유 추가</Text>
            </Touchable>
          </Link>
        </View>
      }
      ListEmptyComponent={
        state === null ? (
          <ActivityIndicator
            accessibilityLabel="여행방 불러오는 중"
            color={colors.primary}
            style={styles.loading}
          />
        ) : 'error' in state ? (
          <View style={styles.errorBox}>
            <Notice accessibilityRole="alert">{state.error}</Notice>
            <Button
              title="다시 시도"
              variant="secondary"
              onPress={() => {
                setState(null);
                setAttempt(attempt + 1);
              }}
            />
          </View>
        ) : (
          <EmptyState
            title="아직 여행방이 없어요."
            description="새 여행방을 만들고 일행을 초대해 보세요."
          />
        )
      }
      renderItem={({ item: trip }) => {
        const dates = [trip.start_date, trip.end_date].filter(Boolean).join(' ~ ');
        return (
          <View style={cardStyles.card}>
            <View style={styles.cardHeading}>
              {/* 주 영역은 후보 목록(S7)을 연다. 미확인 배지와 초대 공유는 이 링크 밖의 형제 링크라 누름이 겹치지 않는다. */}
              <Link
                href={{ pathname: '/trips/[tripId]', params: { tripId: trip.trip_id } }}
                asChild
              >
                <Touchable style={styles.cardMain}>
                  <Text style={textStyles.heading} accessibilityRole="header">
                    {trip.name}
                  </Text>
                  <Text style={textStyles.secondary}>{trip.region_name}</Text>
                  {dates ? <Text style={textStyles.caption}>{dates}</Text> : null}
                </Touchable>
              </Link>
              <Link
                href={{ pathname: '/trips/[tripId]/unresolved', params: { tripId: trip.trip_id } }}
                asChild
              >
                <Touchable style={styles.badgeTarget}>
                  {/* 확인할 항목이 있을 때만 주의 색으로 알린다. */}
                  <Text
                    style={trip.unresolved_count > 0 ? badgeStyles.accent : badgeStyles.neutral}
                  >
                    미확인 {trip.unresolved_count}
                  </Text>
                </Touchable>
              </Link>
            </View>
            {trip.my_role === 'HOST' ? (
              <View style={styles.cardFooter}>
                <Link
                  href={{ pathname: '/trips/[tripId]/invite', params: { tripId: trip.trip_id } }}
                  asChild
                >
                  <Touchable style={layoutStyles.linkRow}>
                    <Text style={textStyles.link}>초대 공유</Text>
                  </Touchable>
                </Link>
              </View>
            ) : null}
          </View>
        );
      }}
    />
  );
}

const styles = StyleSheet.create({
  createButton: { ...buttonStyles.primary, flex: 1 },
  shareButton: { ...buttonStyles.secondary, flex: 1 },
  loading: { paddingVertical: spacing.xxxl },
  errorBox: { gap: spacing.md },
  cardHeading: { flexDirection: 'row', alignItems: 'flex-start', gap: spacing.sm },
  cardMain: { flex: 1, gap: spacing.xs },
  // 배지는 작게 보이지만 누름 영역은 44pt다. 카드 위쪽 줄에 맞추려고 세로 여백만큼 당긴다.
  badgeTarget: {
    minHeight: touchTarget,
    minWidth: touchTarget,
    alignItems: 'flex-end',
    justifyContent: 'center',
    marginVertical: -spacing.sm,
  },
  // 링크의 누름 영역(44pt)이 카드 아래 여백과 겹쳐 보이도록 아래쪽을 당긴다.
  cardFooter: {
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: colors.border,
    paddingTop: spacing.xs,
    marginBottom: -spacing.sm,
  },
});
