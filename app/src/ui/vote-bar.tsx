import { StyleSheet, View } from 'react-native';

import { radius, voteColors } from '@/theme/tokens';

type VoteBarProps = { want: number; neutral: number; hard: number; notVoted: number };

const SEGMENTS = [
  { key: 'want', color: voteColors.want.fill },
  { key: 'neutral', color: voteColors.neutral.fill },
  { key: 'hard', color: voteColors.hard.fill },
  { key: 'notVoted', color: voteColors.notVoted.fill },
] as const;

/**
 * 의사 표시 분포를 한 줄 막대로 보여 준다. 인원수는 옆의 글자가 알리므로 화면 낭독기에는 숨긴다.
 * 색은 가고 싶어요(녹색), 상관없어요(회녹색), 어려워요(주황), 미투표(옅은 선) 순서다.
 */
export function VoteBar(counts: VoteBarProps) {
  const total = counts.want + counts.neutral + counts.hard + counts.notVoted;
  if (total === 0) return null;

  return (
    <View
      style={styles.bar}
      accessible={false}
      accessibilityElementsHidden
      importantForAccessibility="no-hide-descendants"
    >
      {SEGMENTS.map(({ key, color }) =>
        counts[key] > 0 ? (
          <View key={key} style={[styles.segment, { flex: counts[key], backgroundColor: color }]} />
        ) : null,
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  bar: { flexDirection: 'row', gap: 3, height: 10, borderRadius: radius.pill, overflow: 'hidden' },
  segment: { height: 10 },
});
