// 보안 저장소에 두는 값(기기 토큰, 최근 초대 링크)이 함께 쓰는 설치 표식과 저장 옵션(설계서 13.2, D30).

import { uuid } from 'expo';
import { File, Paths } from 'expo-file-system';
import * as SecureStore from 'expo-secure-store';

/**
 * 현재 설치의 UUID와 구분자. 보안 저장소의 값 앞에 붙여 두고, 읽을 때 다르면 이전 설치의 값으로 보고 버린다.
 * iOS Keychain은 앱 삭제 후 남을 수 있지만 앱의 문서 파일은 함께 지워진다(설계서 13.2).
 */
export function installationPrefix(): string {
  const marker = new File(Paths.document, 'vamos.installation');
  const savedId = marker.exists ? marker.textSync() : '';
  if (savedId) {
    return `${savedId}:`;
  }
  const id = uuid.v4();
  if (!marker.exists) {
    marker.create();
  }
  marker.writeSync(id);
  return `${id}:`;
}

/** 값을 저장한다. iOS에서는 이 기기에서 잠금 해제된 동안만 읽게 해 기기 백업으로 다른 기기에 옮겨 가지 않게 한다. */
export function setSecureItem(key: string, value: string): Promise<void> {
  const keychainAccessible = SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY;
  return SecureStore.setItemAsync(
    key,
    value,
    keychainAccessible === undefined ? undefined : { keychainAccessible },
  );
}
