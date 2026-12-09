import { fontLicense, fontSources } from '@/theme/fonts';
import { fontFamily } from '@/theme/tokens';

describe('앱에 싣는 글꼴', () => {
  it('토큰의 굵기별 글꼴 이름마다 글꼴 파일이 있다', () => {
    expect(Object.keys(fontSources).sort()).toEqual(Object.values(fontFamily).sort());
  });

  it('글꼴 라이선스 전문(OFL 1.1)을 글꼴과 함께 자산으로 싣는다', () => {
    expect(fontLicense).toBeDefined();
  });
});
