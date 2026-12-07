// 스크린샷 고르기와 사전 검사(api.md 7.23). 최종 검사는 서버가 하고, 앱은 알 수 있는 형식·용량만 먼저 거른다(D48).

import { File } from 'expo-file-system';
import { launchImageLibraryAsync } from 'expo-image-picker';

import { errorGuidance } from '@/api/error-guidance';
import { ApiError } from '@/api/errors';
import type { ScreenshotImage } from '@/api/types';

export const SCREENSHOT_TYPES: readonly string[] = ['image/jpeg', 'image/png'];
/** 10MB. 바이트 단위는 1MB = 1024 × 1024다(D48). */
export const SCREENSHOT_MAX_BYTES = 10 * 1024 * 1024;

export const INVALID_IMAGE_GUIDANCE = errorGuidance(new ApiError('INVALID_IMAGE', '', 422));

/** 고른 이미지의 정보. 피커가 알 수 없으면 값이 없다. */
export type PickedAsset = { uri: string; mimeType?: string | null; fileSize?: number | null };

/** 형식이나 용량이 알려져 있고 맞지 않으면 안내 문구를 준다. 알 수 없는 값은 서버가 검사한다. */
export function checkScreenshot({ mimeType, fileSize }: PickedAsset): string | null {
  if (mimeType && !SCREENSHOT_TYPES.includes(mimeType.toLowerCase())) {
    return INVALID_IMAGE_GUIDANCE;
  }
  if (typeof fileSize === 'number' && fileSize > SCREENSHOT_MAX_BYTES) {
    return INVALID_IMAGE_GUIDANCE;
  }
  return null;
}

export type PickResult = { image: ScreenshotImage } | { error: string } | null;

/** 사진 보관함에서 이미지 하나를 고른다. 취소하면 null이다. 편집·압축 없이 원본을 받는다. */
export async function pickScreenshot(): Promise<PickResult> {
  const result = await launchImageLibraryAsync({ mediaTypes: ['images'] });
  const asset = result.canceled ? undefined : result.assets[0];
  if (asset === undefined) return null;
  const error = checkScreenshot(asset);
  if (error !== null) return { error };
  // expo-file-system의 File은 이름·MIME 타입·바이트를 가진 Blob이라 multipart로 보낼 수 있다(D30).
  return { image: new File(asset.uri) as unknown as ScreenshotImage };
}
