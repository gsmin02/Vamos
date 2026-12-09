import {
  Pressable,
  StyleSheet,
  type PressableProps,
  type StyleProp,
  type ViewStyle,
} from 'react-native';

type TouchableProps = Omit<PressableProps, 'style'> & { style?: StyleProp<ViewStyle> };

/**
 * 누르는 동안 흐려지는 Pressable. 칩, 글자 링크, 카드 링크처럼 누를 수 있는 요소는 모두 이 컴포넌트로 그린다(D55).
 * 스타일을 함수가 아닌 값으로 받아 화면을 여는 링크(Link asChild)의 자식으로도 쓸 수 있다.
 * Link는 자식의 스타일을 객체로 합치므로 Pressable의 함수 스타일은 그대로 넘기면 사라진다.
 */
export function Touchable({ style, ...props }: TouchableProps) {
  return (
    <Pressable {...props} style={({ pressed }) => [style, pressed && pressedStyles.pressed]} />
  );
}

export const pressedStyles = StyleSheet.create({
  pressed: { opacity: 0.7 },
});
