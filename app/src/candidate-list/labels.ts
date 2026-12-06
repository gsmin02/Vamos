// api.md 4장 값 목록의 화면 표시 이름. 범주는 계약의 표시 순서를 따른다.

import type { Category, Choice } from '@/api/types';

export const CATEGORIES: readonly Category[] = [
  'FOOD',
  'CAFE',
  'SIGHT',
  'CULTURE',
  'SHOP',
  'STAY',
  'ETC',
];

export const CATEGORY_LABELS: Record<Category, string> = {
  FOOD: '맛집',
  CAFE: '카페·디저트',
  SIGHT: '관광·산책',
  CULTURE: '체험·문화',
  SHOP: '쇼핑',
  STAY: '숙소',
  ETC: '기타',
};

export const CHOICE_LABELS: Record<Choice, string> = {
  WANT: '가고 싶어요',
  NEUTRAL: '상관없어요',
  HARD: '어려워요',
};
