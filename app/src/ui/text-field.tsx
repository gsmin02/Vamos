import { useState } from 'react';
import { Platform, StyleSheet, TextInput, type TextInputProps } from 'react-native';

import { colors, radius, spacing, touchTarget, typography } from '@/theme/tokens';

type TextFieldProps = TextInputProps & {
  /** 입력값에 오류가 있으면 테두리를 주의 색으로 바꾼다. */
  invalid?: boolean;
};

// iOS는 selectionColor를 커서 색으로 쓰고 선택한 글자의 바탕은 그 색을 옅게 칠한다.
const DEFAULT_SELECTION = { selectionColor: colors.primary };
// Android는 selectionColor를 선택한 글자의 불투명한 바탕으로 쓴다. 글자색과 같으면 선택한 글자가 보이지 않으므로
// 바탕은 옅은 색으로 두고 커서와 선택 손잡이만 기본 색으로 정한다.
const ANDROID_SELECTION = {
  selectionColor: colors.selection,
  cursorColor: colors.primary,
  selectionHandleColor: colors.primary,
};

/** 공용 입력란. TextInput의 속성을 그대로 받고, 포커스와 오류를 테두리 색으로 보여 준다. */
export function TextField({ invalid = false, style, onFocus, onBlur, ...props }: TextFieldProps) {
  const [focused, setFocused] = useState(false);

  return (
    <TextInput
      placeholderTextColor={colors.textSecondary}
      {...(Platform.OS === 'android' ? ANDROID_SELECTION : DEFAULT_SELECTION)}
      {...props}
      onFocus={(event) => {
        setFocused(true);
        onFocus?.(event);
      }}
      onBlur={(event) => {
        setFocused(false);
        onBlur?.(event);
      }}
      style={[
        styles.input,
        props.multiline && styles.multiline,
        props.editable === false && styles.readOnly,
        focused && styles.focused,
        invalid && styles.invalid,
        style,
      ]}
    />
  );
}

const styles = StyleSheet.create({
  input: {
    ...typography.input,
    // 한 줄 입력란은 줄 높이를 정하면 iOS에서 글자가 아래로 치우친다. 높이는 minHeight로 잡는다.
    lineHeight: undefined,
    minHeight: touchTarget + 4,
    paddingHorizontal: spacing.md,
    paddingVertical: spacing.md,
    borderWidth: 1,
    borderColor: colors.borderStrong,
    borderRadius: radius.md,
    backgroundColor: colors.surface,
    color: colors.text,
  },
  multiline: { minHeight: 88, textAlignVertical: 'top' },
  readOnly: { backgroundColor: colors.surfaceMuted },
  focused: { borderColor: colors.primary },
  invalid: { borderColor: colors.accentText },
});
