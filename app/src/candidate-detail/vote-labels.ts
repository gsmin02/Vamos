import type { Choice, HardReason } from '@/api/types';

export const CHOICE_LABELS: Record<Choice, string> = {
  WANT: '가고 싶어요',
  NEUTRAL: '상관없어요',
  HARD: '어려워요',
};

export const HARD_REASON_LABELS: Record<HardReason, string> = {
  BUDGET: '예산',
  DIET: '식단',
  DISTANCE: '이동·거리',
  SCHEDULE: '일정·시간',
  PREFERENCE: '취향',
  OTHER: '기타',
};
