// 공유 메뉴로 받은 링크·텍스트(FR-001, D31, D42).

import { clearSharedPayloads, getSharedPayloads, type SharePayload } from 'expo-sharing';

/** 공유 저장 요청에 넣을 값. 글 속 링크는 서버가 찾는다(api.md 7.10). */
export type IncomingShare = { url: string | null; text: string | null };

// expo-sharing은 두 플랫폼 모두 `{scheme}://expo-sharing`으로 본 앱을 연다(D31).
const SHARE_INTENT = /^vamos:\/\/expo-sharing\/?(?:[?#].*)?$/i;

export function isShareIntentPath(path: string): boolean {
  return SHARE_INTENT.test(path);
}

export function toIncomingShare(payloads: SharePayload[]): IncomingShare | null {
  const values = (type: SharePayload['shareType']) =>
    payloads
      .filter((payload) => payload.shareType === type)
      .map((payload) => payload.value)
      .filter((value) => value.trim().length > 0);
  const url = values('url')[0]?.trim() ?? null;
  const text = values('text').join('\n') || null;
  if (url === null && text === null) return null;
  return { url, text: text?.trim() === url ? null : text };
}

let unclearedShare: IncomingShare | null = null;

/**
 * 받은 값을 한 번만 꺼낸다. 꺼낸 값은 기기에서 지워 S5를 다시 열어도 채우지 않는다.
 * 링크 내용은 기기에서 조회하지 않으므로 `useIncomingShare()` 대신 원본 값을 읽는다.
 */
export function takeIncomingShare(): IncomingShare | null {
  let payloads: SharePayload[];
  try {
    payloads = getSharedPayloads();
  } catch {
    // 웹처럼 공유 수신을 지원하지 않는 플랫폼
    return null;
  }
  if (payloads.length === 0) {
    unclearedShare = null;
    return null;
  }
  const incoming = toIncomingShare(payloads);
  const alreadyReceived =
    unclearedShare !== null &&
    incoming?.url === unclearedShare.url &&
    incoming.text === unclearedShare.text;
  try {
    clearSharedPayloads();
    unclearedShare = null;
  } catch {
    unclearedShare = incoming;
  }
  return alreadyReceived ? null : incoming;
}
