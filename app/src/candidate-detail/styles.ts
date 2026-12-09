import { StyleSheet } from 'react-native';

import { colors, radius, spacing, typography } from '@/theme/tokens';
import { textStyles } from '@/ui/styles';

/** 후보 상세(S8)의 카드들이 함께 쓰는 스타일. 값은 모두 디자인 토큰에서 온다. */
export const styles = StyleSheet.create({
  /** 카드 안의 묶음 사이 간격. */
  card: { gap: spacing.lg },
  /** 이름표와 그 아래 입력·칩을 묶는다. */
  group: { gap: spacing.sm },
  counter: { ...textStyles.caption, alignSelf: 'flex-end' },
  /** 의사 표시 현황의 범례. 두 칸씩 놓는다. */
  legend: { flexDirection: 'row', flexWrap: 'wrap', rowGap: spacing.sm },
  legendItem: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm, width: '50%' },
  legendDot: { width: 10, height: 10, borderRadius: radius.pill },
  /** 어려워요 메모. 보조 면에서는 보조 글자색이 대비 기준에 못 미쳐 기본 글자색을 쓴다. */
  memo: {
    ...typography.body,
    overflow: 'hidden',
    padding: spacing.md,
    borderRadius: radius.sm,
    backgroundColor: colors.surfaceMuted,
    color: colors.text,
  },
});
