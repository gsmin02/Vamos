// 공유 메뉴로 받은 링크·텍스트(FR-001, D31, D42).

import { clearSharedPayloads, getSharedPayloads, type SharePayload } from 'expo-sharing';

import { keepReceived } from './outbox';

/** 공유 저장 요청에 넣을 값. 글 속 링크는 서버가 찾는다(api.md 7.10). */
export type IncomingShare = { url: string | null; text: string | null };

/** 꺼낸 값과 그 값을 넣은 보관함 항목의 요청 ID. 보관하지 못했으면 null이다. */
export type ReceivedShare = IncomingShare & { requestId: string | null };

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

// OS 저장소에서 아직 지우지 못한 값. 보관함에 넣었으면 지우기만 다시 시도한다.
let unclearedShare: { share: IncomingShare | null; kept: boolean } | null = null;

/**
 * 받은 값을 한 번만 꺼낸다. 꺼낸 값은 기기 보관함에 넣은 뒤에 OS 저장소에서 지워
 * S5를 다시 열어도 입력에 채우지 않고, 앱이 종료돼도 잃지 않는다(NFR-002, D48).
 * 보관함에 넣지 못하면 OS 저장소에 남겨 앱을 다시 켤 때 다시 받는다.
 * 링크 내용은 기기에서 조회하지 않으므로 `useIncomingShare()` 대신 원본 값을 읽는다.
 */
export function takeIncomingShare(): ReceivedShare | null {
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
  const uncleared = unclearedShare;
  if (
    uncleared !== null &&
    incoming?.url === uncleared.share?.url &&
    incoming?.text === uncleared.share?.text
  ) {
    if (uncleared.kept) clear(incoming);
    return null;
  }

  let requestId: string | null = null;
  if (incoming !== null) {
    try {
      requestId = keepReceived(incoming).client_request_id;
    } catch {
      unclearedShare = { share: incoming, kept: false };
      return { ...incoming, requestId: null };
    }
  }
  clear(incoming);
  return incoming && { ...incoming, requestId };
}

/**
 * 보관함에 넣지 못해 OS 저장소에 남긴 값을 S5가 직접 보관한 뒤 지운다(D48).
 * 지우지 못하면 다음 받기 이벤트에서 다시 지우되 입력에 다시 채우지 않는다.
 */
export function clearIncomingShare(): void {
  if (unclearedShare !== null && !unclearedShare.kept) clear(unclearedShare.share);
}

function clear(share: IncomingShare | null) {
  try {
    clearSharedPayloads();
    unclearedShare = null;
  } catch {
    unclearedShare = { share, kept: true };
  }
}
