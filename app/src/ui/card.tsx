import { StyleSheet, View, type ViewProps } from 'react-native';

import { colors, radius, shadow, spacing } from '@/theme/tokens';

/** 내용을 묶는 흰 카드. */
export function Card({ style, ...props }: ViewProps) {
  return <View {...props} style={[cardStyles.card, style]} />;
}

/** Pressable처럼 Card 컴포넌트를 쓸 수 없는 요소에 같은 모양을 입힐 때 쓴다. */
export const cardStyles = StyleSheet.create({
  card: {
    gap: spacing.sm,
    padding: spacing.lg,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: radius.lg,
    backgroundColor: colors.surface,
    ...shadow.card,
  },
  /** 고른 카드(장소 선택). 테두리 굵기를 그대로 두어 고를 때 내용이 밀리지 않는다. */
  selected: { borderColor: colors.primary, backgroundColor: colors.surfaceMuted },
});
