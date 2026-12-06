import { isShareIntentPath } from '@/share/incoming';

/** 공유 메뉴가 연 주소(`vamos://expo-sharing`)를 S5 공유 받기로 보낸다(D31). */
export function redirectSystemPath({ path }: { path: string; initial: boolean }): string {
  return isShareIntentPath(path) ? '/share' : path;
}
