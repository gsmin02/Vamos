// 공유 저장의 임시 보관함(NFR-002, D22, D39).

import { uuid } from 'expo';
import { addNetworkStateListener } from 'expo-network';

import { createShare } from '@/api/endpoints';
import type { ApiError } from '@/api/errors';
import type { CreatedShare } from '@/api/types';

import { readOutbox, updateOutbox, type OutboxItem } from './outbox-storage';
import { isCreatedShare, isShareRejection, type RejectionCode } from './share-response';

export { readOutbox, type OutboxItem } from './outbox-storage';

export type SendResult =
  | { outcome: 'saved'; item: OutboxItem; share: CreatedShare }
  | { outcome: 'rejected'; item: OutboxItem & { rejection: RejectionCode }; error: ApiError }
  | { outcome: 'kept'; item: OutboxItem; error: unknown };

/**
 * 수정한 항목은 새 요청으로 교체한다. 재전송은 원래 요청 ID를 쓴다(D22).
 * 여행방을 고르지 않은 받은 공유는 보낸 적이 없으므로 그 요청 ID를 그대로 이어 쓴다(D48).
 */
export function addToOutbox(
  tripId: string,
  share: { url?: string | null; text?: string | null },
  editingId?: string,
): OutboxItem {
  let item: OutboxItem | undefined;
  updateOutbox((items) => {
    const replaced = items.find((saved) => saved.client_request_id === editingId);
    item = {
      client_request_id: replaced?.trip_id === null ? replaced.client_request_id : uuid.v4(),
      trip_id: tripId,
      url: share.url ?? null,
      text: share.text ?? null,
    };
    return [...items.filter((saved) => saved.client_request_id !== editingId), item];
  });
  return item!;
}

/**
 * 공유 메뉴로 받은 값을 여행방을 고르기 전에 보관한다. 보내지 않는다(NFR-002, D48).
 * 보관한 뒤 OS 저장소에서 지우지 못하면 같은 값을 다시 받으므로, 같은 값의 여행방 없는 항목이 있으면 그 항목을 쓴다.
 */
export function keepReceived(share: { url: string | null; text: string | null }): OutboxItem {
  const same = (item: OutboxItem) =>
    item.trip_id === null && item.url === share.url && item.text === share.text;
  const kept = readOutbox().items.find(same);
  if (kept) return kept;
  const item: OutboxItem = {
    client_request_id: uuid.v4(),
    trip_id: null,
    url: share.url,
    text: share.text,
  };
  updateOutbox((items) => [...items, item]);
  return item;
}

/** 사용자가 포기한 거절 항목이나 여행방을 고르지 않은 받은 공유를 보관함에서 지운다. */
export function removeFromOutbox(requestId: string): void {
  updateOutbox((items) => items.filter((saved) => saved.client_request_id !== requestId));
}

type Pass = {
  run: Promise<SendResult[]>;
  onResult?: (result: SendResult) => void;
  isActive: () => boolean;
};

// 앞선 전송이 끝난 뒤 다음 전송을 시작해 같은 항목을 동시에 보내지 않는다.
// 전송 중에 들어온 요청은 다음 전송 한 번으로 합치고, 그 전송은 마지막 요청의 콜백을 쓴다.
let running: Promise<SendResult[]> | null = null;
let queued: Pass | null = null;

export function flushOutbox(
  onResult?: (result: SendResult) => void,
  isActive = () => true,
): Promise<SendResult[]> {
  if (queued) {
    queued.onResult = onResult;
    queued.isActive = isActive;
    return queued.run;
  }
  const pass: Pass = { run: Promise.resolve([]), onResult, isActive };
  const start = () => {
    if (queued === pass) queued = null;
    return sendAll(pass.onResult, pass.isActive);
  };
  if (running) {
    pass.run = running.then(start, start);
    queued = pass;
  } else {
    pass.run = Promise.resolve().then(start);
  }
  const run = pass.run;
  running = run;
  const settle = () => {
    if (running === run) running = null;
  };
  run.then(settle, settle);
  return run;
}

async function sendAll(
  onResult: ((result: SendResult) => void) | undefined,
  isActive: () => boolean,
): Promise<SendResult[]> {
  const results: SendResult[] = [];
  if (!isActive()) return results;
  const { items, issue } = readOutbox();
  if (issue === 'io') throw new Error('Unable to read the share outbox');

  for (const item of items) {
    if (!isActive()) break;
    if (item.rejection || item.trip_id === null) continue;

    const result = await send(item, item.trip_id);
    if (result.outcome === 'saved') {
      updateOutbox((current) =>
        current.filter((saved) => saved.client_request_id !== item.client_request_id),
      );
    } else if (result.outcome === 'rejected') {
      updateOutbox((current) =>
        current.map((saved) =>
          saved.client_request_id === item.client_request_id ? result.item : saved,
        ),
      );
    }
    results.push(result);
    onResult?.(result);
  }
  return results;
}

async function send(item: OutboxItem, tripId: string): Promise<SendResult> {
  try {
    const share = await createShare(
      tripId,
      { client_request_id: item.client_request_id, url: item.url, text: item.text },
      (body, status) => (status === 200 || status === 201) && isCreatedShare(body, tripId),
    );
    return { outcome: 'saved', item, share };
  } catch (error) {
    if (isShareRejection(error)) {
      return { outcome: 'rejected', item: { ...item, rejection: error.code }, error };
    }
    return { outcome: 'kept', item, error };
  }
}

/** 포커스와 활성 상태에서만 전송을 시작한다. 진행 중인 응답은 보관함에 반영한다(D42). */
export function startOutboxSync(
  onResult: (result: SendResult) => void,
  onSettled: (storageFailed: boolean) => void,
  isForeground = () => true,
) {
  let active = true;
  const canStart = () => active && isForeground();
  const flush = () => {
    if (!canStart()) return;
    void flushOutbox(onResult, canStart).then(
      () => {
        if (active) onSettled(false);
      },
      () => {
        if (active) onSettled(true);
      },
    );
  };
  const subscription = addNetworkStateListener(({ isConnected }) => {
    if (isConnected) flush();
  });
  flush();
  return {
    flush,
    stop() {
      active = false;
      subscription.remove();
    },
  };
}
