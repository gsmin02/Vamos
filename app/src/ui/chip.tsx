import { StyleSheet, Text, type AccessibilityRole, type AccessibilityState } from 'react-native';

import { colors, radius, spacing, touchTarget, typography } from '@/theme/tokens';

import { Touchable } from './touchable';

/** 선택했을 때의 면 색. primary는 기본 녹색, neutral은 회녹색, accent는 주의 신호의 주황이다. */
type Tone = 'primary' | 'neutral' | 'accent';

type ChipProps = {
  label: string;
  selected: boolean;
  onPress: () => void;
  disabled?: boolean;
  tone?: Tone;
  /** 쓰는 곳의 뜻에 맞춘다: 하나만 고르면 radio, 여러 개면 checkbox, 목록을 거르면 tab. */
  accessibilityRole: AccessibilityRole;
  accessibilityState: AccessibilityState;
  accessibilityLabel?: string;
};

/** 고를 수 있는 알약 모양 칩(범주, 지역, 여행방, 의사 표시, 필터). */
export function Chip({
  label,
  selected,
  onPress,
  disabled = false,
  tone = 'primary',
  accessibilityRole,
  accessibilityState,
  accessibilityLabel,
}: ChipProps) {
  return (
    <Touchable
      accessibilityRole={accessibilityRole}
      accessibilityLabel={accessibilityLabel}
      accessibilityState={accessibilityState}
      disabled={disabled}
      onPress={onPress}
      style={[
        styles.chip,
        selected && selectedStyles[tone],
        // 고르지 않은 칩이 잠기면 흐리게 한다. 고른 칩은 잠겨도 무엇을 골랐는지 보이게 둔다.
        disabled && !selected && styles.disabled,
      ]}
    >
      <Text style={[styles.label, selected && styles.labelSelected]}>{label}</Text>
    </Touchable>
  );
}

const styles = StyleSheet.create({
  chip: {
    minHeight: touchTarget,
    justifyContent: 'center',
    paddingHorizontal: spacing.lg,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: radius.pill,
    backgroundColor: colors.surface,
  },
  disabled: { opacity: 0.5 },
  label: { ...typography.body, color: colors.text },
  labelSelected: { ...typography.bodyStrong, color: colors.onPrimary },
});

const selectedStyles = StyleSheet.create({
  primary: { backgroundColor: colors.primary, borderColor: colors.primary },
  neutral: { backgroundColor: colors.textSecondary, borderColor: colors.textSecondary },
  accent: { backgroundColor: colors.accentText, borderColor: colors.accentText },
});
