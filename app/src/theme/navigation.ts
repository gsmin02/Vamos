// 내비게이션 헤더와 화면 바탕의 공통 모양. 루트 Stack의 screenOptions에 편다.

import type { Stack } from 'expo-router';
import type { ComponentProps } from 'react';

import { colors, typography } from './tokens';

type StackScreenOptions = Exclude<
  NonNullable<ComponentProps<typeof Stack>['screenOptions']>,
  (...args: never[]) => unknown
>;

export const stackScreenOptions = {
  headerStyle: { backgroundColor: colors.background },
  headerShadowVisible: false,
  headerTintColor: colors.primary,
  headerTitleStyle: {
    fontFamily: typography.header.fontFamily,
    fontSize: typography.header.fontSize,
    color: colors.text,
  },
  contentStyle: { backgroundColor: colors.background },
} satisfies StackScreenOptions;
