// 앱 화면의 디자인 토큰(D55). 색은 발표 자료의 색 체계를 그대로 쓴다.
// 화면과 공용 컴포넌트(src/ui)는 색·간격·글자·모서리·그림자 값을 직접 적지 않고 이 파일의 값을 쓴다.

import { Platform, type TextStyle, type ViewStyle } from 'react-native';

/**
 * 발표 자료에서 가져온 기준 색. 발표 자료에 없는 값(accentText, accentSoft, borderStrong, overlay)은
 * 아래 colors에 직접 적고 이유를 붙인다.
 */
const palette = {
  green: '#143D35',
  grayGreen: '#5E7169',
  beige: '#F6F4EF',
  white: '#FFFFFF',
  paleGreen: '#EBF0E8',
  softGreen: '#DCE8D8',
  line: '#C3CFC4',
  orange: '#D85F3B',
} as const;

/**
 * 역할별 색. 글자색과 배경색의 조합은 WCAG 2.1 AA(본문 4.5:1)를 지킨다(theme-contrast.test.ts).
 *
 * 발표 자료에 없는 값은 세 개다. 기준 색으로는 대비 기준을 맞출 수 없어 같은 색상에서 만들었다.
 * - accentText: 주황(#D85F3B)은 흰 배경에서 3.74:1이라 본문 글자에 쓸 수 없다. 더 어두운 주황을 쓴다.
 * - accentSoft: 주의 배지와 안내 상자의 옅은 주황 면이다.
 * - borderStrong: 입력란 테두리다. 테두리(#C3CFC4)는 흰 면에서 1.61:1이라 입력란 경계(3:1)에 못 미친다.
 */
export const colors = {
  /** 제목, 본문, 주요 버튼. */
  primary: palette.green,
  /** 주요 버튼과 선택한 칩 위의 글자. */
  onPrimary: palette.white,
  /** 기본 글자. */
  text: palette.green,
  /**
   * 부제, 설명 글. 흰 면과 배경에서만 쓴다(옅은 녹색 면에서는 4.5:1에 못 미친다).
   * 누를 수 없는 요소의 글자만 예외다. 비활성 요소는 WCAG 1.4.3의 대비 기준 대상이 아니다(D55).
   */
  textSecondary: palette.grayGreen,
  /** 화면 배경. */
  background: palette.beige,
  /** 카드, 입력란. */
  surface: palette.white,
  /** 보조 면: 안내 상자, 탭 바탕, 읽기 전용 값. */
  surfaceMuted: palette.paleGreen,
  /** 옅은 강조 면: 선택 배경, 보조 배지. */
  surfaceSelected: palette.softGreen,
  /** 입력란에서 선택한 글자의 바탕(Android). 글자색과 9.48:1이다. */
  selection: palette.softGreen,
  /** 카드·구분선. */
  border: palette.line,
  /** 입력란 테두리. */
  borderStrong: '#7F9088',
  /** 주의 신호(어려워요, 미확인, 조율 필요)의 점·막대·테두리. 본문 글자에는 쓰지 않는다. */
  accent: palette.orange,
  /** 주의 신호의 본문 글자, 흰 글자를 올리는 주황 면. */
  accentText: '#AD4526',
  /** 주의 배지와 안내 상자의 면. */
  accentSoft: '#FBEDE7',
  /** 확인 창 뒤를 가리는 면. */
  overlay: 'rgba(20, 61, 53, 0.45)',
} as const;

/**
 * 의사 표시 3종과 미투표의 색. 가고 싶어요는 기본 녹색, 상관없어요는 회녹색, 어려워요는 주황이다.
 * fill은 막대·점·선택한 칩의 면, text는 흰 면 위의 글자색이다.
 */
export const voteColors = {
  want: { fill: colors.primary, text: colors.primary },
  neutral: { fill: colors.textSecondary, text: colors.textSecondary },
  hard: { fill: colors.accent, text: colors.accentText },
  notVoted: { fill: colors.border, text: colors.textSecondary },
} as const;

/** 결과 3묶음의 표시 색. 합의 가능은 기본 녹색, 조율 필요는 주황, 관심 낮음은 회녹색이다. */
export const resultColors = {
  agreeable: colors.primary,
  needs_discussion: colors.accent,
  low_interest: colors.textSecondary,
} as const;

/** 간격(4pt 단위). */
export const spacing = {
  xs: 4,
  sm: 8,
  md: 12,
  lg: 16,
  xl: 20,
  xxl: 24,
  xxxl: 32,
} as const;

/** 모서리 반지름. */
export const radius = {
  sm: 8,
  md: 12,
  lg: 16,
  pill: 999,
} as const;

/** 누르는 요소의 최소 크기. Apple HIG의 44pt다. */
export const touchTarget = 44;

/** Pretendard 글꼴 이름. 굵기마다 파일이 달라 fontWeight 대신 이름으로 고른다(theme/fonts.ts). */
export const fontFamily = {
  regular: 'Pretendard-Regular',
  semiBold: 'Pretendard-SemiBold',
  bold: 'Pretendard-Bold',
} as const;

/** 글자 크기·줄 높이·굵기. 색은 쓰는 곳에서 정한다. */
export const typography = {
  /** 화면의 큰 제목(S1). */
  display: { fontFamily: fontFamily.bold, fontSize: 26, lineHeight: 34 },
  /** 화면 제목(여행방 이름, 장소 이름). */
  title: { fontFamily: fontFamily.bold, fontSize: 22, lineHeight: 30 },
  /** 묶음·섹션 제목. */
  heading: { fontFamily: fontFamily.bold, fontSize: 18, lineHeight: 26 },
  /** 카드 제목, 카드 안 소제목. */
  subheading: { fontFamily: fontFamily.semiBold, fontSize: 16, lineHeight: 24 },
  /** 본문. */
  body: { fontFamily: fontFamily.regular, fontSize: 15, lineHeight: 22 },
  /** 입력란 이름, 강조 본문. */
  bodyStrong: { fontFamily: fontFamily.semiBold, fontSize: 15, lineHeight: 22 },
  /** 입력란의 글자. */
  input: { fontFamily: fontFamily.regular, fontSize: 16, lineHeight: 22 },
  /** 버튼 이름. */
  button: { fontFamily: fontFamily.semiBold, fontSize: 16, lineHeight: 22 },
  /** 내비게이션 헤더의 화면 제목. */
  header: { fontFamily: fontFamily.semiBold, fontSize: 17, lineHeight: 22 },
  /** 의사 표시 인원수처럼 본문보다 한 단계 작은 정보. */
  detail: { fontFamily: fontFamily.regular, fontSize: 14, lineHeight: 20 },
  /** detail의 강조(0이 아닌 인원수). */
  detailStrong: { fontFamily: fontFamily.semiBold, fontSize: 14, lineHeight: 20 },
  /** 보조 정보, 글자 수. */
  caption: { fontFamily: fontFamily.regular, fontSize: 13, lineHeight: 18 },
  /** 배지. */
  captionStrong: { fontFamily: fontFamily.semiBold, fontSize: 13, lineHeight: 18 },
} as const satisfies Record<string, TextStyle>;

/** 카드 그림자. iOS는 그림자, Android는 elevation이다. */
export const shadow = {
  card: Platform.select<ViewStyle>({
    ios: {
      shadowColor: palette.green,
      shadowOffset: { width: 0, height: 2 },
      shadowOpacity: 0.06,
      shadowRadius: 8,
    },
    android: { elevation: 1 },
    default: {},
  }),
} as const;
