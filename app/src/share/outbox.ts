// 공유 저장의 임시 보관함(NFR-002, D22, D37).
// 저장 요청을 기기 파일에 먼저 두고, 서버가 처리할 때까지 같은 client_request_id로 다시 보낸다.

import { uuid } from 'expo';
import { File, Paths } from 'expo-file-system';
import { addNetworkStateListener } from 'expo-network';

import { createShare } from '@/api/endpoints';
import { ApiError, type ErrorCode } from '@/api/errors';
import type { CreatedShare } from '@/api/types';

/** 보관함 항목 하나. 공유 저장 요청(api.md 7.10)과 보낼 여행방이다. */
export type OutboxItem = {
  /** 항목을 만들 때 한 번 만든 UUID. 다시 보낼 때도 같은 값을 쓴다(D22). */
  client_request_id: string;
  trip_id: string;
  url: string | null;
  text: string | null;
};

export type SendResult =
  /** 서버가 저장했거나 기존 항목을 돌려줬다. 보관함에서 뺀다. */
  | { outcome: 'saved'; item: OutboxItem; share: CreatedShare }
  /** 서버가 요청을 거절했다. 다시 보내도 같으므로 보관함에서 빼고 화면이 입력을 되돌린다. */
  | { outcome: 'rejected'; item: OutboxItem; error: ApiError }
  /** 서버에 닿지 못했거나 일시 오류다. 보관함에 남겨 다음에 다시 보낸다. */
  | { outcome: 'kept'; item: OutboxItem; error: unknown };

/** 공유 저장이 돌려주는 오류 중 요청 내용 때문에 거절된 것(api.md 7.10). 그 밖의 오류는 다시 보낸다. */
const REJECTED: readonly ErrorCode[] = [
  'INVALID_URL',
  'INVALID_INPUT',
  'NOT_FOUND',
  'NOT_A_MEMBER',
];

function outboxFile(): File {
  return new File(Paths.document, 'vamos.share-outbox.json');
}

/** 아직 서버 저장이 끝나지 않은 항목(넣은 순서) */
export function listOutbox(): OutboxItem[] {
  const file = outboxFile();
  return file.exists ? (JSON.parse(file.textSync()) as OutboxItem[]) : [];
}

function saveOutbox(items: OutboxItem[]): void {
  const file = outboxFile();
  if (!file.exists) {
    file.create();
  }
  file.writeSync(JSON.stringify(items));
}

/** 저장 요청을 보관함에 넣는다. 보내기 전에 파일에 남겨 앱이 꺼져도 잃지 않는다. */
export function addToOutbox(
  tripId: string,
  share: { url?: string | null; text?: string | null },
): OutboxItem {
  const item: OutboxItem = {
    client_request_id: uuid.v4(),
    trip_id: tripId,
    url: share.url ?? null,
    text: share.text ?? null,
  };
  saveOutbox([...listOutbox(), item]);
  return item;
}

// 앞선 전송이 끝난 뒤 다음 전송을 시작해 같은 항목을 동시에 보내지 않는다.
let sending: Promise<unknown> = Promise.resolve();

/** 보관함의 항목을 차례로 보내고 항목별 결과를 돌려준다. */
export function flushOutbox(): Promise<SendResult[]> {
  const run = sending.then(sendAll, sendAll);
  sending = run;
  return run;
}

async function sendAll(): Promise<SendResult[]> {
  const results: SendResult[] = [];
  for (const item of listOutbox()) {
    const result = await send(item);
    if (result.outcome !== 'kept') {
      saveOutbox(
        listOutbox().filter((saved) => saved.client_request_id !== item.client_request_id),
      );
    }
    results.push(result);
  }
  return results;
}

async function send(item: OutboxItem): Promise<SendResult> {
  try {
    const share = await createShare(item.trip_id, {
      client_request_id: item.client_request_id,
      url: item.url,
      text: item.text,
    });
    return { outcome: 'saved', item, share };
  } catch (error) {
    if (error instanceof ApiError && (REJECTED as readonly string[]).includes(error.code)) {
      return { outcome: 'rejected', item, error };
    }
    return { outcome: 'kept', item, error };
  }
}

/**
 * 지금 한 번 보내고, 기기가 네트워크에 다시 연결될 때마다 보낸다. 결과는 onResults로 받는다.
 * 돌려준 함수를 부르면 연결 감시를 멈춘다.
 */
export function startOutboxSync(onResults: (results: SendResult[]) => void): () => void {
  let active = true;
  const flush = () => {
    flushOutbox().then((results) => {
      if (active) {
        onResults(results);
      }
    });
  };
  const subscription = addNetworkStateListener(({ isConnected }) => {
    if (isConnected) {
      flush();
    }
  });
  flush();
  return () => {
    active = false;
    subscription.remove();
  };
}
