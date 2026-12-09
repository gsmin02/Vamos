import { StyleSheet, Text, View } from 'react-native';

import { colors, radius, spacing } from '@/theme/tokens';

import { textStyles } from './styles';

/** 목록이 비었을 때의 안내. 제목은 무엇이 없는지, 설명은 다음에 할 일을 적는다. */
export function EmptyState({ title, description }: { title: string; description?: string }) {
  return (
    <View style={styles.box}>
      <Text style={styles.title}>{title}</Text>
      {description ? <Text style={styles.description}>{description}</Text> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  box: {
    alignItems: 'center',
    gap: spacing.xs,
    paddingHorizontal: spacing.xl,
    paddingVertical: spacing.xxxl,
    borderWidth: 1,
    borderStyle: 'dashed',
    borderColor: colors.border,
    borderRadius: radius.lg,
  },
  title: { ...textStyles.label, textAlign: 'center' },
  description: { ...textStyles.secondary, textAlign: 'center' },
});
