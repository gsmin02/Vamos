// 여러 화면이 함께 쓰는 글자·배치 스타일. 값은 모두 디자인 토큰에서 온다.

import { StyleSheet } from 'react-native';

import { colors, spacing, touchTarget, typography } from '@/theme/tokens';

export const textStyles = StyleSheet.create({
  display: { ...typography.display, color: colors.text },
  title: { ...typography.title, color: colors.text },
  heading: { ...typography.heading, color: colors.text },
  subheading: { ...typography.subheading, color: colors.text },
  body: { ...typography.body, color: colors.text },
  /** 부제, 설명. 흰 면과 화면 배경 위에서만 쓴다. */
  secondary: { ...typography.body, color: colors.textSecondary },
  /** 입력란 이름. */
  label: { ...typography.bodyStrong, color: colors.text },
  caption: { ...typography.caption, color: colors.textSecondary },
  /** 입력란 아래의 오류와 주의 문구. */
  fieldError: { ...typography.caption, color: colors.accentText },
  /** 누르면 다른 화면이나 앱 밖 주소로 가는 글자. */
  link: { ...typography.bodyStrong, color: colors.primary, textDecorationLine: 'underline' },
});

export const layoutStyles = StyleSheet.create({
  /** 화면 바탕. */
  screen: { flex: 1, backgroundColor: colors.background },
  /** 스크롤 본문. */
  content: { gap: spacing.lg, padding: spacing.xl, paddingBottom: spacing.xxxl },
  /** 불러오는 중 표시를 화면 가운데에 둔다. */
  loading: { flex: 1, backgroundColor: colors.background },
  /** 글자만 있는 링크의 누름 영역(44×44pt). 글자가 짧아도 너비가 44pt보다 줄지 않는다. */
  linkRow: {
    minHeight: touchTarget,
    minWidth: touchTarget,
    justifyContent: 'center',
    alignSelf: 'flex-start',
  },
  /** 한 줄을 통째로 누르는 링크. 목록처럼 링크가 세로로 쌓일 때 쓴다. */
  linkRowFull: { minHeight: touchTarget, justifyContent: 'center', alignSelf: 'stretch' },
  /** 버튼을 가로로 나란히 둔다. 자식에 flex: 1을 준다. */
  buttonRow: { flexDirection: 'row', gap: spacing.sm },
  flex: { flex: 1 },
  /** 칩을 여러 줄로 늘어놓는다. */
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm },
});
