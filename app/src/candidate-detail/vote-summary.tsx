import { Text, View } from 'react-native';

import type { CandidateDetail } from '@/api/types';

import { styles } from './styles';
import { CHOICE_LABELS, HARD_REASON_LABELS } from './vote-labels';

type Props = Pick<CandidateDetail, 'votes' | 'hard_reasons' | 'hard_memos'>;

export function VoteSummary({ votes, hard_reasons, hard_memos }: Props) {
  return (
    <View style={styles.card}>
      <Text accessibilityRole="header" style={styles.heading}>
        의사 표시 현황
      </Text>
      <View style={styles.options}>
        <Text style={styles.text}>
          {CHOICE_LABELS.WANT} {votes.want}명
        </Text>
        <Text style={styles.text}>
          {CHOICE_LABELS.NEUTRAL} {votes.neutral}명
        </Text>
        <Text style={styles.text}>
          {CHOICE_LABELS.HARD} {votes.hard}명
        </Text>
        <Text style={styles.text}>미투표 {votes.not_voted}명</Text>
      </View>
      {hard_reasons.length > 0 && (
        <>
          <Text style={styles.heading}>어려워요 사유</Text>
          <View style={styles.options}>
            {hard_reasons.map(({ reason, count }) => (
              <Text key={reason} style={styles.text}>
                {HARD_REASON_LABELS[reason]} {count}명
              </Text>
            ))}
          </View>
        </>
      )}
      {hard_memos.length > 0 && (
        <>
          <Text style={styles.heading}>어려워요 메모</Text>
          {hard_memos.map(({ reason, memo }, index) => (
            <Text key={index} style={styles.text}>
              {HARD_REASON_LABELS[reason]} · {memo}
            </Text>
          ))}
        </>
      )}
    </View>
  );
}
