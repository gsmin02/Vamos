import type { ReactNode } from 'react';
import { StyleSheet, Text, View } from 'react-native';

import { colors, radius, spacing } from '@/theme/tokens';

import { textStyles } from './styles';

type SectionHeaderProps = {
  title: string;
  /** 제목 앞 막대의 색. 묶음의 뜻(합의 가능, 조율 필요 등)을 색으로 구분한다. */
  markerColor?: string;
  /** 제목 오른쪽에 두는 배지나 버튼. */
  children?: ReactNode;
};

/** 목록을 묶는 섹션 제목. 제목 글자는 화면 낭독기에 제목(header)으로 알린다. */
export function SectionHeader({
  title,
  markerColor = colors.primary,
  children,
}: SectionHeaderProps) {
  return (
    <View style={styles.row}>
      <View style={[styles.marker, { backgroundColor: markerColor }]} />
      <Text style={styles.title} accessibilityRole="header">
        {title}
      </Text>
      {children}
    </View>
  );
}

const styles = StyleSheet.create({
  // 제목은 누르는 요소가 아니므로 높이를 글자에 맞춘다. 오른쪽에 버튼을 두면 줄이 버튼 높이로 늘어난다.
  row: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm },
  marker: { width: 4, height: 18, borderRadius: radius.sm },
  title: { ...textStyles.heading, flexShrink: 1 },
});
