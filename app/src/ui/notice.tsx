import { StyleSheet, Text, View, type TextProps } from 'react-native';

import { colors, radius, spacing, typography } from '@/theme/tokens';

/** error: 오류와 주의. info: 진행 안내, 완료 알림. */
type Tone = 'error' | 'info';

type NoticeProps = Pick<
  TextProps,
  'accessibilityRole' | 'accessibilityLabel' | 'accessibilityLiveRegion' | 'children'
> & { tone?: Tone };

/**
 * 화면 단위의 안내 상자(오류, 완료 알림). 접근성 속성은 안의 글자에 그대로 붙인다.
 * 입력란 바로 아래의 짧은 오류는 상자 없이 textStyles.fieldError를 쓴다.
 */
export function Notice({ tone = 'error', children, ...textProps }: NoticeProps) {
  return (
    <View style={[styles.box, boxStyles[tone]]}>
      <Text {...textProps} style={[styles.text, textToneStyles[tone]]}>
        {children}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  box: {
    paddingHorizontal: spacing.md,
    paddingVertical: spacing.md,
    borderRadius: radius.md,
    borderLeftWidth: 4,
  },
  text: typography.body,
});

const boxStyles = StyleSheet.create({
  error: { backgroundColor: colors.accentSoft, borderLeftColor: colors.accent },
  info: { backgroundColor: colors.surfaceMuted, borderLeftColor: colors.primary },
});

const textToneStyles = StyleSheet.create({
  error: { color: colors.accentText },
  info: { color: colors.text },
});
