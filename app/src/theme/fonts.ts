// Pretendard 글꼴 파일(SIL OFL 1.1, assets/fonts/LICENSE-Pretendard.txt). 루트 레이아웃이 expo-font로 불러온다(D56).
// 키는 tokens.ts의 fontFamily 값과 같아야 한다.

import { fontFamily } from './tokens';

export const fontSources = {
  [fontFamily.regular]: require('../../assets/fonts/Pretendard-Regular.otf'),
  [fontFamily.semiBold]: require('../../assets/fonts/Pretendard-SemiBold.otf'),
  [fontFamily.bold]: require('../../assets/fonts/Pretendard-Bold.otf'),
};
