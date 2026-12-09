import { render, screen } from '@testing-library/react-native';
import { Platform } from 'react-native';

import { colors } from '@/theme/tokens';
import { TextField } from '@/ui/text-field';

afterEach(() => {
  jest.restoreAllMocks();
});

describe('입력란의 커서와 선택 표시', () => {
  it('Android에서는 선택한 글자의 바탕을 옅은 색으로 두고 커서와 손잡이만 기본 색으로 그린다', async () => {
    // Android는 selectionColor를 선택한 글자의 불투명한 바탕으로 쓴다. 글자색과 같으면 선택한 글자가 보이지 않는다.
    jest.replaceProperty(Platform, 'OS', 'android');

    await render(<TextField accessibilityLabel="링크" />);

    const { selectionColor, cursorColor, selectionHandleColor } =
      screen.getByLabelText('링크').props;
    expect(selectionColor).toBe(colors.selection);
    expect(selectionColor).not.toBe(colors.text);
    expect(cursorColor).toBe(colors.primary);
    expect(selectionHandleColor).toBe(colors.primary);
  });

  it('iOS에서는 커서 색을 기본 색으로 두고 선택한 글자의 바탕은 시스템이 옅게 칠한다', async () => {
    await render(<TextField accessibilityLabel="링크" />);

    const { selectionColor, cursorColor, selectionHandleColor } =
      screen.getByLabelText('링크').props;
    expect(selectionColor).toBe(colors.primary);
    expect(cursorColor).toBeUndefined();
    expect(selectionHandleColor).toBeUndefined();
  });
});
