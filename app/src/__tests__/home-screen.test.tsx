import { render, screen } from '@testing-library/react-native';

import HomeScreen from '../app/index';

describe('첫 화면', () => {
  it('서비스 이름과 한 줄 소개를 보여 준다', async () => {
    await render(<HomeScreen />);

    expect(screen.getByText('바모스')).toBeOnTheScreen();
    expect(screen.getByText('공유한 링크가 여행 후보가 되는 서비스')).toBeOnTheScreen();
  });
});
