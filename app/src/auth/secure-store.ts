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

/** 서버 주소별 기기 신원 세대와 그 세대에 저장한 최근 초대 링크의 보안 저장소 키. */
type Identities = Record<string, { id: string; keys: string[] }>;

function identitiesFile(): File {
  return new File(Paths.document, 'vamos.identities');
}

function readIdentities(): Identities {
  const file = identitiesFile();
  try {
    return file.exists ? (JSON.parse(file.textSync()) as Identities) : {};
  } catch {
    return {};
  }
}

function writeIdentities(identities: Identities): void {
  const file = identitiesFile();
  if (!file.exists) {
    file.create();
  }
  file.writeSync(JSON.stringify(identities));
}

/**
 * 서버의 현재 기기 신원 표식. 기기를 새로 등록할 때마다 바뀐다(D30).
 * 최근 초대 링크 앞에 설치 표식과 함께 붙여, 다른 신원으로 저장한 링크를 읽지 않는다.
 * 이 표식을 두기 전에 등록한 기기는 빈 문자열이다.
 */
export function identityPrefix(baseUrl: string): string {
  const id = readIdentities()[baseUrl]?.id;
  return id ? `${id}:` : '';
}

/** 현재 신원으로 보안 저장소에 둔 키를 기록해 신원이 바뀔 때 함께 지운다. */
export function trackIdentityKey(baseUrl: string, key: string): void {
  const identities = readIdentities();
  const identity = identities[baseUrl] ?? { id: '', keys: [] };
  if (!identity.keys.includes(key)) {
    identities[baseUrl] = { id: identity.id, keys: [...identity.keys, key] };
    writeIdentities(identities);
  }
}

/** 기기를 새로 등록하면 신원 표식을 바꾸고 이전 신원으로 저장한 값을 지운다. */
export async function renewIdentity(baseUrl: string): Promise<void> {
  const identities = readIdentities();
  const previous = identities[baseUrl]?.keys ?? [];
  identities[baseUrl] = { id: uuid.v4(), keys: [] };
  writeIdentities(identities);
  await Promise.all(previous.map((key) => SecureStore.deleteItemAsync(key).catch(() => undefined)));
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
