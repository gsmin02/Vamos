import { Link } from 'expo-router';
import { renderRouter } from 'expo-router/testing-library';
import { render, screen, waitFor } from '@testing-library/react-native';
import { Text } from 'react-native';

import { pressIn, pressOut } from '@/test-utils/press-in';
import { Chip } from '@/ui/chip';
import { Touchable } from '@/ui/touchable';

describe('누름 반응', () => {
  it('누르는 동안 흐려지고 손을 떼면 돌아온다', async () => {
    await render(
      <Touchable accessibilityRole="button" onPress={() => undefined} style={{ padding: 4 }}>
        <Text>열기</Text>
      </Touchable>,
    );
    const button = screen.getByRole('button', { name: '열기' });
    expect(button).toHaveStyle({ padding: 4 });
    expect(button).not.toHaveStyle({ opacity: 0.7 });

    await pressIn(button);
    expect(button).toHaveStyle({ padding: 4, opacity: 0.7 });

    // 짧게 눌러도 누름 표시가 보이도록 Pressable은 손을 뗀 뒤 잠깐 뒤에 표시를 지운다.
    await pressOut(button);
    await waitFor(() => expect(button).not.toHaveStyle({ opacity: 0.7 }));
  });

  it('누를 수 없으면 흐려지지 않는다', async () => {
    await render(
      <Touchable accessibilityRole="button" disabled onPress={() => undefined}>
        <Text>열기</Text>
      </Touchable>,
    );
    const button = screen.getByRole('button', { name: '열기' });

    await pressIn(button);

    expect(button).not.toHaveStyle({ opacity: 0.7 });
  });

  it('화면을 여는 링크(Link asChild)의 자식으로 써도 모양과 누름 반응이 남는다', async () => {
    await renderRouter({
      index: () => (
        <Link href="/next" asChild>
          <Touchable accessibilityRole="link" style={{ padding: 4 }}>
            <Text>다음 화면</Text>
          </Touchable>
        </Link>
      ),
      next: () => <Text>도착</Text>,
    });
    const link = screen.getByRole('link', { name: '다음 화면' });
    expect(link).toHaveStyle({ padding: 4 });

    await pressIn(link);

    expect(link).toHaveStyle({ padding: 4, opacity: 0.7 });
  });

  it('칩도 누르는 동안 흐려진다', async () => {
    await render(
      <Chip
        label="맛집"
        selected={false}
        onPress={() => undefined}
        accessibilityRole="checkbox"
        accessibilityState={{ checked: false }}
      />,
    );
    const chip = screen.getByRole('checkbox', { name: '맛집' });

    await pressIn(chip);

    expect(chip).toHaveStyle({ opacity: 0.7 });
  });
});
