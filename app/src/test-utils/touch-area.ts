import { StyleSheet, type ViewStyle } from 'react-native';

import { touchTarget } from '@/theme/tokens';

type Styled = { props: { style?: unknown } };

/**
 * 누르는 요소의 스타일이 누름 영역 44×44pt(D55)를 보장하는지 본다.
 * 높이는 최소 높이로, 폭은 최소 너비를 주거나 줄 전체로 늘려(flex: 1, alignSelf: 'stretch') 잡는다.
 * 글자 길이에 기대지 않으므로 글자가 한 글자여도 참이어야 한다.
 */
export function hasTouchArea(element: Styled): boolean {
  const style = StyleSheet.flatten(element.props.style as ViewStyle) ?? {};
  const tall = Number(style.minHeight ?? 0) >= touchTarget;
  const wide =
    Number(style.minWidth ?? 0) >= touchTarget || style.flex === 1 || style.alignSelf === 'stretch';
  return tall && wide;
}
