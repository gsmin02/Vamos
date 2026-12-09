// Pretendard 글꼴 파일(SIL OFL 1.1, assets/fonts/LICENSE-Pretendard.txt). 루트 레이아웃이 expo-font로 불러온다(D56).
// 키는 tokens.ts의 fontFamily 값과 같아야 한다.

import { fontFamily } from './tokens';

export const fontSources = {
  [fontFamily.regular]: require('../../assets/fonts/Pretendard-Regular.otf'),
  [fontFamily.semiBold]: require('../../assets/fonts/Pretendard-SemiBold.otf'),
  [fontFamily.bold]: require('../../assets/fonts/Pretendard-Bold.otf'),
};

/**
 * 라이선스 전문. OFL은 글꼴을 배포할 때 저작권 표시와 라이선스를 함께 두게 한다.
 * 화면에서는 쓰지 않고, 글꼴과 같은 배포물에 실리도록 자산으로 묶기만 한다(metro.config.js).
 */
// eslint-disable-next-line @typescript-eslint/no-require-imports -- .txt는 metro.config.js에서 더한 자산 확장자다.
export const fontLicense = require('../../assets/fonts/LICENSE-Pretendard.txt');
