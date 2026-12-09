import { Pressable, StyleSheet, Text, type StyleProp, type ViewStyle } from 'react-native';

import { colors, radius, spacing, touchTarget, typography } from '@/theme/tokens';

/**
 * primary: 화면의 주요 행동 하나. secondary: 그다음 행동. ghost: 글자만 있는 가벼운 행동.
 * danger: 버리기·삭제·확정 취소처럼 되돌리기 어려운 행동.
 */
type Variant = 'primary' | 'secondary' | 'ghost' | 'danger';

type ButtonProps = {
  title: string;
  onPress?: () => void;
  variant?: Variant;
  disabled?: boolean;
  /** 없으면 title이 접근성 이름이다. */
  accessibilityLabel?: string;
  style?: StyleProp<ViewStyle>;
};

/** 공용 버튼. React Native Button과 같은 속성(title, onPress, disabled, accessibilityLabel)을 받는다. */
export function Button({
  title,
  onPress,
  variant = 'primary',
  disabled = false,
  accessibilityLabel,
  style,
}: ButtonProps) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel}
      accessibilityState={{ disabled }}
      disabled={disabled}
      onPress={onPress}
      style={({ pressed }) => [
        buttonStyles[variant],
        pressed && styles.pressed,
        disabled && disabledStyles[variant],
        style,
      ]}
    >
      <Text style={[buttonLabelStyles[variant], disabled && styles.labelDisabled]}>{title}</Text>
    </Pressable>
  );
}

const base = {
  alignItems: 'center',
  justifyContent: 'center',
  minHeight: touchTarget + 4,
  paddingHorizontal: spacing.lg,
  paddingVertical: spacing.sm,
  borderRadius: radius.md,
  borderWidth: 1,
  borderColor: 'transparent',
} as const;

/**
 * 변형별 버튼 모양. 화면을 여는 링크(Link asChild의 Pressable)에 버튼 모양을 입힐 때도 쓴다.
 * Link의 자식은 스타일 배열을 받지 못하므로 변형마다 하나의 스타일로 합쳐 둔다.
 */
export const buttonStyles = StyleSheet.create({
  primary: { ...base, backgroundColor: colors.primary, borderColor: colors.primary },
  secondary: { ...base, backgroundColor: colors.surface, borderColor: colors.primary },
  ghost: { ...base, minHeight: touchTarget },
  danger: { ...base, backgroundColor: colors.surface, borderColor: colors.accent },
});

const label = { ...typography.button, textAlign: 'center' } as const;

export const buttonLabelStyles = StyleSheet.create({
  primary: { ...label, color: colors.onPrimary },
  secondary: { ...label, color: colors.primary },
  ghost: { ...label, color: colors.primary },
  danger: { ...label, color: colors.accentText },
});

const disabledStyles = StyleSheet.create({
  primary: { backgroundColor: colors.surfaceSelected, borderColor: colors.surfaceSelected },
  secondary: { borderColor: colors.border },
  ghost: {},
  danger: { borderColor: colors.border },
});

const styles = StyleSheet.create({
  pressed: { opacity: 0.7 },
  labelDisabled: { color: colors.textSecondary },
});
