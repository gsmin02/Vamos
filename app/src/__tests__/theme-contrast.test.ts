import { colors, voteColors } from '@/theme/tokens';

/** WCAG 2.1의 상대 휘도. #RRGGBB만 받는다. */
function luminance(hex: string): number {
  const [r, g, b] = [1, 3, 5].map((start) => {
    const channel = parseInt(hex.slice(start, start + 2), 16) / 255;
    return channel <= 0.03928 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

/** WCAG 2.1의 대비 비율(1~21). */
function contrast(foreground: string, background: string): number {
  const [light, dark] = [luminance(foreground), luminance(background)].sort((a, b) => b - a);
  return (light + 0.05) / (dark + 0.05);
}

// 화면과 공용 컴포넌트가 실제로 쓰는 글자색과 배경색의 조합이다. 새 조합을 쓰면 여기에 더한다.
const TEXT_PAIRS: [name: string, foreground: string, background: string][] = [
  ['기본 글자 / 화면 배경', colors.text, colors.background],
  ['기본 글자 / 카드', colors.text, colors.surface],
  ['기본 글자 / 보조 면', colors.text, colors.surfaceMuted],
  ['기본 글자 / 옅은 강조 면', colors.text, colors.surfaceSelected],
  ['보조 글자 / 화면 배경', colors.textSecondary, colors.background],
  ['보조 글자 / 카드', colors.textSecondary, colors.surface],
  ['주요 버튼 글자 / 주요 버튼', colors.onPrimary, colors.primary],
  ['고른 칩 글자 / 회녹색 칩', colors.onPrimary, colors.textSecondary],
  ['고른 칩 글자 / 주의 칩', colors.onPrimary, colors.accentText],
  ['주의 글자 / 화면 배경', colors.accentText, colors.background],
  ['주의 글자 / 카드', colors.accentText, colors.surface],
  ['주의 글자 / 주의 면', colors.accentText, colors.accentSoft],
  ['가고 싶어요 글자 / 카드', voteColors.want.text, colors.surface],
  ['상관없어요 글자 / 카드', voteColors.neutral.text, colors.surface],
  ['어려워요 글자 / 카드', voteColors.hard.text, colors.surface],
  ['미투표 글자 / 카드', voteColors.notVoted.text, colors.surface],
  ['입력란에서 선택한 글자 / 선택 바탕', colors.text, colors.selection],
];

// 고른 상태를 색 면으로 알리는 표시와 그 둘레 면의 조합이다.
const SELECTED_PAIRS: [name: string, indicator: string, around: string][] = [
  ['고른 탭 / 탭 바탕', colors.primary, colors.surfaceMuted],
  ['고른 칩 / 카드', colors.primary, colors.surface],
  ['고른 칩 / 화면 배경', colors.primary, colors.background],
  ['고른 회녹색 칩 / 카드', colors.textSecondary, colors.surface],
  ['고른 주의 칩 / 카드', colors.accentText, colors.surface],
];

describe('디자인 토큰의 색 대비', () => {
  it.each(TEXT_PAIRS)('%s 조합은 WCAG 2.1 AA 본문 기준(4.5:1)을 지킨다', (_, fg, bg) => {
    expect(contrast(fg, bg)).toBeGreaterThanOrEqual(4.5);
  });

  it('입력란 테두리는 흰 면과 화면 배경에서 비텍스트 기준(3:1)을 지킨다', () => {
    expect(contrast(colors.borderStrong, colors.surface)).toBeGreaterThanOrEqual(3);
    expect(contrast(colors.borderStrong, colors.background)).toBeGreaterThanOrEqual(3);
  });

  it.each(SELECTED_PAIRS)('%s 조합은 비텍스트 기준(3:1)을 지킨다', (_, indicator, around) => {
    expect(contrast(indicator, around)).toBeGreaterThanOrEqual(3);
  });
});
