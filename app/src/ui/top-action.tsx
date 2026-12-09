import { StyleSheet, View } from 'react-native';

import { colors, spacing } from '@/theme/tokens';

import { Button } from './button';

/** 헤더 바로 아래에 두는 이동 버튼. 뒤로 갈 화면이 없을 때 여행방 목록으로 나가는 데 쓴다. */
export function TopAction({ title, onPress }: { title: string; onPress: () => void }) {
  return (
    <View style={styles.bar}>
      <Button title={title} variant="ghost" onPress={onPress} style={styles.button} />
    </View>
  );
}

const styles = StyleSheet.create({
  bar: { paddingHorizontal: spacing.xl, backgroundColor: colors.background },
  button: { alignSelf: 'flex-start', paddingHorizontal: 0 },
});
