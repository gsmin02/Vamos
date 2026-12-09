import { StyleSheet, Text } from 'react-native';

import { colors, radius, spacing, typography } from '@/theme/tokens';

/** primary: 확정·추천처럼 좋은 상태. accent: 주의 신호(미확인 등). neutral: 그 밖의 상태. */
type Tone = 'primary' | 'accent' | 'neutral';

/** 상태를 알리는 작은 표시. 글자 하나로 그려 화면 낭독기가 문구를 그대로 읽는다. */
export function Badge({ label, tone = 'primary' }: { label: string; tone?: Tone }) {
  return <Text style={badgeStyles[tone]}>{label}</Text>;
}

const base = {
  ...typography.captionStrong,
  overflow: 'hidden',
  borderRadius: radius.sm,
  paddingHorizontal: spacing.sm,
  paddingVertical: spacing.xs,
} as const;

/** 링크처럼 Badge 컴포넌트를 쓸 수 없는 글자에 같은 모양을 입힐 때 쓴다. */
export const badgeStyles = StyleSheet.create({
  primary: { ...base, backgroundColor: colors.surfaceSelected, color: colors.primary },
  accent: { ...base, backgroundColor: colors.accentSoft, color: colors.accentText },
  neutral: { ...base, backgroundColor: colors.surfaceMuted, color: colors.text },
});
