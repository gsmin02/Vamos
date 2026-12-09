import { Text, View } from 'react-native';

import type { CandidateDetail } from '@/api/types';
import { voteColors } from '@/theme/tokens';
import { Badge } from '@/ui/badge';
import { Card } from '@/ui/card';
import { layoutStyles, textStyles } from '@/ui/styles';
import { VoteBar } from '@/ui/vote-bar';

import { styles } from './styles';
import { CHOICE_LABELS, HARD_REASON_LABELS } from './vote-labels';

type Props = Pick<CandidateDetail, 'votes' | 'hard_reasons' | 'hard_memos'>;

export function VoteSummary({ votes, hard_reasons, hard_memos }: Props) {
  // 막대의 색과 같은 점을 인원수 앞에 두어 범례로 쓴다.
  const counts = [
    { key: 'want', color: voteColors.want.fill, label: `${CHOICE_LABELS.WANT} ${votes.want}명` },
    {
      key: 'neutral',
      color: voteColors.neutral.fill,
      label: `${CHOICE_LABELS.NEUTRAL} ${votes.neutral}명`,
    },
    { key: 'hard', color: voteColors.hard.fill, label: `${CHOICE_LABELS.HARD} ${votes.hard}명` },
    { key: 'notVoted', color: voteColors.notVoted.fill, label: `미투표 ${votes.not_voted}명` },
  ];

  return (
    <Card style={styles.card}>
      <View style={styles.group}>
        <Text accessibilityRole="header" style={textStyles.heading}>
          의사 표시 현황
        </Text>
        <VoteBar
          want={votes.want}
          neutral={votes.neutral}
          hard={votes.hard}
          notVoted={votes.not_voted}
        />
        <View style={styles.legend}>
          {counts.map(({ key, color, label }) => (
            <View key={key} style={styles.legendItem}>
              <View style={[styles.legendDot, { backgroundColor: color }]} />
              <Text style={textStyles.body}>{label}</Text>
            </View>
          ))}
        </View>
      </View>
      {hard_reasons.length > 0 && (
        <View style={styles.group}>
          <Text style={textStyles.label}>어려워요 사유</Text>
          <View style={layoutStyles.chips}>
            {hard_reasons.map(({ reason, count }) => (
              <Badge
                key={reason}
                tone="accent"
                label={`${HARD_REASON_LABELS[reason]} ${count}명`}
              />
            ))}
          </View>
        </View>
      )}
      {hard_memos.length > 0 && (
        <View style={styles.group}>
          <Text style={textStyles.label}>어려워요 메모</Text>
          {hard_memos.map(({ reason, memo }, index) => (
            <Text key={index} style={styles.memo}>
              {HARD_REASON_LABELS[reason]} · {memo}
            </Text>
          ))}
        </View>
      )}
    </Card>
  );
}
